"""Motor de voz local (Kokoro) — TTS sem chave, dentro do processo da API.

O modelo mora num volume fora da imagem e é carregado sob demanda. A síntese
roda em threadpool (o onnxruntime solta a GIL), com um semáforo que limita a
concorrência, e o áudio é cacheado em disco por hash do pedido: repetir a
mesma frase não paga inferência de novo.

Nenhum download acontece em runtime: o modelo é instalado pelo comando
`python -m app.cli download-kokoro`.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import settings

MODEL_FILENAME = "kokoro-v1.0.onnx"
VOICES_FILENAME = "voices-v1.0.bin"

# Código de voz do espeak-ng por idioma do produto.
ESPEAK_LANG: dict[str, str] = {
    "en": "en-us",
    "es": "es",
    "fr": "fr-fr",
    "it": "it",
    "ja": "ja",
    "pt": "pt-br",
    "zh": "cmn",
}

MISSING_MODEL_MESSAGE = "O motor de voz local não está instalado neste servidor."
LOAD_ERROR_MESSAGE = "O motor de voz local não conseguiu carregar o modelo."
SYNTHESIS_ERROR_MESSAGE = "O motor de voz local falhou ao gerar o áudio."
TEXT_TOO_LONG_MESSAGE = "O texto é longo demais para uma única síntese."


class KokoroError(RuntimeError):
    """Falha do motor local. A mensagem já está pronta para a interface."""


class KokoroUnavailableError(KokoroError):
    """O engine não está pronto: modelo ausente ou falha ao carregar."""


class KokoroInputError(KokoroError):
    """O pedido é inválido (texto longo demais, voz inexistente)."""


@dataclass(frozen=True, slots=True)
class SynthesisRequest:
    text: str
    voice: str
    language: str
    speed: float


_engine: Any | None = None
_engine_lock = threading.Lock()

_semaphore: asyncio.Semaphore | None = None
_semaphore_loop: asyncio.AbstractEventLoop | None = None


def model_path() -> Path:
    return Path(settings.kokoro_model_path)


def voices_path() -> Path:
    return Path(settings.kokoro_voices_path)


def cache_dir() -> Path:
    return Path(settings.kokoro_cache_dir)


def is_available() -> bool:
    """O motor pode ser usado agora (modelo e vozes no lugar)."""
    if not settings.kokoro_enabled:
        return False
    return model_path().is_file() and voices_path().is_file()


def espeak_lang(language: str | None) -> str:
    """Código de idioma do espeak-ng para o fonemizador."""
    base = (language or "en-US").split("-", 1)[0].lower()
    return ESPEAK_LANG.get(base, "en-us")


def _load_engine() -> Any:
    """Carrega o modelo uma vez por processo (thread-safe)."""
    global _engine
    if _engine is not None:
        return _engine
    with _engine_lock:
        if _engine is not None:
            return _engine
        if not is_available():
            raise KokoroUnavailableError(MISSING_MODEL_MESSAGE)
        try:
            from kokoro_onnx import Kokoro

            _engine = Kokoro(str(model_path()), str(voices_path()))
        except Exception as exc:  # pragma: no cover - depende do ambiente
            raise KokoroUnavailableError(LOAD_ERROR_MESSAGE) from exc
    return _engine


def _get_semaphore() -> asyncio.Semaphore:
    """Semáforo de concorrência, recriado se o event loop mudar (testes)."""
    global _semaphore, _semaphore_loop
    loop = asyncio.get_running_loop()
    if _semaphore is None or _semaphore_loop is not loop:
        _semaphore = asyncio.Semaphore(max(1, settings.kokoro_max_concurrency))
        _semaphore_loop = loop
    return _semaphore


def _cache_key(request: SynthesisRequest) -> str:
    raw = "|".join(
        [
            request.text,
            request.voice,
            request.language,
            f"{request.speed:.3f}",
            MODEL_FILENAME,
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _cache_file(request: SynthesisRequest) -> Path:
    key = _cache_key(request)
    return cache_dir() / key[:2] / f"{key}.wav"


def _read_cache(request: SynthesisRequest) -> bytes | None:
    path = _cache_file(request)
    try:
        return path.read_bytes()
    except OSError:
        return None


def _write_cache(request: SynthesisRequest, data: bytes) -> None:
    """Cache é otimização: uma falha de disco não pode derrubar a síntese."""
    path = _cache_file(request)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_bytes(data)
        temporary.replace(path)
    except OSError:
        return


def _encode_wav(samples: Any, sample_rate: int) -> bytes:
    try:
        import soundfile as sf  # type: ignore[import-untyped]
    except Exception as exc:  # pragma: no cover - dependência declarada
        raise KokoroUnavailableError(LOAD_ERROR_MESSAGE) from exc
    buffer = io.BytesIO()
    sf.write(buffer, samples, sample_rate, format="WAV", subtype="PCM_16")
    return buffer.getvalue()


def _synthesize_sync(request: SynthesisRequest) -> bytes:
    engine = _load_engine()
    try:
        samples, sample_rate = engine.create(
            request.text,
            voice=request.voice,
            speed=request.speed,
            lang=espeak_lang(request.language),
        )
    except ValueError as exc:
        raise KokoroInputError(TEXT_TOO_LONG_MESSAGE) from exc
    except Exception as exc:
        raise KokoroUnavailableError(SYNTHESIS_ERROR_MESSAGE) from exc
    return _encode_wav(samples, sample_rate)


async def synthesize(
    text: str,
    *,
    voice: str,
    language: str,
    speed: float | None = None,
) -> bytes:
    """Gera um WAV com a voz escolhida. Lança `KokoroError` em caso de falha."""
    clean_text = text.strip()
    if not clean_text:
        raise KokoroInputError("O texto não pode estar vazio.")
    request = SynthesisRequest(
        text=clean_text,
        voice=voice,
        language=language,
        speed=speed if speed is not None else settings.kokoro_speed,
    )

    cached = _read_cache(request)
    if cached is not None:
        return cached

    async with _get_semaphore():
        data = await asyncio.to_thread(_synthesize_sync, request)

    _write_cache(request, data)
    return data


def reset_engine() -> None:
    """Descarta o modelo carregado (usado em testes e no CLI)."""
    global _engine
    with _engine_lock:
        _engine = None
