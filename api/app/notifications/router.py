"""Inbox de notificações do usuário e inscrições Web Push."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..auth.deps import CurrentUser, SessionDep
from ..config import settings
from ..models import UserNotification
from . import push, service

router = APIRouter(prefix="/me/notifications", tags=["notifications"])


class NotificationOut(BaseModel):
    id: uuid.UUID
    kind: str
    data: dict[str, object] = Field(default_factory=dict)
    read: bool
    created_at: datetime


class PushStatusOut(BaseModel):
    subscribed: bool
    reminder_enabled: bool


class NotificationListOut(BaseModel):
    unread: int
    items: list[NotificationOut]
    push: PushStatusOut


class PushKeysIn(BaseModel):
    p256dh: str = Field(min_length=16, max_length=255)
    auth: str = Field(min_length=8, max_length=255)


class PushSubscribeIn(BaseModel):
    endpoint: str = Field(min_length=8, max_length=512)
    keys: PushKeysIn
    timezone: str = Field(default="UTC", max_length=64)
    reminder_enabled: bool = True


class PushUnsubscribeIn(BaseModel):
    endpoint: str = Field(min_length=8, max_length=512)


class PushKeyOut(BaseModel):
    enabled: bool
    key: str


class PushSubscriptionOut(BaseModel):
    id: uuid.UUID
    reminder_enabled: bool
    timezone: str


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
    subscribed, reminder_enabled = await push.status(session, user.id)
    return NotificationListOut(
        unread=unread,
        items=[_out(row) for row in rows],
        push=PushStatusOut(
            subscribed=subscribed, reminder_enabled=reminder_enabled
        ),
    )


@router.get("/push/key", response_model=PushKeyOut)
async def push_key(user: CurrentUser) -> PushKeyOut:
    """Chave pública VAPID para o navegador assinar o `PushManager`."""
    if not settings.push_enabled:
        return PushKeyOut(enabled=False, key="")
    return PushKeyOut(enabled=True, key=push.public_key())


@router.post("/push/subscribe", response_model=PushSubscriptionOut)
async def subscribe(
    payload: PushSubscribeIn, user: CurrentUser, session: SessionDep
) -> PushSubscriptionOut:
    if not settings.push_enabled:
        raise HTTPException(status_code=503, detail="Notificações push desabilitadas.")
    row = await push.save_subscription(
        session,
        user.id,
        endpoint=payload.endpoint,
        p256dh=payload.keys.p256dh,
        auth=payload.keys.auth,
        timezone=payload.timezone,
        reminder_enabled=payload.reminder_enabled,
    )
    await session.commit()
    return PushSubscriptionOut(
        id=row.id,
        reminder_enabled=row.reminder_enabled,
        timezone=row.timezone,
    )


@router.post("/push/unsubscribe")
async def unsubscribe(
    payload: PushUnsubscribeIn, user: CurrentUser, session: SessionDep
) -> dict[str, bool]:
    removed = await push.delete_subscription(session, user.id, payload.endpoint)
    await session.commit()
    return {"removed": removed}


@router.post("/push/test")
async def test_push(user: CurrentUser, session: SessionDep) -> dict[str, int]:
    """Envia uma mensagem de teste para os aparelhos inscritos do usuário."""
    sent = await push.send_to_user(session, user.id, push.test_payload(user.ui_language))
    await session.commit()
    return {"sent": sent}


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
