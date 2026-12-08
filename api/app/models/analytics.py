"""Métricas de Web Vitals enviadas pelo navegador, só com opt-in.

Não há usuário, IP, cookie ou user-agent na tabela: o objetivo é medir a
performance real (LCP, INP, CLS) por rota, não rastrear pessoas.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Float, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .base import Timestamp, UUIDBinary, utcnow, uuid7


class WebVital(Base):
    __tablename__ = "web_vitals"

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    metric: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    rating: Mapped[str] = mapped_column(String(24), nullable=False, default="good")
    path: Mapped[str] = mapped_column(String(160), nullable=False, default="/")
    created_at: Mapped[datetime] = mapped_column(
        Timestamp, nullable=False, default=utcnow
    )

    __table_args__ = (Index("ix_web_vitals_metric_created", "metric", "created_at"),)
