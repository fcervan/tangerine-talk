"""Inbox de notificações do usuário."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..auth.deps import CurrentUser, SessionDep
from ..models import UserNotification
from . import service

router = APIRouter(prefix="/me/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    id: uuid.UUID
    kind: str
    data: dict[str, object] = Field(default_factory=dict)
    read: bool
    created_at: datetime


class NotificationListOut(BaseModel):
    unread: int
    items: list[NotificationOut]


def _out(row: UserNotification) -> NotificationOut:
    return NotificationOut(
        id=row.id,
        kind=row.kind,
        data=row.data or {},
        read=row.read_at is not None,
        created_at=row.created_at,
    )


@router.get("", response_model=NotificationListOut)
async def list_notifications(
    user: CurrentUser, session: SessionDep
) -> NotificationListOut:
    rows, unread = await service.list_notifications(session, user.id)
    return NotificationListOut(unread=unread, items=[_out(row) for row in rows])


@router.post("/{notification_id}/read", response_model=NotificationOut)
async def read_notification(
    notification_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> NotificationOut:
    row = await service.mark_read(session, user.id, notification_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Notificação não encontrada.")
    await session.commit()
    return _out(row)


@router.post("/read-all")
async def read_all(user: CurrentUser, session: SessionDep) -> dict[str, int]:
    updated = await service.mark_all_read(session, user.id)
    await session.commit()
    return {"updated": updated}
