"""Credencial de provedor de IA por usuário (BYOK)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .base import Timestamp, UUIDBinary, utcnow, uuid7


class ProviderCredential(Base):
    """Chave do próprio usuário, cifrada em repouso.

    A coluna `api_key_encrypted` nunca sai da API. `key_hint` é só uma dica
    visual (`sk-…a1b2`) para a pessoa reconhecer a chave cadastrada.
    """

    __tablename__ = "provider_credentials"
    __table_args__ = (
        CheckConstraint(
            "provider IN "
            "('anthropic','azure','groq','nvidia','ollama_cloud','ollama','openai',"
            "'openrouter','kokoro')",
            name="ck_provider_credentials_provider",
        ),
        UniqueConstraint("user_id", "provider", name="uq_provider_credentials_user_provider"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(32))
    api_key_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    key_hint: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # Engines locais (Kokoro) não têm URL; provedores HTTP sempre têm.
    base_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    model: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(default=True)
    last_tested_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)


class ProviderRoute(Base):
    """Quem atende cada papel (texto, STT, TTS, imagem), em ordem.

    A credencial guarda a chave; a rota guarda provedor + modelo + voz.
    `sort_order = 0` é o principal; os demais são fallbacks.
    """

    __tablename__ = "provider_routes"
    __table_args__ = (
        CheckConstraint(
            "role IN ('text','stt','tts','image')",
            name="ck_provider_routes_role",
        ),
        UniqueConstraint(
            "user_id", "role", "provider", name="uq_provider_routes_user_role_provider"
        ),
        Index("ix_provider_routes_user_role_order", "user_id", "role", "sort_order"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(120))
    voice: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)
