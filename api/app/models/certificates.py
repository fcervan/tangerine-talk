"""Certificados de conclusão de um nível num idioma."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .base import Timestamp, UUIDBinary, utcnow, uuid7


class Certificate(Base):
    """Um certificado por usuário, idioma e nível.

    `code` é o que aparece no documento e pode ser verificado em
    `/certificates/verify/{code}` sem login (só os dados do certificado).
    """

    __tablename__ = "certificates"
    __table_args__ = (
        UniqueConstraint("user_id", "language", "level", name="uq_certificate_user_lang_level"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    language: Mapped[str] = mapped_column(String(35))
    level: Mapped[str] = mapped_column(String(2))
    code: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    issued_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
