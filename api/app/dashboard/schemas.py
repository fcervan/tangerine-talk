"""Esquemas do painel inicial (`GET /me/dashboard`).

Tudo o que a home mostra em uma única resposta: streak, XP do dia/semana,
trilha com progresso por exercício, missões, selos e liga. Nenhum campo é
calculado no cliente — o layout só formata.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from ..gamification.schemas import BadgeSlug, LeagueTier, MissionType


class WeekXpOut(BaseModel):
    day: date
    xp: int


class DashboardXpOut(BaseModel):
    today: int
    goal: int
    week_total: int
    week: list[WeekXpOut] = Field(default_factory=list)


class DashboardStreakOut(BaseModel):
    current: int
    longest: int


class DashboardUnitOut(BaseModel):
    id: uuid.UUID
    title: str
    level: str
    number: int


class DashboardSkillOut(BaseModel):
    """Progresso de uma habilidade dentro da lição (os chips da trilha)."""

    skill: str
    total: int
    done: int


class DashboardLessonOut(BaseModel):
    id: uuid.UUID
    title: str
    status: str
    exercise_total: int
    exercise_done: int
    # Maestria (0–3): o mapa da home mostra as estrelas conquistadas.
    stars: int = 0
    accuracy: int | None = None
    # Quantos exercícios de cada habilidade a lição tem e quantos já foram
    # tentados: deixa explícito que a lição mistura as quatro habilidades.
    skills: list[DashboardSkillOut] = []


class DashboardNextLessonOut(BaseModel):
    lesson_id: uuid.UUID | None = None
    skill: str | None = None


class DashboardMissionOut(BaseModel):
    id: uuid.UUID
    type: MissionType
    target: int
    progress: int
    completed: bool
    xp_reward: int


class DashboardBadgeOut(BaseModel):
    slug: BadgeSlug
    earned: bool
    earned_at: datetime | None = None


class DashboardLeagueEntryOut(BaseModel):
    user_id: str
    name: str
    xp: int
    rank: int
    me: bool


class DashboardLeagueOut(BaseModel):
    tier: LeagueTier
    rank: int | None
    season: int = 1
    season_week: int = 1
    promotion_slots: int
    entries: list[DashboardLeagueEntryOut] = Field(default_factory=list)


class DashboardOut(BaseModel):
    user_name: str
    ui_language: str
    target_language: str | None
    # Idiomas em estudo: o cabeçalho troca o ativo sem passar pelo onboarding.
    study_languages: list[str] = Field(default_factory=list)
    streak: DashboardStreakOut
    xp: DashboardXpOut
    unit: DashboardUnitOut | None = None
    lessons: list[DashboardLessonOut] = Field(default_factory=list)
    next_lesson: DashboardNextLessonOut
    missions: list[DashboardMissionOut] = Field(default_factory=list)
    badges: list[DashboardBadgeOut] = Field(default_factory=list)
    league: DashboardLeagueOut
