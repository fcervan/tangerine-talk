"""Esquemas HTTP da importação de currículo e dos programas gerados."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from ..i18n import validate_target_language
from .schemas import CurriculumOutline

Level = Literal["ZERO", "A1", "A2", "B1", "B2", "C1", "C2"]


class _CurriculumBase(BaseModel):
    target_language: str
    level: Level
    ui_language: str | None = None

    @field_validator("target_language")
    @classmethod
    def _check_target(cls, value: str) -> str:
        return validate_target_language(value)


class CurriculumTextIn(_CurriculumBase):
    text: str = Field(min_length=40, max_length=200_000)


class CurriculumUrlIn(_CurriculumBase):
    url: str = Field(min_length=8, max_length=2048)


class CurriculumOut(BaseModel):
    document_id: uuid.UUID
    source_type: Literal["file", "text", "url"]
    title: str | None
    filename: str | None
    source_url: str | None
    extracted_chars: int
    preview: str
    outline: CurriculumOutline
    outline_source: Literal["llm", "heuristic"]
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime


class CurriculumPatchIn(BaseModel):
    outline: CurriculumOutline | None = None


class CurriculumListItem(BaseModel):
    document_id: uuid.UUID
    source_type: str
    title: str | None
    filename: str | None
    extracted_chars: int
    created_at: datetime


class ProgramTotals(BaseModel):
    units: int
    lessons: int
    exercises: int


class ProgramJobOut(BaseModel):
    id: uuid.UUID
    status: str
    stage: str | None
    current_label: str | None
    done_lessons: int
    total_lessons: int
    done_exercises: int
    total_exercises: int
    attempts: int
    error: str | None
    # Provedor/modelo que responderam a última lição (None antes da primeira).
    last_provider: str | None = None
    last_model: str | None = None
    heartbeat_at: str | None
    started_at: str | None
    finished_at: str | None


class ProgramProvider(BaseModel):
    """Uma opção da cadeia de texto, na ordem em que será tentada."""

    provider: str
    model: str


class ProgramOut(BaseModel):
    id: uuid.UUID
    target_language: str
    level: str
    mode: str
    status: str
    is_active: bool
    curriculum_document_id: uuid.UUID | None
    totals: ProgramTotals
    generated: ProgramTotals
    percent: int
    error: str | None
    job: ProgramJobOut | None
    # Principal + fallbacks configurados para o papel `text`.
    provider_chain: list[ProgramProvider] = Field(default_factory=list)
    created_at: str
    finished_at: str | None
