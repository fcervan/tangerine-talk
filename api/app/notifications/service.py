"""Leitura e escrita do inbox de notificações."""

from __future__ import annotations

import uuid
from typing import Any, cast

from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import UserNotification
from ..models.base import utcnow, uuid7


async def notify(
    session: AsyncSession, user_id: uuid.UUID, kind: str, **data: Any
) -> UserNotification:
    """Cria uma notificação (sem commit: entra na transação de quem chamou)."""
    notification = UserNotification(
        id=uuid7(), user_id=user_id, kind=kind, data=data
    )
    session.add(notification)
    return notification


async def list_notifications(
    session: AsyncSession, user_id: uuid.UUID, limit: int = 20
) -> tuple[list[UserNotification], int]:
    rows = list(
        await session.scalars(
            select(UserNotification)
            .where(UserNotification.user_id == user_id)
            .order_by(UserNotification.created_at.desc())
            .limit(limit)
        )
    )
    unread = int(
        await session.scalar(
            select(func.count())
            .select_from(UserNotification)
            .where(
                UserNotification.user_id == user_id,
                UserNotification.read_at.is_(None),
            )
        )
        or 0
    )
    return rows, unread


async def mark_read(
    session: AsyncSession, user_id: uuid.UUID, notification_id: uuid.UUID
) -> UserNotification | None:
    row = await session.scalar(
        select(UserNotification).where(
            UserNotification.id == notification_id, UserNotification.user_id == user_id
        )
    )
    if row is not None and row.read_at is None:
        row.read_at = utcnow()
    return row


async def mark_all_read(session: AsyncSession, user_id: uuid.UUID) -> int:
    result = await session.execute(
        update(UserNotification)
        .where(UserNotification.user_id == user_id, UserNotification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    return int(cast(CursorResult[Any], result).rowcount or 0)
