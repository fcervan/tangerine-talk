"""Rotas de BYOK. Escopo sempre limitado ao usuário autenticado."""

from __future__ import annotations

import base64
import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.deps import CurrentUser, SessionDep
from ..config import settings
from ..models import ProviderCredential, ProviderRoute
from ..models.base import utcnow
from ..security.keys import encrypt_secret, mask_secret
from .catalog import (
    FALLBACK_ORDER,
    ProviderSlug,
    ProviderSpec,
    TaskName,
    default_voice_for,
    get_spec,
    public_catalog,
)
from .client import (
    RouteTarget,
    TestResult,
    image_generate,
    resolve_chain,
    test_connection,
    test_stt,
    test_tts,
)
from .kokoro import is_available as kokoro_available
from .routes import replace_routes as replace_user_routes
from .schemas import (
    ModelRoutesIn,
    ProviderIn,
    ProviderListOut,
    ProviderOut,
    ProviderTestOut,
    ProviderUpdateIn,
    RouteItem,
    RouteOut,
    validate_fields,
)

router = APIRouter(prefix="/me/providers", tags=["providers"])

ROUTE_ROLES: tuple[str, ...] = ("text", "stt", "tts", "image")


async def _find(
    session: AsyncSession, user_id: uuid.UUID, provider: str
) -> ProviderCredential | None:
    return await session.scalar(
        select(ProviderCredential).where(
            ProviderCredential.user_id == user_id,
            ProviderCredential.provider == provider,
        )
    )


def _default_base_url(spec: ProviderSpec) -> str:
    """O Ollama local pode vir da configuração do servidor, não do env do usuário."""
    if spec.slug == "ollama" and settings.ollama_base_url:
        url = settings.ollama_base_url.rstrip("/")
        return url if url.endswith("/v1") else f"{url}/v1"
    return spec.default_base_url


def _label(provider: str) -> str:
    spec = get_spec(provider)
    return spec.label if spec else provider


def _serialize(row: ProviderCredential) -> ProviderOut:
    spec = get_spec(row.provider)
    return ProviderOut(
        id=row.id,
        provider=row.provider,
        label=_label(row.provider),
        key_hint=row.key_hint,
        base_url=row.base_url,
        model=row.model,
        capabilities=sorted(spec.capabilities) if spec else [],
        is_active=row.is_active,
        last_tested_at=row.last_tested_at,
        last_used_at=row.last_used_at,
        last_error=row.last_error,
        created_at=row.created_at,
    )


def _route_item(route: ProviderRoute) -> RouteItem:
    return RouteItem(
        provider=route.provider,
        label=_label(route.provider),
        model=route.model,
        voice=route.voice,
    )


async def _routes_by_role(
    session: AsyncSession, user_id: uuid.UUID
) -> dict[str, list[RouteItem]]:
    rows = list(
        await session.scalars(
            select(ProviderRoute)
            .where(ProviderRoute.user_id == user_id)
            .order_by(ProviderRoute.role, ProviderRoute.sort_order, ProviderRoute.created_at)
        )
    )
    grouped: dict[str, list[RouteItem]] = {role: [] for role in ROUTE_ROLES}
    for row in rows:
        grouped.setdefault(row.role, []).append(_route_item(row))
    return grouped


@router.get("", response_model=ProviderListOut)
async def list_providers(user: CurrentUser, session: SessionDep) -> ProviderListOut:
    rows = list(
        await session.scalars(
            select(ProviderCredential)
            .where(ProviderCredential.user_id == user.id)
            .order_by(ProviderCredential.created_at)
        )
    )
    return ProviderListOut(
        items=[_serialize(row) for row in rows],
        catalog=public_catalog(),
        fallback_order=list(FALLBACK_ORDER),
        offline_mode=settings.offline_mode,
        routes=await _routes_by_role(session, user.id),
        local_tts_available=kokoro_available(),
    )


@router.put("/routes", response_model=ProviderListOut)
async def replace_routes(
    payload: ModelRoutesIn, user: CurrentUser, session: SessionDep
) -> ProviderListOut:
    """Substitui todas as rotas do usuário.

    Valida capacidade do papel, existência da credencial e provedor sem
    repetição dentro do mesmo papel.
    """
    text_routes = payload.routes.get("text", [])
    if "text" in payload.routes and not text_routes:
        raise HTTPException(
            status_code=422,
            detail="Escolha ao menos um provedor para gerar e corrigir exercícios.",
        )

    await replace_user_routes(session, user, payload.routes)
    await session.commit()

    rows = list(
        await session.scalars(
            select(ProviderCredential)
            .where(ProviderCredential.user_id == user.id)
            .order_by(ProviderCredential.created_at)
        )
    )
    return ProviderListOut(
        items=[_serialize(row) for row in rows],
        catalog=public_catalog(),
        fallback_order=list(FALLBACK_ORDER),
        offline_mode=settings.offline_mode,
        routes=await _routes_by_role(session, user.id),
        local_tts_available=kokoro_available(),
    )


@router.post("", response_model=ProviderOut, status_code=status.HTTP_201_CREATED)
async def create_provider(
    payload: ProviderIn, user: CurrentUser, session: SessionDep
) -> ProviderOut:
    spec = get_spec(payload.provider)
    if spec is None:
        raise HTTPException(status_code=400, detail="Provedor desconhecido.")
    if await _find(session, user.id, payload.provider) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este provedor já está cadastrado. Atualize a credencial existente.",
        )

    key = payload.api_key.strip() if payload.api_key else None
    base_url = payload.base_url or _default_base_url(spec)
    validate_fields(spec, key, base_url)

    row = ProviderCredential(
        user_id=user.id,
        provider=payload.provider,
        api_key_encrypted=encrypt_secret(key) if key else None,
        key_hint=mask_secret(key) if key else None,
        base_url=base_url,
        model=payload.model or spec.default_model,
        is_active=payload.is_active,
    )
    session.add(row)
    await session.commit()
    return _serialize(row)


@router.get("/route", response_model=RouteOut)
async def provider_route(
    user: CurrentUser,
    session: SessionDep,
    task: Annotated[TaskName, Query()] = "text",
    language: Annotated[str | None, Query(max_length=35)] = None,
) -> RouteOut:
    """Mostra a cadeia planejada para uma tarefa — sem chave alguma."""
    chain = await resolve_chain(session, user.id, task, language)
    return RouteOut(
        task=task,
        chain=[
            RouteItem(
                provider=target.provider,
                label=_label(target.provider),
                model=target.model,
                voice=target.voice,
            )
            for target in chain
        ],
        offline_mode=settings.offline_mode,
    )


@router.post("/{provider}/test", response_model=ProviderTestOut)
async def test_provider(
    provider: ProviderSlug,
    user: CurrentUser,
    session: SessionDep,
    task: Annotated[TaskName, Query()] = "text",
    language: Annotated[str | None, Query(max_length=35)] = None,
) -> ProviderTestOut:
    """Testa a rota no papel pedido.

    `text` faz uma chamada mínima de chat; `tts` sintetiza uma frase e
    devolve o áudio; `stt` manda um WAV curto ao provedor; `image` gera uma
    imagem pequena e devolve o arquivo.
    """
    spec = get_spec(provider)
    if spec is None:
        raise HTTPException(status_code=400, detail="Provedor desconhecido.")

    if spec.kind == "local_tts":
        # Engine local: não há credencial, só o motor e a voz escolhida.
        voice = default_voice_for(spec, language or "en-US")
        target = RouteTarget(
            provider=provider,
            model=spec.default_model,
            voice=voice,
            credential=None,
        )
        result, audio, content_type = await test_tts(target, language=language)
        return ProviderTestOut(
            provider=provider,
            ok=result.ok,
            status=result.status,
            message=result.message,
            latency_ms=result.latency_ms,
            audio_base64=(
                base64.b64encode(audio).decode() if audio is not None else None
            ),
            content_type=content_type,
        )

    row = await _find(session, user.id, provider)
    if row is None:
        raise HTTPException(status_code=404, detail="Credencial não encontrada.")

    audio_b64: str | None = None
    audio_type: str | None = None
    image_b64: str | None = None
    image_type: str | None = None
    if task == "tts":
        target = RouteTarget(
            provider=provider,
            model=row.model,
            voice=None,
            credential=row,
        )
        result, audio, audio_type = await test_tts(target, language=language)
        if audio is not None:
            audio_b64 = base64.b64encode(audio).decode()
    elif task == "stt":
        result = await test_stt(row)
    elif task == "image":
        if "image" not in spec.capabilities:
            raise HTTPException(
                status_code=422, detail=f"{spec.label} não gera imagens."
            )
        target = RouteTarget(
            provider=provider,
            model=spec.model_for("image"),
            voice=None,
            credential=row,
        )
        image_result = await image_generate(
            target,
            "a single orange fruit on a plain white background",
            size=settings.image_size,
        )
        result = TestResult(
            image_result.ok,
            image_result.status,
            image_result.message,
            image_result.latency_ms,
        )
        if image_result.image_bytes is not None:
            image_b64 = base64.b64encode(image_result.image_bytes).decode()
            image_type = image_result.content_type or "image/png"
    else:
        result = await test_connection(row)

    row.last_tested_at = utcnow()
    row.last_error = None if result.ok else result.message
    await session.commit()
    return ProviderTestOut(
        provider=provider,
        ok=result.ok,
        status=result.status,
        message=result.message,
        latency_ms=result.latency_ms,
        audio_base64=audio_b64,
        content_type=audio_type,
        image_base64=image_b64,
        image_content_type=image_type,
    )


@router.patch("/{provider}", response_model=ProviderOut)
async def update_provider(
    provider: ProviderSlug,
    payload: ProviderUpdateIn,
    user: CurrentUser,
    session: SessionDep,
) -> ProviderOut:
    row = await _find(session, user.id, provider)
    if row is None:
        raise HTTPException(status_code=404, detail="Credencial não encontrada.")
    spec = get_spec(provider)
    if spec is None:
        raise HTTPException(status_code=400, detail="Provedor desconhecido.")

    base_url = payload.base_url or row.base_url
    if payload.api_key is not None:
        key = payload.api_key.strip()
        validate_fields(spec, key, base_url)
        row.api_key_encrypted = encrypt_secret(key) if key else None
        row.key_hint = mask_secret(key) if key else None
    else:
        if spec.needs_key and row.api_key_encrypted is None:
            raise HTTPException(status_code=400, detail="Informe a chave de API.")
        validate_fields(spec, "cadastrada" if spec.needs_key else None, base_url)

    row.base_url = base_url
    if payload.model is not None:
        row.model = payload.model
    if payload.is_active is not None:
        row.is_active = payload.is_active
    row.last_error = None
    await session.commit()
    return _serialize(row)


@router.delete("/{provider}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_provider(provider: ProviderSlug, user: CurrentUser, session: SessionDep) -> None:
    row = await _find(session, user.id, provider)
    if row is None:
        raise HTTPException(status_code=404, detail="Credencial não encontrada.")
    await session.execute(
        delete(ProviderRoute).where(
            ProviderRoute.user_id == user.id,
            ProviderRoute.provider == provider,
        )
    )
    await session.delete(row)
    await session.commit()
