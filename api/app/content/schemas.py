"""Esquemas de currículo e baralhos.

A frase avaliada vem sempre no idioma alvo; a glossa, no idioma da interface
(`locale`) com fallback técnico para pt-BR. Nenhum esquema expõe dados de outro
usuário.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

LessonStatus = Literal["locked", "available", "completed"]


class ItemOut(BaseModel):
    id: uuid.UUID
    kind: str
    front_text: str
    example: str | None
    gloss: str
    gloss_locale: str


class ExerciseOut(BaseModel):
    id: uuid.UUID
    type: str
    # Habilidade e material específico do player (áudio, tiles, pares etc.).
    skill: str | None = None
    # Item de vocabulário do exercício (quando houver). O front cruza com
    # `items` da lição para pegar a glosa no idioma da interface.
    item_id: uuid.UUID | None = None
    prompt: str
    answer: str
    options: list[str] | None = None
    payload: dict[str, Any] | None = None
    audio_text: str | None = None
    explanation: str | None = None
    source_ref: str | None = None
    order_index: int
    # Exercício de imagem: caminho exibido (endpoint de geração ou pacote
    # estático de reserva).
    image_url: str | None = None
    # `false` quando não há imagem possível — o exercício é omitido.
    image_available: bool = False


class LessonOut(BaseModel):
    id: uuid.UUID
    slug: str
    title: str
    order_index: int
    kind: str
    xp_reward: int
    status: LessonStatus
    exercise_count: int


class LessonDetailOut(LessonOut):
    # Idioma estudado da unidade: é o que a voz do player deve falar.
    target_language: str
    items: list[ItemOut]
    exercises: list[ExerciseOut]


class UnitOut(BaseModel):
    id: uuid.UUID
    target_language: str
    level: str
    slug: str
    title: str
    description: str | None
    order_index: int
    status: LessonStatus
    lessons: list[LessonOut]


class UnitDetailOut(UnitOut):
    items: list[ItemOut]


class CurriculumLanguagesOut(BaseModel):
    languages: list[str]


class CurriculumOut(BaseModel):
    target_language: str
    level: str | None
    locale: str
    units: list[UnitOut]


class DeckOut(BaseModel):
    id: uuid.UUID
    slug: str
    title: str
    description: str | None
    level: str
    item_count: int
    items: list[ItemOut] = Field(default_factory=list)


class DeckListOut(BaseModel):
    target_language: str
    decks: list[DeckOut]


class DeckReviewIn(BaseModel):
    """Resultado de uma carta: o aluno diz se acertou ou errou."""

    item_id: uuid.UUID
    correct: bool
    # Acertos seguidos nesta sessão (missão "acerte 10 cartas seguidas").
    streak: int = Field(default=0, ge=0)


class DeckReviewOut(BaseModel):
    ok: bool
    item_id: uuid.UUID
    xp_earned: int
    cards_today: int
    cards_streak_max: int
    daily_xp: int
    daily_goal: int
    streak: int
    due_date: date


class CompleteIn(BaseModel):
    score: int | None = Field(default=None, ge=0, le=100)


class CompleteOut(BaseModel):
    lesson_id: uuid.UUID
    status: Literal["completed", "already_completed"]
    xp_earned: int
    completed_at: datetime


class AttemptIn(BaseModel):
    """Tentativa do aluno em um exercício (alimenta o progresso por habilidade)."""

    answer: str | None = Field(default=None, max_length=1000)
    correct: bool | None = None
    score: int | None = Field(default=None, ge=0, le=100)
    duration_ms: int | None = Field(default=None, ge=0, le=3_600_000)
    # Habilidade exercitada; quando ausente, vale a do próprio exercício.
    skill: str | None = Field(default=None, max_length=16)


class AttemptOut(BaseModel):
    ok: bool
    attempt_id: uuid.UUID
    xp_earned: int
    missions_updated: int
    # A lição fecha quando o último exercício dela é tentado (as telas são
    # divididas por habilidade, então a conclusão não pode depender de uma
    # tela única).
    lesson_completed: bool = False
    lesson_xp: int = 0
    daily_xp: int = 0
    daily_goal: int = 0
    streak: int = 0


class SessionUnitOut(BaseModel):
    id: uuid.UUID
    title: str
    level: str
    number: int


class SessionOut(BaseModel):
    """Uma fila de exercícios de uma habilidade (tela /fala, /escuta…)."""

    lesson: LessonOut
    unit: SessionUnitOut
    target_language: str
    skill: str
    # Exercício atual (1-based) dentro dos exercícios daquela habilidade.
    position: int
    total: int
    # `True` quando não há mais exercícios novos: todas as lições liberadas
    # com essa habilidade já foram tentadas. A tela mostra a trilha concluída
    # em vez de repetir o último exercício.
    completed: bool = False
    items: list[ItemOut]
    exercises: list[ExerciseOut]
