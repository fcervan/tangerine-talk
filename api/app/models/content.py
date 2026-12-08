"""Modelos de conteúdo: trilha, lições, itens, exercícios e baralhos oficiais.

MySQL é a fonte da verdade. Qdrant, quando entrar, será índice derivado —
nunca o lugar onde o currículo de fato vive.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .base import Timestamp, UUIDBinary, utcnow, uuid7
from .constants import EXERCISE_SKILLS, EXERCISE_TYPES, LEVELS


def _quoted(values: tuple[str, ...]) -> str:
    return ",".join(f"'{value}'" for value in values)


_LEVEL_CHECK = f"level IN ({_quoted(LEVELS)})"
_EXERCISE_TYPE_CHECK = f"type IN ({_quoted(EXERCISE_TYPES)})"
_EXERCISE_SKILL_CHECK = f"skill IS NULL OR skill IN ({_quoted(EXERCISE_SKILLS)})"


class Unit(Base):
    """Nó da trilha. Pré-requisito forma a árvore; `order_index` ordena irmãos."""

    __tablename__ = "units"
    __table_args__ = (
        CheckConstraint(_LEVEL_CHECK, name="ck_units_level"),
        # `scope` separa o seed oficial (`official`) dos programas gerados
        # (`program:<uuid>`), sem depender de NULL em constraint única.
        UniqueConstraint(
            "target_language", "slug", "scope", name="uq_units_target_slug_scope"
        ),
        Index("ix_units_program_id", "program_id"),
        Index("ix_units_owner_user_id", "owner_user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    target_language: Mapped[str] = mapped_column(String(35), index=True)
    level: Mapped[str] = mapped_column(String(8))
    slug: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    # Unidade oficial (NULL) ou gerada para um programa do usuário.
    program_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDBinary,
        ForeignKey("learning_programs.id", ondelete="CASCADE"),
        nullable=True,
    )
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    scope: Mapped[str] = mapped_column(String(40), default="official")
    # Trecho do currículo que originou a unidade (quando houver).
    source_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    prerequisite_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDBinary, ForeignKey("units.id", ondelete="SET NULL"), nullable=True
    )
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)


class Lesson(Base):
    __tablename__ = "lessons"
    __table_args__ = (
        CheckConstraint("kind IN ('lesson','review')", name="ck_lessons_kind"),
        UniqueConstraint("unit_id", "slug", name="uq_lessons_unit_slug"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    unit_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("units.id", ondelete="CASCADE"), index=True
    )
    slug: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(160))
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(16), default="lesson")
    xp_reward: Mapped[int] = mapped_column(Integer, default=10)
    # Trecho do currículo que originou a lição (quando houver).
    source_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)


class Item(Base):
    """Palavra ou frase no idioma estudado. Glossas ficam em `item_translations`."""

    __tablename__ = "items"
    __table_args__ = (CheckConstraint("kind IN ('word','phrase')", name="ck_items_kind"),)

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("lessons.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(16), default="word")
    front_text: Mapped[str] = mapped_column(String(255))
    example: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Trecho do currículo que originou o item (quando houver).
    source_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class ItemTranslation(Base):
    """Glossa por locale da interface. Fallback técnico é sempre `pt-BR`."""

    __tablename__ = "item_translations"

    item_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("items.id", ondelete="CASCADE"), primary_key=True
    )
    locale: Mapped[str] = mapped_column(String(35), primary_key=True)
    gloss: Mapped[str] = mapped_column(String(500))


class Exercise(Base):
    """Exercício pronto para o player da Fase 4.

    `image_prompt` descreve o objeto a desenhar (usado pelo papel `image`) e
    `image_static` aponta o arquivo do pacote estático que serve de reserva
    quando o usuário não tem provedor de imagem configurado.
    """

    __tablename__ = "exercises"
    __table_args__ = (
        CheckConstraint(_EXERCISE_TYPE_CHECK, name="ck_exercises_type"),
        CheckConstraint(_EXERCISE_SKILL_CHECK, name="ck_exercises_skill"),
        Index("ix_exercises_lesson_skill", "lesson_id", "skill"),
        Index("ix_exercises_skill", "skill"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("lessons.id", ondelete="CASCADE"), index=True
    )
    item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDBinary, ForeignKey("items.id", ondelete="SET NULL"), nullable=True
    )
    type: Mapped[str] = mapped_column(String(24))
    # Habilidade da home: speaking, listening, writing ou testing.
    skill: Mapped[str | None] = mapped_column(String(16), nullable=True)
    prompt: Mapped[str] = mapped_column(String(500))
    answer: Mapped[str] = mapped_column(String(500))
    options: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    # Conteúdo específico do subtipo: tiles, pares, áudio, transcrição etc.
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # Texto que o TTS deve falar nos exercícios de escuta/fala.
    audio_text: Mapped[str | None] = mapped_column(String(500), nullable=True)
    explanation: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Trecho do currículo que originou o exercício (quando houver).
    source_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    image_prompt: Mapped[str | None] = mapped_column(String(500), nullable=True)
    image_static: Mapped[str | None] = mapped_column(String(120), nullable=True)
    validated_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True)
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class Deck(Base):
    """Baralho: oficiais (currículo) ou próprios do usuário.

    - Oficiais: `is_official=True`, `user_id=NULL`, únicos por `target_language` + `slug`
    - Próprios: `is_official=False`, `user_id` preenchido, únicos por `user_id` + `slug`
    """

    __tablename__ = "decks"
    __table_args__ = (
        CheckConstraint("level IN ('A1','A2','B1','B2','C1','C2')", name="ck_decks_level"),
        UniqueConstraint("target_language", "slug", name="uq_decks_target_slug"),
        UniqueConstraint("user_id", "slug", name="uq_decks_user_slug"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    target_language: Mapped[str] = mapped_column(String(35), index=True)
    level: Mapped[str] = mapped_column(String(2))
    slug: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_official: Mapped[bool] = mapped_column(Boolean, default=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)


class DeckItem(Base):
    __tablename__ = "deck_items"

    deck_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("decks.id", ondelete="CASCADE"), primary_key=True
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("items.id", ondelete="CASCADE"), primary_key=True
    )


class UserDeckCard(Base):
    """Carta de um baralho próprio: frente, verso e exemplo.

    Baralhos próprios não entram no currículo, então a carta não é um `Item`
    de lição: vive aqui, ligada só ao `Deck` do usuário (e cai em cascata com
    ele). O SRS da carta fica em `UserCardSRS`.
    """

    __tablename__ = "user_deck_cards"
    __table_args__ = (
        UniqueConstraint("deck_id", "front_text", name="uq_user_card_front"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    deck_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("decks.id", ondelete="CASCADE"), index=True
    )
    front_text: Mapped[str] = mapped_column(String(200))
    back_text: Mapped[str] = mapped_column(String(300))
    example: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow, onupdate=utcnow)


class UserLessonProgress(Base):
    """Conclusão mínima por lição — alimenta o status da trilha."""

    __tablename__ = "user_lesson_progress"
    __table_args__ = (UniqueConstraint("user_id", "lesson_id", name="uq_progress_user_lesson"),)

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    lesson_id: Mapped[uuid.UUID] = mapped_column(
        UUIDBinary, ForeignKey("lessons.id", ondelete="CASCADE"), index=True
    )
    completed_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)


class OutboxEventType(StrEnum):
    ITEM_UPSERT = "item_upsert"
    ITEM_DELETE = "item_delete"
    DECK_UPSERT = "deck_upsert"
    DECK_DELETE = "deck_delete"


class ContentOutbox(Base):
    """Outbox para sincronização MySQL → Qdrant.

    Eventos são inseridos na mesma transação que altera o conteúdo.
    Um worker periódico lê e aplica no Qdrant.
    """

    __tablename__ = "content_outbox"
    __table_args__ = (
        {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_as_cs"},
    )

    id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, primary_key=True, default=uuid7)
    event_type: Mapped[str] = mapped_column(SAEnum(OutboxEventType), nullable=False, index=True)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUIDBinary, nullable=False, index=True)
    target_language: Mapped[str] = mapped_column(String(35), nullable=False, index=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(Timestamp, default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(Timestamp, nullable=True, index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
