"""Painel de conteúdo oficial, exclusivo do `owner`.

O conteúdo oficial vive no código (`app/content/seed.py`), então o painel não
edita lições à mão: ele mostra a cobertura por idioma e permite reaplicar o
seed (idempotente) depois de uma atualização do projeto.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.deps import CurrentUser, SessionDep
from ..content.seed import seed_content
from ..models import Exercise, Item, Lesson, Unit

router = APIRouter(prefix="/admin/content", tags=["admin"])


class LanguageContentOut(BaseModel):
    target_language: str
    units: int
    lessons: int
    items: int
    exercises: int


class ContentSummaryOut(BaseModel):
    languages: list[LanguageContentOut]


class SeedResultOut(BaseModel):
    counts: dict[str, int]


def _require_owner(role: str) -> None:
    if role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o owner pode gerenciar o conteúdo oficial.",
        )


async def _count_by_language(session: AsyncSession) -> list[LanguageContentOut]:
    unit_counts = dict(
        (
            await session.execute(
                select(Unit.target_language, func.count()).group_by(Unit.target_language)
            )
        ).all()
    )
    lesson_counts = dict(
        (
            await session.execute(
                select(Unit.target_language, func.count())
                .join(Lesson, Lesson.unit_id == Unit.id)
                .group_by(Unit.target_language)
            )
        ).all()
    )
    item_counts = dict(
        (
            await session.execute(
                select(Unit.target_language, func.count())
                .join(Lesson, Lesson.unit_id == Unit.id)
                .join(Item, Item.lesson_id == Lesson.id)
                .group_by(Unit.target_language)
            )
        ).all()
    )
    exercise_counts = dict(
        (
            await session.execute(
                select(Unit.target_language, func.count())
                .join(Lesson, Lesson.unit_id == Unit.id)
                .join(Exercise, Exercise.lesson_id == Lesson.id)
                .group_by(Unit.target_language)
            )
        ).all()
    )
    return [
        LanguageContentOut(
            target_language=language,
            units=int(count),
            lessons=int(lesson_counts.get(language, 0)),
            items=int(item_counts.get(language, 0)),
            exercises=int(exercise_counts.get(language, 0)),
        )
        for language, count in sorted(unit_counts.items())
    ]


@router.get("/summary", response_model=ContentSummaryOut)
async def content_summary(user: CurrentUser, session: SessionDep) -> ContentSummaryOut:
    _require_owner(user.role)
    return ContentSummaryOut(languages=await _count_by_language(session))


@router.post("/seed", response_model=SeedResultOut)
async def apply_seed(user: CurrentUser, session: SessionDep) -> SeedResultOut:
    """Reaplica o seed oficial (aditivo e idempotente) em todos os idiomas."""
    _require_owner(user.role)
    counts: dict[str, Any] = await seed_content(session)
    await session.commit()
    # Conta as entidades criadas; reaplicar sem mudanças devolve zeros.
    return SeedResultOut(counts={key: int(value) for key, value in counts.items()})
