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
    # Maestria: 0 (não concluída) a 3 estrelas; acerto em % pelo melhor
    # resultado de cada exercício. `None` antes da primeira tentativa.
    stars: int = 0
    accuracy: int | None = None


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


class DeckCardOut(BaseModel):
    id: uuid.UUID
    front_text: str
    back_text: str
    example: str | None = None


class DeckOut(BaseModel):
    id: uuid.UUID
    slug: str
    title: str
    description: str | None
    level: str
    item_count: int
    # Baralho oficial do currículo ou próprio do usuário.
    official: bool = True
    items: list[ItemOut] = Field(default_factory=list)
    cards: list[DeckCardOut] = Field(default_factory=list)


class DeckCreateIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=500)
    level: str = Field(default="A1", max_length=2)


class DeckUpdateIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=500)


class DeckCardIn(BaseModel):
    front_text: str = Field(min_length=1, max_length=200)
    back_text: str = Field(min_length=1, max_length=300)
    example: str | None = Field(default=None, max_length=300)


class DeckImportIn(BaseModel):
    """CSV ou JSON com as cartas, enviado como texto pelo front."""

    format: Literal["csv", "json"]
    content: str = Field(min_length=1, max_length=200_000)


class DeckImportOut(BaseModel):
    imported: int
    skipped: int
    deck: DeckOut


class DeckListOut(BaseModel):
    target_language: str
    decks: list[DeckOut]


class DeckReviewIn(BaseModel):
    """Resultado de uma carta: o aluno diz se acertou ou errou.

    Baralho oficial usa `item_id`; baralho próprio usa `card_id`.
    """

    item_id: uuid.UUID | None = None
    card_id: uuid.UUID | None = None
    correct: bool
    # Acertos seguidos nesta sessão (missão "acerte 10 cartas seguidas").
    streak: int = Field(default=0, ge=0)


class DeckReviewOut(BaseModel):
    ok: bool
    item_id: uuid.UUID | None = None
    card_id: uuid.UUID | None = None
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


class AttemptItemOut(BaseModel):
    """Ajuste apontado pela correção (usado na tela de escrita)."""

    wrong: str
    right: str
    why: str = ""


class AttemptIn(BaseModel):
    """Tentativa do aluno em um exercício (alimenta o progresso por habilidade)."""

    answer: str | None = Field(default=None, max_length=1000)
    # Compatibilidade com clientes antigos. O front atual manda só `answer`;
    # com `allow_client_grading=False` (padrão) este campo é ignorado.
    correct: bool | None = None
    score: int | None = Field(default=None, ge=0, le=100)
    duration_ms: int | None = Field(default=None, ge=0, le=3_600_000)
    # Habilidade exercitada; quando ausente, vale a do próprio exercício.
    skill: str | None = Field(default=None, max_length=16)


class ErrorNoteOut(BaseModel):
    """Um exercício errado no caderno, com o contexto da lição."""

    id: uuid.UUID
    exercise_id: uuid.UUID
    lesson_id: uuid.UUID
    lesson_title: str
    unit_title: str
    skill: str | None
    exercise_type: str
    prompt: str
    answer: str
    last_answer: str | None
    wrong_count: int
    resolved: bool
    updated_at: datetime


class ErrorListOut(BaseModel):
    notes: list[ErrorNoteOut]
    open_count: int


class SkillProgressOut(BaseModel):
    skill: str
    attempts: int
    correct: int
    accuracy: int
    avg_seconds: float


class ProgressOut(BaseModel):
    total_attempts: int
    accuracy: int
    total_seconds: int
    skills: list[SkillProgressOut]


class PlacementQuestionOut(BaseModel):
    """Pergunta do nivelamento: sem a resposta, só opções."""

    exercise_id: uuid.UUID
    level: str
    type: str
    prompt: str
    options: list[str]


class PlacementAnswerIn(BaseModel):
    exercise_id: uuid.UUID
    answer: str = Field(max_length=200)


class PlacementIn(BaseModel):
    answers: list[PlacementAnswerIn] = Field(min_length=1, max_length=40)


class PlacementOut(BaseModel):
    level: str
    applied: bool
    correct: int
    total: int
    by_level: dict[str, int]


class AttemptOut(BaseModel):
    ok: bool
    attempt_id: uuid.UUID
    # Veredito do servidor. O cliente não decide mais se acertou.
    correct: bool | None = None
    score: int | None = None
    expected: str = ""
    feedback: str = ""
    corrected_answer: str | None = None
    items: list[AttemptItemOut] = Field(default_factory=list)
    graded_by: str = "deterministic"
    cached: bool = False
    degraded: bool = False
    # Exercício já tentado antes (revisão): a tentativa conta para as
    # estrelas, mas não paga XP nem avança missão de novo.
    replay: bool = False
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


class ReviewLessonOut(BaseModel):
    """Lição concluída que pode ser revisada na tela da habilidade."""

    id: uuid.UUID
    title: str
    unit_title: str
    stars: int
    accuracy: int | None = None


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
    # A lição atual não tem exercício desta habilidade (não pulamos adiante).
    skill_missing: bool = False
    # Todos os exercícios desta habilidade na lição atual já foram tentados.
    skill_done: bool = False
    # Progresso da lição inteira (todas as habilidades), igual ao da trilha.
    lesson_done: int = 0
    lesson_total: int = 0
    # Revisão de uma lição já concluída (`?replay=<lesson_id>`): repete os
    # exercícios para melhorar as estrelas, sem XP nem missões duplicados.
    replay: bool = False
    # Posição da lição dentro da unidade, para a barra "lição 2 de 4".
    lesson_number: int = 0
    lesson_count: int = 0
    # Título da próxima unidade bloqueada (o que vem depois desta).
    next_unit_title: str | None = None
    # Lições concluídas desta habilidade, para revisar sem sair da tela.
    review_lessons: list[ReviewLessonOut] = Field(default_factory=list)
    items: list[ItemOut]
    exercises: list[ExerciseOut]
