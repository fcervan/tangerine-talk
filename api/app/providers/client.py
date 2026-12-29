"""Chamadas OpenAI-compatible e cadeia de fallback do usuário.

A chave é descriptografada apenas no momento da chamada e nunca entra em
resposta, log ou mensagem de erro. Erros são resumidos em códigos estáveis.
"""

from __future__ import annotations

import base64
import contextlib
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from time import perf_counter
from typing import Any
from xml.sax.saxutils import escape

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import ProviderCredential, ProviderRoute, User
from ..models.base import utcnow
from ..security.keys import SecretUnavailableError, decrypt_secret
from .catalog import (
    FALLBACK_ORDER,
    TASK_CAPABILITIES,
    TaskName,
    default_voice_for,
    get_spec,
    provider_languages,
)
from .kokoro import KokoroError, KokoroUnavailableError
from .kokoro import synthesize as kokoro_synthesize
from .schemas import TestStatus
from .speech_text import spoken_text_for_tts


class ProviderConnectionError(Exception):
    """Credencial ilegível ou provedor inalcançável."""


@dataclass(frozen=True, slots=True)
class RouteTarget:
    """Uma rota resolvida: provedor + modelo + voz + credencial.

    O modelo vem da rota (não da credencial) porque o mesmo provedor pode ter
    modelos diferentes para texto e TTS. Engines locais (Kokoro) não têm
    credencial: `credential` é `None` para elas.
    """

    provider: str
    model: str
    voice: str | None
    credential: ProviderCredential | None


# Papéis legados que compartilham a rota de texto.
_ROLE_ALIASES: dict[str, str] = {
    "chat": "text",
    "feedback": "text",
    "correction": "text",
}

# A escolha antiga (antes das rotas) vale para texto, áudio e embedding —
# é o comportamento que as contas existentes já esperam. A imagem é
# exceção: o papel não existia na tela antiga, então ninguém pediu por ela
# e ninguém paga por uma imagem sem ter configurado o papel.
_LEGACY_ROLES: frozenset[str] = frozenset(
    {"text", "chat", "feedback", "correction", "embedding", "stt", "tts"}
)


@dataclass(frozen=True, slots=True)
class TestResult:
    ok: bool
    status: TestStatus
    message: str
    latency_ms: int | None


@dataclass(frozen=True, slots=True)
class ChatResult:
    ok: bool
    status: TestStatus
    content: str
    provider: str | None
    model: str | None
    latency_ms: int | None
    message: str
    # Segundos sugeridos pelo provedor antes de repetir a requisição (429).
    retry_after: float | None = None
    # Código HTTP da resposta, quando houve uma.
    status_code: int | None = None
    # Motivo de fim da geração (`stop`, `length`, ...).
    finish_reason: str | None = None


_ERRORS: dict[int, tuple[TestStatus, str]] = {
    400: ("provider_error", "Requisição recusada pelo provedor."),
    401: ("invalid_key", "Chave recusada pelo provedor."),
    403: ("invalid_key", "Acesso negado pelo provedor."),
    404: ("provider_error", "Modelo não encontrado neste provedor."),
    429: ("quota", "Cota ou limite de requisições esgotado."),
}


def _describe(status_code: int) -> tuple[TestStatus, str]:
    if status_code in _ERRORS:
        return _ERRORS[status_code]
    if status_code >= 500:
        return "provider_error", "Provedor temporariamente indisponível."
    return "provider_error", f"Falha HTTP {status_code}."


# Modelos que contam os tokens de raciocínio no orçamento e aceitam o campo
# `max_completion_tokens` no lugar de `max_tokens`.
_REASONING_MODELS: dict[str, tuple[str, ...]] = {
    "groq": ("gpt-oss", "qwen3"),
    "openai": ("o1", "o3", "o4"),
}


def _is_reasoning_model(provider: str, model: str) -> bool:
    """O modelo é de raciocínio? (gpt-oss, qwen3, o1/o3/o4)"""
    markers = _REASONING_MODELS.get(provider, ())
    name = (model or "").lower()
    return any(marker in name for marker in markers)


def build_chat_body(
    provider: str,
    model: str,
    messages: list[dict[str, str]],
    *,
    temperature: float,
    max_tokens: int,
) -> dict[str, Any]:
    """Corpo da requisição de chat no formato OpenAI-compatible.

    Modelos de raciocínio recebem `max_completion_tokens` (o limite conta os
    tokens de raciocínio) e `reasoning_effort` baixo — o conteúdo é estruturado
    e o raciocínio longo só consome orçamento e latência.
    """
    body: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }
    if _is_reasoning_model(provider, model):
        body["max_completion_tokens"] = max_tokens
        body["reasoning_effort"] = "low"
    else:
        body["max_tokens"] = max_tokens
    return body


def _retry_after_seconds(
    header: str | None, message: str | None = None
) -> float | None:
    """Segundos que o provedor sugere antes de repetir a requisição."""
    if header:
        try:
            return max(0.0, float(header))
        except ValueError:
            with contextlib.suppress(TypeError, ValueError):
                when = parsedate_to_datetime(header)
                if when.tzinfo is None:
                    when = when.replace(tzinfo=UTC)
                delta = (when - datetime.now(UTC)).total_seconds()
                return max(0.0, delta)
    if message:
        match = re.search(r"try again in ([\d.]+)\s*(ms|s)?", message, re.IGNORECASE)
        if match:
            value = float(match.group(1))
            unit = (match.group(2) or "s").lower()
            return value / 1000 if unit == "ms" else value
    return None


def _retry_after_from_response(response: httpx.Response) -> float | None:
    """Lê o `Retry-After` do header ou da mensagem de erro do provedor."""
    header = response.headers.get("retry-after")
    if header:
        return _retry_after_seconds(header)
    if response.status_code == 429:
        with contextlib.suppress(ValueError):
            body = response.json()
            error = body.get("error") if isinstance(body, dict) else None
            message = error.get("message") if isinstance(error, dict) else None
            if isinstance(message, str):
                return _retry_after_seconds(None, message)
    return None


TEST_TTS_TEXT = "Olá! Este é um teste de voz."
TEST_STT_TEXT = "Teste de transcrição."


def _sample_tone_wav() -> bytes:
    """WAV curto (0,6 s) usado para exercitar o endpoint de transcrição."""
    import io
    import math
    import struct
    import wave

    rate = 16_000
    frames = bytearray()
    for index in range(int(rate * 0.6)):
        value = int(12_000 * math.sin(2 * math.pi * 440 * index / rate))
        frames += struct.pack("<h", value)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(bytes(frames))
    return buffer.getvalue()


def api_key_for(row: ProviderCredential) -> str:
    """Devolve a chave em claro somente para uso interno, nunca para a UI."""
    if not row.api_key_encrypted:
        return ""
    try:
        return decrypt_secret(row.api_key_encrypted)
    except SecretUnavailableError as exc:
        raise ProviderConnectionError(str(exc)) from exc


async def test_connection(row: ProviderCredential) -> TestResult:
    """Faz uma chamada mínima de chat para validar chave, modelo e endpoint."""
    spec = get_spec(row.provider)
    if spec is None:
        return TestResult(False, "provider_error", "Provedor desconhecido.", None)

    try:
        api_key = api_key_for(row)
    except ProviderConnectionError as exc:
        return TestResult(False, "invalid_key", str(exc), None)

    if spec.api_style == "anthropic":
        result = await _anthropic_chat_completion(
            row,
            row.model,
            api_key,
            [{"role": "user", "content": "ping"}],
            temperature=0.0,
            max_tokens=1,
        )
        return TestResult(result.ok, result.status, result.message, result.latency_ms)

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    # Modelos de raciocínio precisam de um orçamento mínimo: 1 token não sobra
    # nem para o raciocínio, e a resposta volta truncada.
    budget = 16 if _is_reasoning_model(row.provider, row.model) else 1
    body = build_chat_body(
        row.provider,
        row.model,
        [{"role": "user", "content": "ping"}],
        temperature=0.0,
        max_tokens=budget,
    )
    url = f"{(row.base_url or '').rstrip('/')}/chat/completions"

    started = perf_counter()
    try:
        async with httpx.AsyncClient(timeout=settings.provider_timeout_seconds) as http:
            response = await http.post(url, headers=headers, json=body)
    except httpx.TimeoutException:
        return TestResult(False, "network", "Tempo limite ao contatar o provedor.", None)
    except httpx.RequestError:
        return TestResult(False, "network", "Não foi possível contatar o provedor.", None)

    latency = int((perf_counter() - started) * 1000)
    if 200 <= response.status_code < 300:
        return TestResult(True, "ok", "Conexão OK.", latency)
    status, message = _describe(response.status_code)
    return TestResult(False, status, message, latency)


async def test_tts(
    target: RouteTarget,
    *,
    language: str | None = None,
) -> tuple[TestResult, bytes | None, str | None]:
    """Testa a voz de uma rota e devolve o áudio gerado."""
    result = await tts_synthesize(target, TEST_TTS_TEXT, language=language)
    return (
        TestResult(result.ok, result.status, result.message, result.latency_ms),
        result.audio_base64,
        result.content_type,
    )


async def test_stt(row: ProviderCredential) -> TestResult:
    """Testa a transcrição enviando um WAV curto ao provedor."""
    spec = get_spec(row.provider)
    if spec is None or "stt" not in spec.capabilities:
        return TestResult(False, "provider_error", "Provedor não suporta STT.", None)

    try:
        api_key = api_key_for(row)
    except ProviderConnectionError as exc:
        return TestResult(False, "invalid_key", str(exc), None)

    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    files = {"file": ("teste.wav", _sample_tone_wav(), "audio/wav")}
    data = {"model": row.model}
    url = f"{(row.base_url or '').rstrip('/')}/audio/transcriptions"

    started = perf_counter()
    try:
        async with httpx.AsyncClient(timeout=settings.provider_timeout_seconds) as http:
            response = await http.post(url, headers=headers, files=files, data=data)
    except httpx.TimeoutException:
        return TestResult(False, "network", "Tempo limite ao contatar o provedor.", None)
    except httpx.RequestError:
        return TestResult(False, "network", "Não foi possível contatar o provedor.", None)

    latency = int((perf_counter() - started) * 1000)
    if 200 <= response.status_code < 300:
        return TestResult(True, "ok", "Conexão OK.", latency)
    status, message = _describe(response.status_code)
    return TestResult(False, status, message, latency)


def _language_allowed(spec_provider: str, role: TaskName, language: str) -> bool:
    spec = get_spec(spec_provider)
    if spec is None:
        return False
    allowed = provider_languages(spec, role)
    if allowed is None:
        return True
    if language in allowed:
        return True
    base = language.split("-", 1)[0].lower()
    return any(code.split("-", 1)[0].lower() == base for code in allowed)


def _target(route: ProviderRoute, credential: ProviderCredential | None) -> RouteTarget:
    return RouteTarget(
        provider=route.provider,
        model=route.model or (credential.model if credential is not None else ""),
        voice=route.voice,
        credential=credential,
    )


async def _legacy_chain(
    session: AsyncSession, user_id: uuid.UUID, role: TaskName
) -> list[RouteTarget]:
    """Compatibilidade para usuários criados antes das rotas.

    Vale para texto, áudio e embedding; a imagem nunca é inferida da escolha
    antiga, porque o papel não existia na tela anterior.
    """
    rows = list(
        await session.scalars(
            select(ProviderCredential).where(
                ProviderCredential.user_id == user_id,
                ProviderCredential.is_active.is_(True),
            )
        )
    )
    user = await session.get(User, user_id)
    preferred: list[str] = []
    if user is not None:
        for provider in [user.inference_provider, *list(user.inference_fallbacks)]:
            if provider and provider not in preferred:
                preferred.append(provider)
    chosen = [*preferred, *FALLBACK_ORDER]
    needed = TASK_CAPABILITIES.get(role, frozenset({"chat"}))
    ranked: list[tuple[int, int, str, ProviderCredential]] = []
    for row in rows:
        spec = get_spec(row.provider)
        if spec is None:
            continue
        if settings.offline_mode and spec.cloud:
            continue
        if not needed.issubset(spec.capabilities):
            continue
        preference = chosen.index(row.provider) if row.provider in chosen else len(chosen)
        ranked.append((preference, spec.fallback_order, str(row.created_at), row))
    ranked.sort(key=lambda item: (item[0], item[1], item[2]))
    return [
        RouteTarget(provider=item[3].provider, model=item[3].model, voice=None, credential=item[3])
        for item in ranked
    ]


async def resolve_chain(
    session: AsyncSession,
    user_id: uuid.UUID,
    role: TaskName = "text",
    language: str | None = None,
) -> list[RouteTarget]:
    """Rotas ativas do usuário para um papel, na ordem escolhida.

    `OFFLINE_MODE=1` remove provedores em nuvem. Engines locais continuam.
    Provedor sem credencial cadastrada não entra. Em TTS/STT, provedor que não
    cobre o idioma também fica de fora.
    """
    role_key = _ROLE_ALIASES.get(role, role)
    all_routes = list(
        await session.scalars(
            select(ProviderRoute)
            .where(
                ProviderRoute.user_id == user_id,
                ProviderRoute.is_active.is_(True),
            )
            .order_by(ProviderRoute.role, ProviderRoute.sort_order, ProviderRoute.created_at)
        )
    )
    routes = [row for row in all_routes if row.role == role_key]
    if not routes:
        if not all_routes and role_key in _LEGACY_ROLES:
            # Usuário ainda sem rotas (configuração antiga): inferência legada.
            return await _legacy_chain(session, user_id, role)
        return []

    credentials = {
        row.provider: row
        for row in await session.scalars(
            select(ProviderCredential).where(
                ProviderCredential.user_id == user_id,
                ProviderCredential.is_active.is_(True),
            )
        )
    }
    needed = TASK_CAPABILITIES.get(role, frozenset({"chat"}))
    targets: list[RouteTarget] = []
    for route in routes:
        spec = get_spec(route.provider)
        if spec is None:
            continue
        credential = credentials.get(route.provider)
        # Engine local (sem chave) dispensa credencial; os demais exigem.
        if credential is None and spec.needs_key:
            continue
        if settings.offline_mode and spec.cloud:
            continue
        if not needed.issubset(spec.capabilities):
            continue
        if language and not _language_allowed(route.provider, role, language):
            continue
        targets.append(_target(route, credential))
    return targets


async def chat_completion(
    target: RouteTarget,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.4,
    max_tokens: int = 400,
    timeout: float | None = None,
) -> ChatResult:
    """Chamada de chat usando a rota indicada. Não tenta fallback.

    `timeout` permite separar o limite do chat curto (tutor) do da geração de
    lições, que leva dezenas de segundos.
    """
    row = target.credential
    model = target.model
    spec = get_spec(row.provider if row is not None else target.provider)
    if spec is None:
        return ChatResult(
            False, "provider_error", "", target.provider, model, None, "Provedor desconhecido."
        )
    if row is None:
        return ChatResult(
            False,
            "provider_error",
            "",
            target.provider,
            model,
            None,
            "Este provedor não tem credencial cadastrada.",
        )

    try:
        api_key = api_key_for(row)
    except ProviderConnectionError as exc:
        return ChatResult(False, "invalid_key", "", row.provider, model, None, str(exc))

    if spec.api_style == "anthropic":
        return await _anthropic_chat_completion(
            row,
            model,
            api_key,
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body = build_chat_body(
        row.provider,
        model,
        messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    url = f"{(row.base_url or '').rstrip('/')}/chat/completions"
    started = perf_counter()
    limit = timeout if timeout is not None else settings.chat_timeout_seconds
    try:
        async with httpx.AsyncClient(timeout=limit) as http:
            response = await http.post(url, headers=headers, json=body)
    except httpx.TimeoutException:
        return ChatResult(
            False,
            "network",
            "",
            row.provider,
            model,
            None,
            f"Tempo limite ({limit:g}s) ao contatar o provedor.",
        )
    except httpx.RequestError:
        return ChatResult(
            False,
            "network",
            "",
            row.provider,
            model,
            None,
            "Não foi possível contatar o provedor.",
        )

    latency = int((perf_counter() - started) * 1000)
    if not (200 <= response.status_code < 300):
        status, message = _describe(response.status_code)
        return ChatResult(
            False,
            status,
            "",
            row.provider,
            model,
            latency,
            message,
            _retry_after_from_response(response),
            response.status_code,
        )

    try:
        data = response.json()
        choice = (data.get("choices") or [{}])[0]
        content = (choice.get("message", {}) or {}).get("content", "")
        content = (content or "").strip()
        finish_reason = choice.get("finish_reason")
    except (ValueError, AttributeError, IndexError):
        return ChatResult(
            False,
            "provider_error",
            "",
            row.provider,
            model,
            latency,
            "Resposta inválida do provedor.",
            None,
            response.status_code,
        )
    if not content:
        return ChatResult(
            False,
            "provider_error",
            "",
            row.provider,
            model,
            latency,
            "Resposta vazia do provedor.",
            None,
            response.status_code,
            finish_reason,
        )
    return ChatResult(
        True,
        "ok",
        content,
        row.provider,
        model,
        latency,
        "OK",
        None,
        response.status_code,
        finish_reason,
    )


async def _anthropic_chat_completion(
    row: ProviderCredential,
    model: str,
    api_key: str,
    messages: list[dict[str, str]],
    *,
    temperature: float,
    max_tokens: int,
    timeout: float | None = None,
) -> ChatResult:
    """Adaptador do formato Anthropic (`/v1/messages`).

    A API não é OpenAI-compatible: `system` é campo separado, o header é
    `x-api-key` e a resposta vem em blocos de conteúdo.
    """
    system = "\n\n".join(
        message["content"] for message in messages if message["role"] == "system"
    )
    conversation = [
        {"role": message["role"], "content": message["content"]}
        for message in messages
        if message["role"] in {"user", "assistant"}
    ]
    body: dict[str, Any] = {
        "model": model,
        "messages": conversation,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if system:
        body["system"] = system

    base = (row.base_url or "https://api.anthropic.com").rstrip("/")
    url = f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }

    started = perf_counter()
    limit = timeout if timeout is not None else settings.chat_timeout_seconds
    try:
        async with httpx.AsyncClient(timeout=limit) as http:
            response = await http.post(url, headers=headers, json=body)
    except httpx.TimeoutException:
        return ChatResult(
            False, "network", "", row.provider, model, None,
            f"Tempo limite ({limit:g}s) ao contatar o provedor.",
        )
    except httpx.RequestError:
        return ChatResult(
            False, "network", "", row.provider, model, None,
            "Não foi possível contatar o provedor.",
        )

    latency = int((perf_counter() - started) * 1000)
    if not (200 <= response.status_code < 300):
        status, message = _describe(response.status_code)
        return ChatResult(
            False,
            status,
            "",
            row.provider,
            model,
            latency,
            message,
            _retry_after_from_response(response),
            response.status_code,
        )

    try:
        data = response.json()
        blocks = data.get("content") or []
        content = "".join(
            block.get("text", "")
            for block in blocks
            if isinstance(block, dict) and block.get("type") == "text"
        ).strip()
    except (ValueError, AttributeError):
        return ChatResult(
            False, "provider_error", "", row.provider, model, latency,
            "Resposta inválida do provedor.",
        )
    if not content:
        return ChatResult(
            False, "provider_error", "", row.provider, model, latency,
            "Resposta vazia do provedor.",
        )
    return ChatResult(True, "ok", content, row.provider, model, latency, "OK")


async def chat_with_fallback(
    session: AsyncSession,
    user_id: uuid.UUID,
    task: TaskName,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.4,
    max_tokens: int = 400,
    timeout: float | None = None,
) -> tuple[ChatResult, list[str]]:
    """Tenta a cadeia do usuário; devolve o resultado e a lista de provedores tentados."""
    chain = await resolve_chain(session, user_id, task)
    if not chain:
        return ChatResult(
            False,
            "provider_error",
            "",
            None,
            None,
            None,
            "Nenhum provedor configurado para esta tarefa.",
        ), []

    tried: list[str] = []
    last: ChatResult | None = None
    for target in chain:
        tried.append(target.provider)
        result = await chat_completion(
            target,
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )
        if result.ok:
            if target.credential is not None:
                target.credential.last_used_at = utcnow()
                await session.commit()
            return result, tried
        last = result
        # quota/invalid_key: tenta o próximo; network/provider_error também.
    assert last is not None
    return last, tried


@dataclass(frozen=True, slots=True)
class TtsResult:
    ok: bool
    status: TestStatus
    audio_base64: bytes | None
    content_type: str | None
    provider: str | None
    model: str | None
    latency_ms: int | None
    message: str


@dataclass(frozen=True, slots=True)
class SttResult:
    ok: bool
    status: TestStatus
    text: str
    provider: str | None
    model: str | None
    latency_ms: int | None
    message: str


@dataclass(frozen=True, slots=True)
class ImageResult:
    """Resultado de uma geração de imagem."""

    ok: bool
    status: TestStatus
    image_bytes: bytes | None
    content_type: str | None
    provider: str | None
    model: str | None
    latency_ms: int | None
    message: str


# O prompt oficial nunca pede pessoas: o produto gera objetos para nomear.
IMAGE_STYLE_SUFFIX = (
    "Simple flat illustration, single object centered, plain white background, "
    "no people, no text, no letters, no logo, no watermark."
)

# Tamanhos aceitos pelo gerador de imagens mais usado (OpenAI).
IMAGE_SIZES = ("1024x1024", "1536x1024", "1024x1536", "256x256", "512x512", "1792x1024")


def build_image_prompt(prompt: str) -> str:
    """Completa o prompt do conteúdo com o estilo seguro do produto."""
    cleaned = " ".join(prompt.split()).strip()
    return f"{cleaned}. {IMAGE_STYLE_SUFFIX}"


async def image_generate(
    target: RouteTarget,
    prompt: str,
    *,
    size: str = "1024x1024",
) -> ImageResult:
    """Gera uma imagem via provedor OpenAI-compatible (`/images/generations`).

    Aceita os dois formatos de resposta: `b64_json` (gpt-image-1) e `url`
    (modelos antigos, como dall-e-3).
    """
    row = target.credential
    provider = row.provider if row is not None else target.provider
    model = target.model
    spec = get_spec(provider)
    if spec is None or "image" not in spec.capabilities:
        return ImageResult(
            ok=False,
            status="provider_error",
            image_bytes=None,
            content_type=None,
            provider=provider,
            model=model,
            latency_ms=None,
            message="Provedor não suporta geração de imagens.",
        )
    if row is None:
        return ImageResult(
            ok=False,
            status="provider_error",
            image_bytes=None,
            content_type=None,
            provider=provider,
            model=model,
            latency_ms=None,
            message="Este provedor não tem credencial cadastrada.",
        )

    try:
        api_key = api_key_for(row)
    except ProviderConnectionError as exc:
        return ImageResult(
            ok=False,
            status="invalid_key",
            image_bytes=None,
            content_type=None,
            provider=provider,
            model=model,
            latency_ms=None,
            message=str(exc),
        )

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body: dict[str, Any] = {
        "model": model,
        "prompt": build_image_prompt(prompt),
        "n": 1,
        "size": size if size in IMAGE_SIZES else "1024x1024",
    }
    url = f"{(row.base_url or '').rstrip('/')}/images/generations"

    started = perf_counter()
    try:
        async with httpx.AsyncClient(timeout=settings.provider_timeout_seconds) as http:
            response = await http.post(url, headers=headers, json=body)
    except httpx.TimeoutException:
        return ImageResult(
            ok=False,
            status="network",
            image_bytes=None,
            content_type=None,
            provider=provider,
            model=model,
            latency_ms=int((perf_counter() - started) * 1000),
            message="Tempo limite ao contatar o provedor.",
        )
    except httpx.RequestError:
        return ImageResult(
            ok=False,
            status="network",
            image_bytes=None,
            content_type=None,
            provider=provider,
            model=model,
            latency_ms=int((perf_counter() - started) * 1000),
            message="Não foi possível contatar o provedor.",
        )

    latency = int((perf_counter() - started) * 1000)
    if not (200 <= response.status_code < 300):
        status, message = _describe(response.status_code)
        return ImageResult(
            ok=False,
            status=status,
            image_bytes=None,
            content_type=None,
            provider=provider,
            model=model,
            latency_ms=latency,
            message=message,
        )

    try:
        payload = response.json()
        item = (payload.get("data") or [{}])[0]
    except (ValueError, AttributeError, IndexError, TypeError):
        return ImageResult(
            ok=False,
            status="provider_error",
            image_bytes=None,
            content_type=None,
            provider=provider,
            model=model,
            latency_ms=latency,
            message="Resposta inválida do provedor.",
        )

    encoded = item.get("b64_json") if isinstance(item, dict) else None
    if isinstance(encoded, str) and encoded:
        try:
            data = base64.b64decode(encoded)
        except (ValueError, TypeError):
            data = b""
        if data:
            return ImageResult(
                ok=True,
                status="ok",
                image_bytes=data,
                content_type="image/png",
                provider=provider,
                model=model,
                latency_ms=latency,
                message="OK",
            )

    image_url = item.get("url") if isinstance(item, dict) else None
    if isinstance(image_url, str) and image_url:
        try:
            async with httpx.AsyncClient(timeout=settings.provider_timeout_seconds) as http:
                download = await http.get(image_url)
            if 200 <= download.status_code < 300 and download.content:
                return ImageResult(
                    ok=True,
                    status="ok",
                    image_bytes=download.content,
                    content_type=download.headers.get("content-type", "image/png"),
                    provider=provider,
                    model=model,
                    latency_ms=int((perf_counter() - started) * 1000),
                    message="OK",
                )
        except (httpx.TimeoutException, httpx.RequestError):
            pass
        return ImageResult(
            ok=False,
            status="provider_error",
            image_bytes=None,
            content_type=None,
            provider=provider,
            model=model,
            latency_ms=latency,
            message="O provedor devolveu um link de imagem indisponível.",
        )

    return ImageResult(
        ok=False,
        status="provider_error",
        image_bytes=None,
        content_type=None,
        provider=provider,
        model=model,
        latency_ms=latency,
        message="O provedor não devolveu nenhuma imagem.",
    )


async def image_with_fallback(
    session: AsyncSession,
    user_id: uuid.UUID,
    prompt: str,
    *,
    size: str = "1024x1024",
) -> tuple[ImageResult, list[str]]:
    """Tenta a cadeia de imagem do usuário; devolve o resultado e quem foi tentado."""
    chain = await resolve_chain(session, user_id, "image")
    if not chain:
        return (
            ImageResult(
                ok=False,
                status="provider_error",
                image_bytes=None,
                content_type=None,
                provider=None,
                model=None,
                latency_ms=None,
                message="Nenhum provedor configurado para imagens.",
            ),
            [],
        )

    tried: list[str] = []
    last: ImageResult | None = None
    for target in chain:
        tried.append(target.provider)
        result = await image_generate(target, prompt, size=size)
        if result.ok:
            if target.credential is not None:
                target.credential.last_used_at = utcnow()
                await session.commit()
            return result, tried
        last = result
    assert last is not None
    return last, tried


async def _local_tts_synthesize(
    target: RouteTarget,
    text: str,
    *,
    voice: str | None,
    language: str | None,
) -> TtsResult:
    """Síntese no motor local (Kokoro), dentro do processo da API."""
    spec = get_spec(target.provider)
    target_language = language or "en-US"
    chosen_voice = (
        voice
        or target.voice
        or (default_voice_for(spec, target_language) if spec is not None else None)
    )
    if chosen_voice is None:
        return TtsResult(
            ok=False,
            status="provider_error",
            audio_base64=None,
            content_type=None,
            provider=target.provider,
            model=target.model,
            latency_ms=None,
            message="O motor local não tem voz para este idioma.",
        )

    started = perf_counter()
    try:
        audio = await kokoro_synthesize(
            text,
            voice=chosen_voice,
            language=target_language,
        )
    except KokoroUnavailableError as exc:
        return TtsResult(
            ok=False,
            status="provider_error",
            audio_base64=None,
            content_type=None,
            provider=target.provider,
            model=target.model,
            latency_ms=int((perf_counter() - started) * 1000),
            message=str(exc),
        )
    except KokoroError as exc:
        return TtsResult(
            ok=False,
            status="provider_error",
            audio_base64=None,
            content_type=None,
            provider=target.provider,
            model=target.model,
            latency_ms=int((perf_counter() - started) * 1000),
            message=str(exc),
        )

    return TtsResult(
        ok=True,
        status="ok",
        audio_base64=audio,
        content_type="audio/wav",
        provider=target.provider,
        model=target.model,
        latency_ms=int((perf_counter() - started) * 1000),
        message="OK",
    )


# Voz padrão do Azure por idioma (o catálogo é enxuto; a rota pode escolher outra).
_AZURE_VOICES = {
    "es": "es-ES-ElviraNeural",
    "en": "en-US-JennyNeural",
    "pt": "pt-BR-FranciscaNeural",
    "fr": "fr-FR-DeniseNeural",
    "it": "it-IT-ElsaNeural",
    "ja": "ja-JP-NanamiNeural",
    "zh": "zh-CN-XiaoxiaoNeural",
}
_AZURE_FORMATS = {
    "mp3": "audio-24khz-48kbitrate-mono-mp3",
    "wav": "riff-24khz-16bit-mono-pcm",
    "opus": "ogg-24khz-16bit-mono-opus",
}


def _azure_region(base_url: str | None) -> str:
    """Região do recurso Speech a partir da URL salva (ou `eastus`).

    Aceita tanto `https://eastus.api.cognitive.microsoft.com` quanto uma URL
    já apontada para `*.tts.speech.microsoft.com`.
    """
    host = (base_url or "").split("://", 1)[-1].split("/", 1)[0]
    first = host.split(".", 1)[0]
    return first or "eastus"


async def _azure_stt_transcribe(
    target: RouteTarget,
    audio_bytes: bytes,
    *,
    file_name: str,
    content_type: str,
    language: str | None,
) -> SttResult:
    """STT pelo Azure Speech (REST de áudio curto).

    O serviço aceita WAV/PCM mono (e OGG/OPUS). O front converte a gravação
    para WAV 16 kHz antes de enviar.
    """
    row = target.credential
    model = target.model
    provider = row.provider if row is not None else target.provider
    if row is None:
        return SttResult(
            ok=False,
            status="provider_error",
            text="",
            provider=provider,
            model=model,
            latency_ms=None,
            message="Este provedor não tem credencial cadastrada.",
        )
    try:
        api_key = api_key_for(row)
    except ProviderConnectionError as exc:
        return SttResult(
            ok=False,
            status="invalid_key",
            text="",
            provider=row.provider,
            model=model,
            latency_ms=None,
            message=str(exc),
        )

    language_code = language or "en-US"
    region = _azure_region(row.base_url)
    url = (
        f"https://{region}.stt.speech.microsoft.com/speech/recognition/"
        f"conversation/cognitiveservices/v1?language={language_code}"
    )
    headers = {
        "Ocp-Apim-Subscription-Key": api_key,
        "Content-Type": content_type or "audio/wav",
        "Accept": "application/json",
    }
    started = perf_counter()
    try:
        async with httpx.AsyncClient(timeout=settings.provider_timeout_seconds) as http:
            response = await http.post(url, headers=headers, content=audio_bytes)
    except httpx.TimeoutException:
        return SttResult(
            ok=False,
            status="network",
            text="",
            provider=row.provider,
            model=model,
            latency_ms=None,
            message="Tempo limite ao contatar o provedor.",
        )
    except httpx.RequestError:
        return SttResult(
            ok=False,
            status="network",
            text="",
            provider=row.provider,
            model=model,
            latency_ms=None,
            message="Não foi possível contatar o provedor.",
        )

    latency = int((perf_counter() - started) * 1000)
    if not (200 <= response.status_code < 300):
        status_name, message = _describe(response.status_code)
        return SttResult(
            ok=False,
            status=status_name,
            text="",
            provider=row.provider,
            model=model,
            latency_ms=latency,
            message=message,
        )
    try:
        data = response.json()
    except ValueError:
        data = {}
    text = str(data.get("DisplayText") or "").strip()
    recognized = data.get("RecognitionStatus") in {None, "Success"}
    return SttResult(
        ok=bool(text) and recognized,
        status="ok" if text else "provider_error",
        text=text,
        provider=row.provider,
        model=model,
        latency_ms=latency,
        message="OK" if text else "Não deu para entender o áudio.",
    )


async def _azure_tts_synthesize(
    target: RouteTarget,
    text: str,
    *,
    voice: str | None,
    response_format: str,
    language: str | None,
) -> TtsResult:
    """TTS pelo Azure Speech (REST, SSML).

    Diferente dos provedores compatíveis com OpenAI, o Azure pede a chave no
    header `Ocp-Apim-Subscription-Key` e devolve áudio direto.
    """
    row = target.credential
    model = target.model
    provider = row.provider if row is not None else target.provider
    if row is None:
        return TtsResult(
            ok=False,
            status="provider_error",
            audio_base64=None,
            content_type=None,
            provider=provider,
            model=model,
            latency_ms=None,
            message="Este provedor não tem credencial cadastrada.",
        )
    try:
        api_key = api_key_for(row)
    except ProviderConnectionError as exc:
        return TtsResult(
            ok=False,
            status="invalid_key",
            audio_base64=None,
            content_type=None,
            provider=row.provider,
            model=model,
            latency_ms=None,
            message=str(exc),
        )

    lang = language or "en-US"
    base = lang.split("-", 1)[0].lower()
    chosen = voice or target.voice or _AZURE_VOICES.get(base, "en-US-JennyNeural")
    region = _azure_region(row.base_url)
    url = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
    ssml = (
        f"<speak version='1.0' xml:lang='{lang}'>"
        f"<voice xml:lang='{lang}' name='{chosen}'>{escape(text)}</voice></speak>"
    )
    headers = {
        "Ocp-Apim-Subscription-Key": api_key,
        "Content-Type": "application/ssml+xml",
        "X-Microsoft-OutputFormat": _AZURE_FORMATS.get(
            response_format, _AZURE_FORMATS["mp3"]
        ),
        "User-Agent": "tangerine-talk",
    }
    started = perf_counter()
    try:
        async with httpx.AsyncClient(timeout=settings.provider_timeout_seconds) as http:
            response = await http.post(url, headers=headers, content=ssml.encode("utf-8"))
    except httpx.TimeoutException:
        return TtsResult(
            ok=False,
            status="network",
            audio_base64=None,
            content_type=None,
            provider=row.provider,
            model=model,
            latency_ms=None,
            message="Tempo limite ao contatar o provedor.",
        )
    except httpx.RequestError:
        return TtsResult(
            ok=False,
            status="network",
            audio_base64=None,
            content_type=None,
            provider=row.provider,
            model=model,
            latency_ms=None,
            message="Não foi possível contatar o provedor.",
        )

    latency = int((perf_counter() - started) * 1000)
    if not (200 <= response.status_code < 300):
        status_name, message = _describe(response.status_code)
        return TtsResult(
            ok=False,
            status=status_name,
            audio_base64=None,
            content_type=None,
            provider=row.provider,
            model=model,
            latency_ms=latency,
            message=message,
        )
    return TtsResult(
        ok=True,
        status="ok",
        audio_base64=response.content,
        content_type=response.headers.get("content-type", "audio/mpeg"),
        provider=row.provider,
        model=model,
        latency_ms=latency,
        message="OK",
    )


async def tts_synthesize(
    target: RouteTarget,
    text: str,
    *,
    voice: str | None = None,
    response_format: str = "mp3",
    language: str | None = None,
) -> TtsResult:
    """Síntese de fala via provedor (OpenAI-compatible /audio/speech)."""
    # Telefones/códigos longos precisam ser falados dígito a dígito; a
    # transcrição exibida continua com o texto original.
    text = spoken_text_for_tts(text)
    row = target.credential
    model = target.model
    provider = row.provider if row is not None else target.provider
    spec = get_spec(provider)
    if spec is None or "tts" not in spec.capabilities:
        return TtsResult(
            ok=False,
            status="provider_error",
            audio_base64=None,
            content_type=None,
            provider=provider,
            model=model,
            latency_ms=None,
            message="Provedor não suporta TTS.",
        )

    if spec.kind == "local_tts":
        return await _local_tts_synthesize(
            target, text, voice=voice, language=language
        )

    if spec.slug == "azure":
        return await _azure_tts_synthesize(
            target,
            text,
            voice=voice,
            response_format=response_format,
            language=language,
        )

    if row is None:
        return TtsResult(
            ok=False,
            status="provider_error",
            audio_base64=None,
            content_type=None,
            provider=provider,
            model=model,
            latency_ms=None,
            message="Este provedor não tem credencial cadastrada.",
        )

    chosen_voice = voice or target.voice or "alloy"

    try:
        api_key = api_key_for(row)
    except ProviderConnectionError as exc:
        return TtsResult(
            ok=False,
            status="invalid_key",
            audio_base64=None,
            content_type=None,
            provider=row.provider,
            model=model,
            latency_ms=None,
            message=str(exc),
        )

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    body: dict[str, Any] = {
        "model": model,
        "input": text,
        "voice": chosen_voice,
        "response_format": response_format,
    }
    url = f"{(row.base_url or '').rstrip('/')}/audio/speech"
    started = perf_counter()
    try:
        async with httpx.AsyncClient(timeout=settings.provider_timeout_seconds) as http:
            response = await http.post(url, headers=headers, json=body)
    except httpx.TimeoutException:
        return TtsResult(
            ok=False,
            status="network",
            audio_base64=None,
            content_type=None,
            provider=row.provider,
            model=model,
            latency_ms=None,
            message="Tempo limite ao contatar o provedor.",
        )
    except httpx.RequestError:
        return TtsResult(
            ok=False,
            status="network",
            audio_base64=None,
            content_type=None,
            provider=row.provider,
            model=model,
            latency_ms=None,
            message="Não foi possível contatar o provedor.",
        )

    latency = int((perf_counter() - started) * 1000)
    if not (200 <= response.status_code < 300):
        status, message = _describe(response.status_code)
        return TtsResult(
            ok=False,
            status=status,
            audio_base64=None,
            content_type=None,
            provider=row.provider,
            model=model,
            latency_ms=latency,
            message=message,
        )

    content_type = response.headers.get("content-type", "audio/mpeg")
    audio_b64 = response.content
    return TtsResult(
        ok=True,
        status="ok",
        audio_base64=audio_b64,
        content_type=content_type,
        provider=row.provider,
        model=model,
        latency_ms=latency,
        message="OK",
    )


async def stt_transcribe(
    target: RouteTarget,
    audio_bytes: bytes,
    *,
    file_name: str = "audio.webm",
    content_type: str = "audio/webm",
    language: str | None = None,
) -> SttResult:
    """Transcrição de áudio via provedor (OpenAI-compatible /audio/transcriptions)."""
    row = target.credential
    model = target.model
    provider = row.provider if row is not None else target.provider
    spec = get_spec(provider)
    if spec is None or "stt" not in spec.capabilities:
        return SttResult(
            ok=False,
            status="provider_error",
            text="",
            provider=provider,
            model=model,
            latency_ms=None,
            message="Provedor não suporta STT.",
        )
    if row is None:
        return SttResult(
            ok=False,
            status="provider_error",
            text="",
            provider=provider,
            model=model,
            latency_ms=None,
            message="Este provedor não tem credencial cadastrada.",
        )

    if spec.slug == "azure":
        return await _azure_stt_transcribe(
            target,
            audio_bytes,
            file_name=file_name,
            content_type=content_type,
            language=language,
        )

    try:
        api_key = api_key_for(row)
    except ProviderConnectionError as exc:
        return SttResult(
            ok=False,
            status="invalid_key",
            text="",
            provider=row.provider,
            model=model,
            latency_ms=None,
            message=str(exc),
        )

    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    files = {"file": (file_name, audio_bytes, content_type)}
    data = {"model": model}
    if language:
        # Whisper (Groq/OpenAI) espera o código ISO-639-1 ("en"), não o
        # BCP-47 completo ("en-US") — mandar "en-US" devolve 400 e a
        # transcrição falha silenciosamente. O Azure (tratado acima) aceita
        # o locale completo.
        data["language"] = language.split("-", 1)[0].lower()
    url = f"{(row.base_url or '').rstrip('/')}/audio/transcriptions"
    started = perf_counter()
    try:
        async with httpx.AsyncClient(timeout=settings.provider_timeout_seconds) as http:
            response = await http.post(url, headers=headers, files=files, data=data)
    except httpx.TimeoutException:
        return SttResult(
            ok=False,
            status="network",
            text="",
            provider=row.provider,
            model=model,
            latency_ms=None,
            message="Tempo limite ao contatar o provedor.",
        )
    except httpx.RequestError:
        return SttResult(
            ok=False,
            status="network",
            text="",
            provider=row.provider,
            model=model,
            latency_ms=None,
            message="Não foi possível contatar o provedor.",
        )

    latency = int((perf_counter() - started) * 1000)
    if not (200 <= response.status_code < 300):
        status, message = _describe(response.status_code)
        return SttResult(
            ok=False,
            status=status,
            text="",
            provider=row.provider,
            model=model,
            latency_ms=latency,
            message=message,
        )

    try:
        data = response.json()
        text = (data.get("text") or "").strip()
    except (ValueError, AttributeError):
        return SttResult(
            ok=False,
            status="provider_error",
            text="",
            provider=row.provider,
            model=model,
            latency_ms=latency,
            message="Resposta inválida do provedor.",
        )
    return SttResult(
        ok=True,
        status="ok",
        text=text,
        provider=row.provider,
        model=model,
        latency_ms=latency,
        message="OK",
    )


async def tts_with_fallback(
    session: AsyncSession,
    user_id: uuid.UUID,
    text: str,
    *,
    voice: str | None = None,
    language: str | None = None,
    response_format: str = "mp3",
) -> tuple[TtsResult, list[str]]:
    chain = await resolve_chain(session, user_id, "tts", language)
    if not chain:
        return (
            TtsResult(
                ok=False,
                status="provider_error",
                audio_base64=None,
                content_type=None,
                provider=None,
                model=None,
                latency_ms=None,
                message="Nenhum provedor configurado para TTS.",
            ),
            [],
        )

    tried: list[str] = []
    last: TtsResult | None = None
    for target in chain:
        tried.append(target.provider)
        result = await tts_synthesize(
            target,
            text,
            voice=voice,
            response_format=response_format,
            language=language,
        )
        if result.ok:
            if target.credential is not None:
                target.credential.last_used_at = utcnow()
                await session.commit()
            return result, tried
        last = result
    assert last is not None
    return last, tried


async def stt_with_fallback(
    session: AsyncSession,
    user_id: uuid.UUID,
    audio_bytes: bytes,
    *,
    file_name: str = "audio.webm",
    content_type: str = "audio/webm",
    language: str | None = None,
) -> tuple[SttResult, list[str]]:
    chain = await resolve_chain(session, user_id, "stt", language)
    if not chain:
        return (
            SttResult(
                ok=False,
                status="provider_error",
                text="",
                provider=None,
                model=None,
                latency_ms=None,
                message="Nenhum provedor configurado para STT.",
            ),
            [],
        )

    tried: list[str] = []
    last: SttResult | None = None
    for target in chain:
        tried.append(target.provider)
        result = await stt_transcribe(
            target,
            audio_bytes,
            file_name=file_name,
            content_type=content_type,
            language=language,
        )
        if result.ok:
            if target.credential is not None:
                target.credential.last_used_at = utcnow()
                await session.commit()
            return result, tried
        last = result
    assert last is not None
    return last, tried
