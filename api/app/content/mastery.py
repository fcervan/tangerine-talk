"""Maestria por lição: estrelas calculadas a partir das tentativas.

Não há coluna nova: `user_exercise_attempts` já guarda `is_correct` por
exercício. Vale o **melhor** resultado de cada exercício, então revisar uma
lição para melhorar a nota nunca derruba as estrelas conquistadas.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Lesson, UserExerciseAttempt

TWO_STARS = 60
THREE_STARS = 90


@dataclass(frozen=True)
class Mastery:
    stars: int
    accuracy: int | None


def stars_for(accuracy: int | None, completed: bool) -> int:
    """Concluir vale 1 estrela; desempenho vale as outras duas.

    A regra de desbloqueio não muda: ninguém fica preso por errar. As
    estrelas são o incentivo para revisar, não um portão.
    """
    if not completed:
        return 0
    if accuracy is None:
        return 1
    if accuracy >= THREE_STARS:
        return 3
    if accuracy >= TWO_STARS:
        return 2
    return 1


async def lesson_mastery(
    session: AsyncSession,
    user_id: uuid.UUID,
    lessons: list[Lesson],
    completed: set[uuid.UUID],
    counts: dict[uuid.UUID, int],
) -> dict[uuid.UUID, Mastery]:
    """Estrelas e acerto (0–100) de cada lição, por melhor exercício."""
    lesson_ids = [lesson.id for lesson in lessons]
    if not lesson_ids:
        return {}

    rows = await session.execute(
        select(
            UserExerciseAttempt.lesson_id,
            UserExerciseAttempt.exercise_id,
            UserExerciseAttempt.is_correct,
        ).where(
            UserExerciseAttempt.user_id == user_id,
            UserExerciseAttempt.lesson_id.in_(lesson_ids),
        )
    )
    best: dict[tuple[uuid.UUID, uuid.UUID], bool] = {}
    for lesson_id, exercise_id, is_correct in rows:
        key = (lesson_id, exercise_id)
        best[key] = best.get(key, False) or bool(is_correct)

    result: dict[uuid.UUID, Mastery] = {}
    for lesson_id in lesson_ids:
        total = counts.get(lesson_id, 0)
        attempted = [value for (lid, _), value in best.items() if lid == lesson_id]
        accuracy = (
            round(100 * sum(1 for value in attempted if value) / total)
            if total > 0 and attempted
            else None
        )
        result[lesson_id] = Mastery(
            stars=stars_for(accuracy, lesson_id in completed), accuracy=accuracy
        )
    return result
