"""Notificações do usuário (inbox interno).

O envio é server-side e o texto é montado no front pelas chaves `kind` +
`data`: nada de conteúdo de terceiros nem dados pessoais no payload.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Date, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .base import Timestamp, UUIDBinary, utcnow, uuid7


class UserNotification(Base):
    __tablename__ = "user_notifications"
    __table_args__ = (Index("ix_notification_user_created", "user_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # Ex.: "league_week", "daily_goal", "reminder".
    kind: Mapped[str] = mapped_column(String(32))
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    read_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    # Quando o push correspondente saiu (o worker varre os pendentes).
    pushed_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class PushSubscription(Base):
    """Inscrição Web Push de um navegador/aparelho.

    O `endpoint` e as chaves vêm do `PushManager.subscribe()` do navegador:
    são opacos e só servem para enviar a mensagem. Nenhum dado pessoal entra
    aqui — o `timezone` existe apenas para acertar o horário do lembrete.
    """

    __tablename__ = "push_subscriptions"
    __table_args__ = (Index("ix_push_subscription_user", "user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE")
    )
    # Um endpoint identifica um navegador; o mesmo usuário pode ter vários.
    endpoint: Mapped[str] = mapped_column(String(512), unique=True)
    p256dh: Mapped[str] = mapped_column(String(255))
    auth: Mapped[str] = mapped_column(String(255))
    # Fuso IANA (ex.: America/Sao_Paulo) enviado pelo navegador.
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    reminder_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Último dia (no fuso local) em que o lembrete foi enviado.
    last_reminder_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        Timestamp, default=utcnow, onupdate=utcnow
    )
