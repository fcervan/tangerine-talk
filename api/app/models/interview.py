"""Entrevistas com IA, currículo profissional (CV) e gravações.

O CV profissional é separado do `CurriculumDocument`: aquele é o material de
estudo que origina a trilha; este é o histórico do candidato usado para gerar
perguntas de entrevista.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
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


class Resume(Base):
    """Currículo profissional do usuário (um ativo por vez)."""

    __tablename__ = "resumes"
    __table_args__ = (
        CheckConstraint("source IN ('upload','text')", name="ck_resumes_source"),
        Index("ix_resumes_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(160), default="Meu currículo")
    # Idioma em que o CV está escrito (BCP-47) — só informativo.
    language: Mapped[str | None] = mapped_column(String(35), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="text")
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    raw_text: Mapped[str] = mapped_column(Text, default="")
    # Estrutura extraída (cargo-alvo, experiências, habilidades...).
    profile: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)


class InterviewSession(Base):
    """Uma entrevista. `script` guarda o estado do roteiro nos estágios guiados."""

    __tablename__ = "interview_sessions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('active','completed','abandoned')", name="ck_interview_sessions_status"
        ),
        CheckConstraint(
            "mode IN ('vocab','resume','job','open')", name="ck_interview_sessions_mode"
        ),
        Index("ix_interview_sessions_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    target_language: Mapped[str] = mapped_column(String(35))
    ui_language: Mapped[str] = mapped_column(String(35), default="pt-BR")
    stage: Mapped[int] = mapped_column(Integer, default=0)
    mode: Mapped[str] = mapped_column(String(16), default="vocab")
    resume_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDBinary, ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True
    )
    job_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    script_key: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # {"step": int, "retries": int} nos estágios guiados.
    script: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active")
    turn_count: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    report: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    xp_awarded: Mapped[int] = mapped_column(Integer, default=0)
    last_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    started_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class InterviewTurn(Base):
    """Um turno da conversa: fala do entrevistador ou resposta do candidato."""

    __tablename__ = "interview_turns"
    __table_args__ = (
        CheckConstraint("role IN ('interviewer','candidate')", name="ck_interview_turns_role"),
        UniqueConstraint("session_id", "seq", name="uq_interview_turns_seq"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("interview_sessions.id", ondelete="CASCADE"), index=True
    )
    seq: Mapped[int] = mapped_column(Integer, default=0)
    role: Mapped[str] = mapped_column(String(16))
    # Texto no idioma estudado (o que foi dito).
    text: Mapped[str] = mapped_column(Text, default="")
    # Tradução na língua da interface (dica / legenda).
    translation: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    meta: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class InterviewRecording(Base):
    """Vídeo (ou áudio) de uma entrevista. Um por sessão; o arquivo vive em disco."""

    __tablename__ = "interview_recordings"
    __table_args__ = (
        CheckConstraint(
            "status IN ('uploading','ready','failed')", name="ck_interview_recordings_status"
        ),
        UniqueConstraint("session_id", name="uq_interview_recordings_session"),
        Index("ix_interview_recordings_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("interview_sessions.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    storage_path: Mapped[str] = mapped_column(String(400), default="")
    content_type: Mapped[str] = mapped_column(String(80), default="video/webm")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="uploading")
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)
