"""Programa de aprendizagem gerado por usuário, currículo e jobs.

O conteúdo oficial continua nas tabelas de `content.py`. O que o usuário
escolhe no onboarding vira um `LearningProgram`; as unidades e lições geradas
apontam para ele e guardam o dono para isolamento.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .base import Timestamp, UUIDBinary, utcnow, uuid7
from .constants import (
    CURRICULUM_SOURCE_TYPES,
    LEVELS,
    PROGRAM_MODES,
    PROGRAM_STATUSES,
)

LongText = Text().with_variant(mysql.LONGTEXT(), "mysql")


def _quoted(values: tuple[str, ...]) -> str:
    return ",".join(f"'{value}'" for value in values)


_LEVEL_CHECK = f"level IN ({_quoted(LEVELS)})"
_MODE_CHECK = f"mode IN ({_quoted(PROGRAM_MODES)})"
_STATUS_CHECK = f"status IN ({_quoted(PROGRAM_STATUSES)})"
_SOURCE_CHECK = f"source_type IN ({_quoted(CURRICULUM_SOURCE_TYPES)})"


class CurriculumDocument(Base):
    """Material do usuário: arquivo, texto colado ou URL importada."""

    __tablename__ = "curriculum_documents"
    __table_args__ = (
        CheckConstraint(_SOURCE_CHECK, name="ck_curriculum_documents_source"),
        Index("ix_curriculum_documents_user", "user_id", "created_at"),
        Index("ix_curriculum_documents_hash", "content_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    source_type: Mapped[str] = mapped_column(String(16))
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    content_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    extracted_text: Mapped[str] = mapped_column(LongText)
    # Outline estruturado produzido pela aplicação: unidades, lições e objetivos.
    outline: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    fetched_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)


class LearningProgram(Base):
    """O programa que o usuário está estudando em um idioma/nível."""

    __tablename__ = "learning_programs"
    __table_args__ = (
        CheckConstraint(_LEVEL_CHECK, name="ck_learning_programs_level"),
        CheckConstraint(_MODE_CHECK, name="ck_learning_programs_mode"),
        CheckConstraint(_STATUS_CHECK, name="ck_learning_programs_status"),
        Index("ix_learning_programs_user_active", "user_id", "is_active"),
        Index("ix_learning_programs_target_level", "target_language", "level"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    target_language: Mapped[str] = mapped_column(String(35), index=True)
    level: Mapped[str] = mapped_column(String(8))
    mode: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    curriculum_document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDBinary,
        ForeignKey("curriculum_documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Contagens planejadas e já produzidas. O percentual é derivado na API.
    total_units: Mapped[int] = mapped_column(Integer, default=0)
    total_lessons: Mapped[int] = mapped_column(Integer, default=0)
    total_exercises: Mapped[int] = mapped_column(Integer, default=0)
    generated_units: Mapped[int] = mapped_column(Integer, default=0)
    generated_lessons: Mapped[int] = mapped_column(Integer, default=0)
    generated_exercises: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)


class GenerationJob(Base):
    """Fila persistida da geração em background.

    O worker lê os jobs pendentes, avança etapa por etapa e marca cada lição
    pronta. Reiniciar a API não perde trabalho: o job é retomável.
    """

    __tablename__ = "generation_jobs"
    __table_args__ = (
        CheckConstraint(_STATUS_CHECK, name="ck_generation_jobs_status"),
        Index("ix_generation_jobs_pending", "status", "created_at"),
        Index("ix_generation_jobs_user", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    program_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("learning_programs.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    total_lessons: Mapped[int] = mapped_column(Integer, default=0)
    done_lessons: Mapped[int] = mapped_column(Integer, default=0)
    total_exercises: Mapped[int] = mapped_column(Integer, default=0)
    done_exercises: Mapped[int] = mapped_column(Integer, default=0)
    current_label: Mapped[str | None] = mapped_column(String(160), nullable=True)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Provedor/modelo que responderam a última lição gerada (o fallback pode
    # ser diferente do principal configurado).
    last_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)


class UserErrorNote(Base):
    """Caderno de erros: um registro por exercício errado.

    `resolved_at` é preenchido quando o aluno acerta o exercício de novo; a
    linha fica para o histórico e para a contagem de erros.
    """

    __tablename__ = "user_error_notes"
    __table_args__ = (
        UniqueConstraint("user_id", "exercise_id", name="uq_error_note_user_exercise"),
        Index("ix_error_note_user_open", "user_id", "resolved_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("exercises.id", ondelete="CASCADE"), index=True
    )
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("lessons.id", ondelete="CASCADE"), index=True
    )
    skill: Mapped[str | None] = mapped_column(String(16), nullable=True)
    wrong_count: Mapped[int] = mapped_column(Integer, default=1)
    last_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)


class UserExerciseAttempt(Base):
    """Tentativa por exercício: alimenta painel, missões e progresso por habilidade."""

    __tablename__ = "user_exercise_attempts"
    __table_args__ = (
        Index("ix_exercise_attempts_user_created", "user_id", "created_at"),
        Index("ix_exercise_attempts_user_skill", "user_id", "skill"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("lessons.id", ondelete="CASCADE"), index=True
    )
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("exercises.id", ondelete="CASCADE"), index=True
    )
    skill: Mapped[str | None] = mapped_column(String(16), nullable=True)
    is_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Como a nota foi decidida: `deterministic`, `llm`, `fallback` ou
    # `client_legacy` (compatibilidade com clientes antigos).
    graded_by: Mapped[str | None] = mapped_column(String(24), nullable=True)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    grader_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    grader_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    grader_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class ExerciseGradeCache(Base):
    """Veredito do juiz semântico para não repetir a mesma chamada de LLM.

    A chave inclui o usuário porque a credencial/rota é dele e a resposta pode
    conter texto pessoal (texto aberto). A versão do prompt entra na chave para
    invalidar o cache quando as regras de correção mudarem.
    """

    __tablename__ = "exercise_grade_cache"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "exercise_id",
            "answer_hash",
            "prompt_version",
            name="uq_grade_cache_answer",
        ),
        Index("ix_grade_cache_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    exercise_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("exercises.id", ondelete="CASCADE"), index=True
    )
    answer_hash: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[int] = mapped_column(Integer, default=1)
    correct: Mapped[bool] = mapped_column(Boolean)
    score: Mapped[int] = mapped_column(Integer)
    expected: Mapped[str] = mapped_column(Text)
    feedback: Mapped[str | None] = mapped_column(Text, nullable=True)
    corrected_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    items: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
