"""Esquemas do que o modelo devolve: plano do programa e rascunho de lição.

O modelo nunca escreve direto no banco. Ele devolve JSON validado por estes
esquemas, passa pelo validador determinístico e só então é persistido.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from ..models.constants import EXERCISE_SKILLS, SKILL_EXERCISE_TYPES
from .blueprints import EXERCISES_PER_LESSON

Skill = Literal["speaking", "listening", "writing", "testing"]


class ItemDraft(BaseModel):
    """Vocabulário ou expressão que a lição apresenta."""

    # O reparo (`repair.py`) remove o que vier vazio; aqui aceitamos para o
    # erro mecânico não derrubar a lição inteira.
    front_text: str = Field(default="", max_length=255)
    gloss: str = Field(default="", max_length=255)
    example: str | None = Field(default=None, max_length=500)
    source_ref: str | None = Field(default=None, max_length=255)


class ExerciseDraft(BaseModel):
    skill: Skill
    type: str = Field(min_length=1, max_length=24)
    prompt: str = Field(default="", max_length=500)
    answer: str = Field(default="", max_length=500)
    options: list[str] | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    audio_text: str | None = Field(default=None, max_length=500)
    explanation: str | None = Field(default=None, max_length=500)
    source_ref: str | None = Field(default=None, max_length=255)
    image_prompt: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _check_skill_type(self) -> ExerciseDraft:
        allowed = SKILL_EXERCISE_TYPES[self.skill]
        if self.type not in allowed:
            raise ValueError(
                f"Tipo {self.type!r} não pertence à habilidade {self.skill!r}. "
                f"Use um de: {', '.join(allowed)}."
            )
        return self

    @field_validator("options")
    @classmethod
    def _clean_options(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned = [option.strip() for option in value if option and option.strip()]
        return cleaned or None


class UnitDraft(BaseModel):
    slug: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=160)
    goal: str = Field(min_length=1, max_length=500)
    source_ref: str | None = Field(default=None, max_length=255)


class LessonDraft(BaseModel):
    slug: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=160)
    objective: str = Field(min_length=1, max_length=500)
    unit_slug: str | None = Field(default=None, max_length=80)
    source_ref: str | None = Field(default=None, max_length=255)
    items: list[ItemDraft] = Field(default_factory=list)
    exercises: list[ExerciseDraft] = Field(default_factory=list)

    @property
    def skill_counts(self) -> dict[str, int]:
        counts = dict.fromkeys(EXERCISE_SKILLS, 0)
        for exercise in self.exercises:
            counts[exercise.skill] = counts.get(exercise.skill, 0) + 1
        return counts

    @model_validator(mode="after")
    def _not_empty(self) -> LessonDraft:
        if not self.exercises:
            raise ValueError("A lição precisa de pelo menos um exercício.")
        return self


class ProgramPlanUnit(BaseModel):
    slug: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=160)
    goal: str = Field(min_length=1, max_length=500)
    lessons: list[UnitDraft] = Field(default_factory=list)


class ProgramPlan(BaseModel):
    """Plano macro devolvido antes de gerar as lições.

    Em modo `standard`, as unidades vêm do blueprint. Em modo `curriculum`,
    vêm do outline extraído do material do usuário.
    """

    target_language: str = Field(min_length=2, max_length=35)
    level: str = Field(min_length=1, max_length=8)
    mode: Literal["standard", "curriculum"]
    summary: str = Field(default="", max_length=1000)
    units: list[UnitDraft] = Field(default_factory=list)

    @field_validator("level")
    @classmethod
    def _upper_level(cls, value: str) -> str:
        return value.strip().upper()

    @model_validator(mode="after")
    def _check_mode(self) -> ProgramPlan:
        if not self.units:
            raise ValueError("O plano precisa de pelo menos uma unidade.")
        return self


class CurriculumOutline(BaseModel):
    """Outline editável mostrado ao usuário depois da extração do currículo."""

    title: str = Field(min_length=1, max_length=255)
    language: str | None = Field(default=None, max_length=35)
    summary: str = Field(default="", max_length=2000)
    themes: list[str] = Field(default_factory=list)
    units: list[UnitDraft] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class LessonBatch(BaseModel):
    """Resposta esperada quando o modelo gera uma lição inteira."""

    lesson: LessonDraft

    @model_validator(mode="after")
    def _check_volume(self) -> LessonBatch:
        if len(self.lesson.exercises) > EXERCISES_PER_LESSON:
            raise ValueError(
                f"A lição tem {len(self.lesson.exercises)} exercícios; "
                f"o máximo é {EXERCISES_PER_LESSON}."
            )
        return self
