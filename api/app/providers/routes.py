"""Regras de escrita das rotas por papel.

Compartilhadas entre o onboarding (`POST /me/onboarding`) e a tela de
provedores (`PUT /me/providers/routes`) para que as valições sejam idênticas.
"""

from __future__ import annotations

import uuid
from typing import cast

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import ProviderCredential, ProviderRoute, User
from .catalog import TASK_CAPABILITIES, TaskName, get_spec
from .schemas import ProviderRouteIn

ROUTE_ROLES: tuple[str, ...] = ("text", "stt", "tts", "image")


async def _credentials_by_provider(
    session: AsyncSession, user_id: uuid.UUID
) -> dict[str, ProviderCredential]:
    return {
        row.provider: row
        for row in await session.scalars(
            select(ProviderCredential).where(ProviderCredential.user_id == user_id)
        )
    }


async def validate_routes(
    session: AsyncSession,
    user_id: uuid.UUID,
    routes: dict[str, list[ProviderRouteIn]],
) -> None:
    """Confere papel, capacidade e credencial antes de gravar."""
    credentials = await _credentials_by_provider(session, user_id)
    for role, items in routes.items():
        needed = TASK_CAPABILITIES.get(cast(TaskName, role), frozenset({"chat"}))
        for entry in items:
            spec = get_spec(entry.provider)
            if spec is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Provedor desconhecido.",
                )
            if not needed.issubset(spec.capabilities):
                raise HTTPException(
                    status_code=422,
                    detail=f"{spec.label} não atende esta tarefa.",
                )
            if spec.needs_key and entry.provider not in credentials:
                raise HTTPException(
                    status_code=422,
                    detail=f"Cadastre a chave de {spec.label} antes de usá-lo.",
                )


async def replace_routes(
    session: AsyncSession,
    user: User,
    routes: dict[str, list[ProviderRouteIn]],
) -> None:
    """Substitui todas as rotas do usuário e ajusta os campos legados."""
    await validate_routes(session, user.id, routes)

    await session.execute(delete(ProviderRoute).where(ProviderRoute.user_id == user.id))
    for role, items in routes.items():
        for order, entry in enumerate(items):
            session.add(
                ProviderRoute(
                    user_id=user.id,
                    role=role,
                    sort_order=order,
                    provider=entry.provider,
                    model=entry.model,
                    voice=entry.voice,
                    is_active=True,
                )
            )

    text_routes = routes.get("text", [])
    user.inference_provider = text_routes[0].provider if text_routes else None
    user.inference_fallbacks = [item.provider for item in text_routes[1:]]

    credentials = await _credentials_by_provider(session, user.id)
    for entry in text_routes:
        row = credentials.get(entry.provider)
        if row is not None:
            row.model = entry.model


async def routes_by_role(
    session: AsyncSession, user_id: uuid.UUID
) -> dict[str, list[ProviderRoute]]:
    rows = list(
        await session.scalars(
            select(ProviderRoute)
            .where(ProviderRoute.user_id == user_id)
            .order_by(ProviderRoute.role, ProviderRoute.sort_order, ProviderRoute.created_at)
        )
    )
    grouped: dict[str, list[ProviderRoute]] = {role: [] for role in ROUTE_ROLES}
    for row in rows:
        grouped.setdefault(row.role, []).append(row)
    return grouped
