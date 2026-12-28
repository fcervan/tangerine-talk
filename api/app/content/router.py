"""Rotas de trilha, lições e baralhos oficiais.

Progresso é sempre do usuário autenticado. Glossas seguem o idioma da interface
do usuário, com fallback por base BCP-47 e, por último, pt-BR — nunca inglês.
"""

from __future__ import annotations

import contextlib
import csv
import html
import io
import json
import re
import sqlite3
import unicodedata
import uuid
import zipfile
from collections import defaultdict
from typing import Annotated, Any, cast

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.deps import CurrentUser, SessionDep
from ..config import settings
from ..gamification import service as gamification_service
from ..gamification.schemas import MissionType
from ..grading import GradeResult, grade_exercise
from ..i18n import DEFAULT_LOCALE, base_language, normalize_locale
from ..media import cache as media_cache
from ..models import (
    Deck,
    DeckItem,
    Exercise,
    Item,
    ItemTranslation,
    Lesson,
    Unit,
    User,
    UserCardSRS,
    UserDeckCard,
    UserErrorNote,
    UserExerciseAttempt,
    UserLessonProgress,
)
from ..models.base import utcnow
from ..models.constants import EXERCISE_SKILLS, EXERCISE_TYPE_TO_SKILL, LEVELS
from ..providers.client import image_with_fallback, resolve_chain
from ..tutor.scoring import normalize as normalize_answer
from .mastery import Mastery, lesson_mastery
from .schemas import (
    AttemptIn,
    AttemptItemOut,
    AttemptOut,
    CompleteIn,
    CompleteOut,
    CurriculumLanguagesOut,
    CurriculumOut,
    DeckCardIn,
    DeckCardOut,
    DeckCreateIn,
    DeckImportIn,
    DeckImportOut,
    DeckListOut,
    DeckOut,
    DeckReviewIn,
    DeckReviewOut,
    DeckUpdateIn,
    ErrorListOut,
    ErrorNoteOut,
    ExerciseOut,
    ItemOut,
    LessonDetailOut,
    LessonOut,
    LessonStatus,
    PlacementIn,
    PlacementOut,
    PlacementQuestionOut,
    ProgressOut,
    ReviewLessonOut,
    SessionOut,
    SessionUnitOut,
    SkillProgressOut,
    UnitDetailOut,
    UnitOut,
)

router = APIRouter(tags=["content"])

# XP por exercício acertado: o aluno ganha progresso mesmo antes de
# concluir a lição. O valor fica no serviço de gamificação para a home e o
# player usarem o mesmo número.
XP_PER_CORRECT_EXERCISE = gamification_service.XP_PER_EXERCISE

# Habilidade do exercício → missão diária que ela alimenta.
_SKILL_MISSIONS: dict[str, MissionType] = {
    "speaking": MissionType.PRACTICE_SPEAKING,
    "listening": MissionType.PRACTICE_LISTENING,
    "writing": MissionType.PRACTICE_WRITING,
}


def _skill_mission(skill: str | None) -> MissionType | None:
    """Missão da habilidade (ou `None` quando a habilidade não tem missão)."""
    if not skill:
        return None
    return _SKILL_MISSIONS.get(skill)


def _locale(user: User) -> str:
    try:
        return normalize_locale(user.ui_language)
    except ValueError:
        return DEFAULT_LOCALE


def _study_languages(user: User) -> list[str]:
    """Idiomas que o usuário estuda; legado sem lista cai no idioma ativo."""

    codes: list[str] = []
    for raw in user.study_languages or []:
        try:
            code = normalize_locale(raw)
        except ValueError:
            continue
        if code not in codes:
            codes.append(code)
    if not codes and user.target_language:
        with contextlib.suppress(ValueError):
            codes.append(normalize_locale(user.target_language))
    return codes


def _target_language(user: User, provided: str | None) -> str:
    raw = (provided or user.target_language or "").strip()
    if not raw:
        raise HTTPException(
            status_code=400,
            detail="Defina o idioma estudado no onboarding ou informe ?target_language=.",
        )
    try:
        target = normalize_locale(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    studied = _study_languages(user)
    if studied and base_language(target) not in {
        base_language(code) for code in studied
    }:
        raise HTTPException(
            status_code=403,
            detail="Idioma não está na sua lista de estudos.",
        )
    return target


def _gloss(
    translations: dict[str, dict[str, str]],
    item_id: uuid.UUID,
    locale: str,
    default: str,
) -> tuple[str, str]:
    """Exata → mesma base → pt-BR → primeiro disponível → texto original."""
    row = translations.get(str(item_id), {})
    if locale in row:
        return row[locale], locale
    base = base_language(locale)
    for key, value in row.items():
        if base_language(key) == base:
            return value, key
    if DEFAULT_LOCALE in row:
        return row[DEFAULT_LOCALE], DEFAULT_LOCALE
    if row:
        key = sorted(row)[0]
        return row[key], key
    return default, "und"


async def _translations(
    session: AsyncSession, item_ids: list[uuid.UUID]
) -> dict[str, dict[str, str]]:
    if not item_ids:
        return {}
    rows = await session.scalars(
        select(ItemTranslation).where(ItemTranslation.item_id.in_(item_ids))
    )
    result: dict[str, dict[str, str]] = defaultdict(dict)
    for row in rows:
        result[str(row.item_id)][row.locale] = row.gloss
    return dict(result)


def _item_out(item: Item, translations: dict[str, dict[str, str]], locale: str) -> ItemOut:
    gloss, gloss_locale = _gloss(translations, item.id, locale, item.front_text)
    return ItemOut(
        id=item.id,
        kind=item.kind,
        front_text=item.front_text,
        example=item.example,
        gloss=gloss,
        gloss_locale=gloss_locale,
    )


def _exercise_out(
    exercise: Exercise,
    translations: dict[str, dict[str, str]],
    locale: str,
    image_available: bool = False,
) -> ExerciseOut:
    prompt, answer = exercise.prompt, exercise.answer
    if exercise.item_id is not None and exercise.type in {"flashcard", "translation"}:
        gloss, _ = _gloss(translations, exercise.item_id, locale, exercise.answer)
        if exercise.type == "flashcard":
            answer = gloss
        else:
            # A frase avaliada fica no idioma alvo; a instrução vai no idioma
            # da interface.
            prompt = gloss
    image_url: str | None = None
    if exercise.type == "image_naming":
        # A instrução do exercício de imagem é fixa na interface: a glossa
        # daria a resposta. A resposta avaliada é a palavra no idioma alvo.
        prompt = ""
        if image_available:
            # Rota de imagem: o arquivo é gerado sob demanda e fica em cache.
            image_url = f"/api/exercises/{exercise.id}/image"
        elif exercise.image_static:
            # Pacote estático de reserva (usuário sem provedor de imagem).
            image_url = f"/images/exercises/{exercise.image_static}"
    return ExerciseOut(
        id=exercise.id,
        type=exercise.type,
        skill=exercise.skill,
        item_id=exercise.item_id,
        prompt=prompt,
        answer=answer,
        options=exercise.options,
        payload=exercise.payload,
        audio_text=exercise.audio_text,
        explanation=exercise.explanation,
        source_ref=exercise.source_ref,
        order_index=exercise.order_index,
        image_url=image_url,
        image_available=image_url is not None,
    )


async def _published_units(session: AsyncSession, target: str, user_id: uuid.UUID) -> list[Unit]:
    """Conteúdo oficial + unidades geradas pelo próprio usuário.

    Programas de outros membros nunca entram: o filtro por dono é a fronteira
    de isolamento da trilha.
    """

    async def rows(language: str) -> list[Unit]:
        return list(
            await session.scalars(
                select(Unit)
                .where(
                    Unit.target_language == language,
                    Unit.is_published.is_(True),
                    or_(Unit.owner_user_id.is_(None), Unit.owner_user_id == user_id),
                )
                .order_by(Unit.order_index)
            )
        )

    units = await rows(target)
    if units:
        return units
    # O seed oficial nasce no código-base (`es`, `it`), enquanto o onboarding
    # guarda o locale completo (`es-ES`, `it-IT`). Sem esse fallback a trilha
    # oficial apareceria vazia para quem escolheu o idioma com região.
    base = base_language(target)
    return await rows(base) if base != target else units


async def _completed_ids(
    session: AsyncSession, user_id: uuid.UUID, lesson_ids: list[uuid.UUID]
) -> set[uuid.UUID]:
    if not lesson_ids:
        return set()
    rows = await session.scalars(
        select(UserLessonProgress.lesson_id).where(
            UserLessonProgress.user_id == user_id,
            UserLessonProgress.lesson_id.in_(lesson_ids),
        )
    )
    return set(rows)


def _unit_statuses(
    units: list[Unit],
    lessons_by_unit: dict[uuid.UUID, list[Lesson]],
    completed: set[uuid.UUID],
) -> dict[uuid.UUID, LessonStatus]:
    """Pré-requisito fecha o nó até que todas as lições anteriores terminem."""
    done_units: set[uuid.UUID] = set()
    result: dict[uuid.UUID, LessonStatus] = {}
    for unit in units:
        lesson_ids = [lesson.id for lesson in lessons_by_unit.get(unit.id, [])]
        finished = bool(lesson_ids) and all(lesson_id in completed for lesson_id in lesson_ids)
        prerequisite_ok = unit.prerequisite_id is None or unit.prerequisite_id in done_units
        if finished:
            result[unit.id] = "completed"
            done_units.add(unit.id)
        elif prerequisite_ok:
            result[unit.id] = "available"
        else:
            result[unit.id] = "locked"
    return result


def _current_lesson(
    units: list[Unit],
    lessons_by_unit: dict[uuid.UUID, list[Lesson]],
    statuses: dict[uuid.UUID, LessonStatus],
    completed: set[uuid.UUID],
    counts: dict[uuid.UUID, int],
) -> tuple[Lesson | None, Unit | None]:
    """Primeira lição não concluída de uma unidade aberta.

    A home e as telas de prática usam a mesma função: assim o menu nunca
    aponta para uma lição diferente da que a trilha mostra.
    """
    for unit in units:
        if statuses.get(unit.id) == "locked":
            continue
        for lesson in lessons_by_unit.get(unit.id, []):
            if lesson.id in completed:
                continue
            if counts.get(lesson.id, 0) == 0:
                continue
            return lesson, unit
    return None, None


def _dedupe_exercises(rows: list[Exercise], attempted: set[uuid.UUID]) -> list[Exercise]:
    """Um exercício por (habilidade, resposta), preferindo o ainda não tentado.

    O seed e os programas gerados repetem o mesmo item em vários exercícios da
    mesma habilidade. A fila mostra o primeiro (ou o pendente, se o anterior já
    foi tentado), sem esconder o item das outras habilidades.
    """
    kept: dict[tuple[str | None, str], Exercise] = {}
    result: list[Exercise] = []
    for exercise in rows:
        key = (
            exercise.skill or EXERCISE_TYPE_TO_SKILL.get(exercise.type),
            normalize_answer(exercise.answer or ""),
        )
        prior = kept.get(key)
        if prior is None:
            kept[key] = exercise
            result.append(exercise)
        elif prior.id in attempted and exercise.id not in attempted:
            result[result.index(prior)] = exercise
            kept[key] = exercise
    return result


def _lesson_out(
    lesson: Lesson,
    unit_status: LessonStatus,
    completed: set[uuid.UUID],
    count: int,
    mastery: Mastery | None = None,
) -> LessonOut:
    lesson_status: LessonStatus = (
        "completed"
        if lesson.id in completed
        else ("locked" if unit_status == "locked" else "available")
    )
    return LessonOut(
        id=lesson.id,
        slug=lesson.slug,
        title=lesson.title,
        order_index=lesson.order_index,
        kind=lesson.kind,
        xp_reward=lesson.xp_reward,
        status=lesson_status,
        exercise_count=count,
        stars=mastery.stars if mastery else 0,
        accuracy=mastery.accuracy if mastery else None,
    )


async def _exercise_counts(
    session: AsyncSession, lesson_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    if not lesson_ids:
        return {}
    rows = await session.execute(
        select(Exercise.lesson_id, func.count())
        .where(Exercise.lesson_id.in_(lesson_ids))
        .group_by(Exercise.lesson_id)
    )
    return {lesson_id: int(count) for lesson_id, count in rows.all()}


@router.get("/curriculum/languages", response_model=CurriculumLanguagesOut)
async def curriculum_languages(user: CurrentUser, session: SessionDep) -> CurriculumLanguagesOut:
    """Idiomas da trilha: os estudados pelo usuário que têm conteúdo publicado."""
    rows = list(
        await session.scalars(
            select(Unit.target_language)
            .where(
                Unit.is_published.is_(True),
                or_(Unit.owner_user_id.is_(None), Unit.owner_user_id == user.id),
            )
            .distinct()
            .order_by(Unit.target_language)
        )
    )
    studied = _study_languages(user)
    if not studied:
        return CurriculumLanguagesOut(languages=rows)
    published_bases = {base_language(language) for language in rows}
    # Devolve o código do usuário (`es-ES`) mesmo quando o seed usa a base (`es`).
    languages = [
        code for code in studied if base_language(code) in published_bases
    ]
    return CurriculumLanguagesOut(languages=languages)


@router.get("/curriculum", response_model=CurriculumOut)
async def curriculum(
    user: CurrentUser,
    session: SessionDep,
    target_language: Annotated[str | None, Query()] = None,
) -> CurriculumOut:
    target = _target_language(user, target_language)
    units = await _published_units(session, target, user.id)
    unit_ids = [unit.id for unit in units]
    lessons = (
        list(
            await session.scalars(
                select(Lesson)
                .where(Lesson.unit_id.in_(unit_ids), Lesson.is_published.is_(True))
                .order_by(Lesson.order_index)
            )
        )
        if unit_ids
        else []
    )
    lessons_by_unit: dict[uuid.UUID, list[Lesson]] = defaultdict(list)
    for lesson in lessons:
        lessons_by_unit[lesson.unit_id].append(lesson)
    completed = await _completed_ids(session, user.id, [lesson.id for lesson in lessons])
    counts = await _exercise_counts(session, [lesson.id for lesson in lessons])
    statuses = _unit_statuses(units, lessons_by_unit, completed)
    mastery = await lesson_mastery(session, user.id, lessons, completed, counts)

    return CurriculumOut(
        target_language=target,
        level=user.settings.get("level") if isinstance(user.settings, dict) else None,
        locale=_locale(user),
        units=[
            UnitOut(
                id=unit.id,
                target_language=unit.target_language,
                level=unit.level,
                slug=unit.slug,
                title=unit.title,
                description=unit.description,
                order_index=unit.order_index,
                status=statuses[unit.id],
                lessons=[
                    _lesson_out(
                        lesson,
                        statuses[unit.id],
                        completed,
                        counts.get(lesson.id, 0),
                        mastery.get(lesson.id),
                    )
                    for lesson in lessons_by_unit.get(unit.id, [])
                ],
            )
            for unit in units
        ],
    )


async def _load_lesson(
    session: AsyncSession, lesson_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[Lesson, Unit, LessonStatus]:
    lesson = await session.scalar(
        select(Lesson).where(Lesson.id == lesson_id, Lesson.is_published.is_(True))
    )
    if lesson is None:
        raise HTTPException(status_code=404, detail="Lição não encontrada.")
    unit = await session.get(Unit, lesson.unit_id)
    if (
        unit is None
        or not unit.is_published
        or (unit.owner_user_id is not None and unit.owner_user_id != user_id)
    ):
        raise HTTPException(status_code=404, detail="Unidade não encontrada.")

    units = await _published_units(session, unit.target_language, user_id)
    unit_ids = [row.id for row in units]
    all_lessons = (
        list(
            await session.scalars(
                select(Lesson).where(Lesson.unit_id.in_(unit_ids), Lesson.is_published.is_(True))
            )
        )
        if unit_ids
        else []
    )
    by_unit: dict[uuid.UUID, list[Lesson]] = defaultdict(list)
    for row in all_lessons:
        by_unit[row.unit_id].append(row)
    statuses = _unit_statuses(
        units, by_unit, await _completed_ids(session, user_id, [row.id for row in all_lessons])
    )
    return lesson, unit, statuses[unit.id]


@router.get("/curriculum/units/{unit_id}", response_model=UnitDetailOut)
async def unit_detail(unit_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> UnitDetailOut:
    unit = await session.scalar(
        select(Unit).where(
            Unit.id == unit_id,
            Unit.is_published.is_(True),
            or_(Unit.owner_user_id.is_(None), Unit.owner_user_id == user.id),
        )
    )
    if unit is None:
        raise HTTPException(status_code=404, detail="Unidade não encontrada.")

    lessons = list(
        await session.scalars(
            select(Lesson)
            .where(Lesson.unit_id == unit.id, Lesson.is_published.is_(True))
            .order_by(Lesson.order_index)
        )
    )
    all_units = await _published_units(session, unit.target_language, user.id)
    all_ids = [row.id for row in all_units]
    all_lessons = (
        list(
            await session.scalars(
                select(Lesson).where(Lesson.unit_id.in_(all_ids), Lesson.is_published.is_(True))
            )
        )
        if all_ids
        else []
    )
    by_unit: dict[uuid.UUID, list[Lesson]] = defaultdict(list)
    for row in all_lessons:
        by_unit[row.unit_id].append(row)
    completed = await _completed_ids(session, user.id, [row.id for row in all_lessons])
    statuses = _unit_statuses(all_units, by_unit, completed)
    counts = await _exercise_counts(session, [row.id for row in lessons])

    lesson_ids = [lesson.id for lesson in lessons]
    items = (
        list(
            await session.scalars(
                select(Item).where(Item.lesson_id.in_(lesson_ids)).order_by(Item.order_index)
            )
        )
        if lesson_ids
        else []
    )
    locale = _locale(user)
    translations = await _translations(session, [item.id for item in items])
    return UnitDetailOut(
        id=unit.id,
        target_language=unit.target_language,
        level=unit.level,
        slug=unit.slug,
        title=unit.title,
        description=unit.description,
        order_index=unit.order_index,
        status=statuses[unit.id],
        lessons=[
            _lesson_out(lesson, statuses[unit.id], completed, counts.get(lesson.id, 0))
            for lesson in lessons
        ],
        items=[_item_out(item, translations, locale) for item in items],
    )


@router.get("/curriculum/lessons/{lesson_id}", response_model=LessonDetailOut)
async def lesson_detail(
    lesson_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> LessonDetailOut:
    lesson, unit, unit_status = await _load_lesson(session, lesson_id, user.id)
    if unit_status == "locked":
        raise HTTPException(
            status_code=403, detail="Conclua a unidade anterior para abrir esta lição."
        )
    completed = await _completed_ids(session, user.id, [lesson.id])
    item_list = list(
        await session.scalars(
            select(Item).where(Item.lesson_id == lesson.id).order_by(Item.order_index)
        )
    )
    exercises = list(
        await session.scalars(
            select(Exercise).where(Exercise.lesson_id == lesson.id).order_by(Exercise.order_index)
        )
    )
    item_ids = [item.id for item in item_list] + [
        exercise.item_id for exercise in exercises if exercise.item_id is not None
    ]
    locale = _locale(user)
    translations = await _translations(session, item_ids)
    counts = await _exercise_counts(session, [lesson.id])
    # Imagens: só há exercício de imagem quando existe o pacote estático ou
    # uma rota de imagem configurada pelo usuário.
    has_image_route = bool(await resolve_chain(session, user.id, "image"))
    return LessonDetailOut(
        **_lesson_out(lesson, unit_status, completed, counts.get(lesson.id, 0)).model_dump(),
        target_language=unit.target_language,
        items=[_item_out(item, translations, locale) for item in item_list],
        exercises=[
            _exercise_out(row, translations, locale, image_available=has_image_route)
            for row in exercises
        ],
    )


@router.get("/exercises/{exercise_id}/image")
async def exercise_image(
    exercise_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> Response:
    """Imagem do exercício de imagem.

    Gera com a rota `image` do usuário e guarda em disco (o hash cobre
    prompt, tamanho e modelo). O prompt vem do conteúdo oficial — nenhum
    dado do usuário entra na imagem. Sem provedor de imagem, o front usa
    o pacote estático de reserva.
    """
    exercise = await session.get(Exercise, exercise_id)
    if exercise is None or exercise.type != "image_naming":
        raise HTTPException(status_code=404, detail="Exercício de imagem não encontrado.")
    if not exercise.image_prompt:
        raise HTTPException(status_code=404, detail="Exercício sem imagem.")
    lesson = await session.get(Lesson, exercise.lesson_id)
    if lesson is None or not lesson.is_published:
        raise HTTPException(status_code=404, detail="Exercício de imagem não encontrado.")

    chain = await resolve_chain(session, user.id, "image")
    if not chain:
        raise HTTPException(
            status_code=404,
            detail="Nenhum provedor de imagem configurado.",
        )

    target = chain[0]
    image_hash = media_cache.image_hash(exercise.image_prompt, settings.image_size, target.model)
    cached = media_cache.read(image_hash)
    if cached is not None:
        return Response(
            content=cached.path.read_bytes(),
            media_type=cached.content_type,
            headers={
                "Cache-Control": "public, max-age=86400",
                "ETag": f'"{image_hash}"',
                "X-Media-Hash": image_hash,
            },
        )

    result, _tried = await image_with_fallback(
        session, user.id, exercise.image_prompt, size=settings.image_size
    )
    if not result.ok or result.image_bytes is None:
        raise HTTPException(status_code=502, detail=result.message)
    stored = media_cache.write(image_hash, result.image_bytes, result.content_type or "image/png")
    media_cache.prune()
    return Response(
        content=stored.path.read_bytes(),
        media_type=stored.content_type,
        headers={
            "Cache-Control": "public, max-age=86400",
            "ETag": f'"{image_hash}"',
            "X-Media-Hash": image_hash,
        },
    )


@router.post("/curriculum/exercises/{exercise_id}/attempt", response_model=AttemptOut)
async def record_exercise_attempt(
    exercise_id: uuid.UUID,
    payload: AttemptIn,
    user: CurrentUser,
    session: SessionDep,
) -> AttemptOut:
    """Registra a tentativa do aluno em um exercício.

    É o que alimenta o progresso por habilidade: cada fala, escuta ou escrita
    confirmada vira uma linha em `user_exercise_attempts` e avança a missão
    diária da habilidade.
    """
    exercise = await session.get(Exercise, exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercício não encontrado.")
    lesson = await session.get(Lesson, exercise.lesson_id)
    if lesson is None:
        raise HTTPException(status_code=404, detail="Exercício não encontrado.")
    unit = await session.get(Unit, lesson.unit_id)
    # Isolamento: conteúdo de outro usuário não existe para quem não é o dono.
    if (
        unit is None
        or not unit.is_published
        or (unit.owner_user_id is not None and unit.owner_user_id != user.id)
    ):
        raise HTTPException(status_code=404, detail="Exercício não encontrado.")

    # A habilidade vem do exercício (gravada no seed ou pelo gerador). Se o
    # conteúdo antigo ainda não tem `skill`, o tipo decide.
    skill = payload.skill or exercise.skill or EXERCISE_TYPE_TO_SKILL.get(exercise.type)
    # Revisão: o exercício já foi tentado antes. A nova tentativa melhora a
    # maestria (melhor resultado por exercício), mas não paga XP nem missão
    # de novo — senão revisar viraria uma fonte infinita de XP.
    is_replay = (
        await session.scalar(
            select(UserExerciseAttempt.id).where(
                UserExerciseAttempt.user_id == user.id,
                UserExerciseAttempt.exercise_id == exercise.id,
            )
        )
    ) is not None
    # A nota é do servidor sempre que o aluno manda a resposta. `correct` só
    # vale para clientes legados que ainda não enviam `answer`.
    if payload.answer is not None:
        grade = await grade_exercise(session, user, exercise, lesson, unit, payload.answer)
    elif payload.correct is not None:
        grade = GradeResult(
            correct=bool(payload.correct),
            score=(
                payload.score
                if payload.score is not None
                else (100 if payload.correct else 0)
            ),
            expected=exercise.answer,
            graded_by="client_legacy",
        )
    else:
        grade = GradeResult(
            correct=False,
            score=0,
            expected=exercise.answer,
            graded_by="deterministic",
        )
    is_correct = grade.correct

    attempt = UserExerciseAttempt(
        user_id=user.id,
        lesson_id=lesson.id,
        exercise_id=exercise.id,
        skill=skill,
        is_correct=is_correct,
        score=grade.score,
        answer=payload.answer,
        duration_ms=payload.duration_ms,
        graded_by=grade.graded_by,
        feedback=grade.feedback or None,
        grader_provider=grade.provider,
        grader_model=grade.model,
    )
    session.add(attempt)

    # Caderno de erros: erro explícito abre (ou incrementa) a nota; acerto
    # depois marca como resolvida, sem apagar o histórico.
    note = await session.scalar(
        select(UserErrorNote).where(
            UserErrorNote.user_id == user.id,
            UserErrorNote.exercise_id == exercise.id,
        )
    )
    if is_correct is False:
        if note is None:
            session.add(
                UserErrorNote(
                    user_id=user.id,
                    exercise_id=exercise.id,
                    lesson_id=lesson.id,
                    skill=skill,
                    wrong_count=1,
                    last_answer=(payload.answer or "")[:1000] or None,
                )
            )
        else:
            note.wrong_count += 1
            note.last_answer = (payload.answer or "")[:1000] or note.last_answer
            note.resolved_at = None
    elif is_correct is True and note is not None and note.resolved_at is None:
        note.resolved_at = utcnow()

    xp_earned = 0
    if is_correct and not is_replay:
        xp_earned = XP_PER_CORRECT_EXERCISE
        gam = await gamification_service.get_or_create_gamification(session, user.id)
        await gamification_service.add_xp(session, gam, xp_earned)
        await gamification_service.add_league_xp(session, gam, xp_earned)

    # Contadores diários usados pelas missões da home.
    extra: dict[str, int] = {}
    if not is_replay and skill == "speaking" and (is_correct or grade.score >= 80):
        extra["speaking_ok"] = 1
    if not is_replay and skill == "writing" and payload.answer:
        extra["words"] = len(payload.answer.split())
    if extra:
        await gamification_service.bump_daily(session, user.id, **extra)

    missions_updated = 0
    mission_type = _skill_mission(skill)
    if mission_type is not None and not is_replay:
        # As missões do dia podem ainda não existir: garante antes de avançar.
        await gamification_service.generate_daily_missions(session, user.id)
        updated, _badges = await gamification_service.update_mission_progress(
            session, user.id, mission_type, 1
        )
        missions_updated = 1 if updated else 0

    if not is_replay:
        missions_updated += await gamification_service.sync_counter_missions(session, user.id)

    # Conclusão automática: todas as habilidades da lição foram tentadas.
    lesson_completed = False
    lesson_xp = 0
    exercise_ids = set(
        await session.scalars(select(Exercise.id).where(Exercise.lesson_id == lesson.id))
    )
    attempted_ids = set(
        await session.scalars(
            select(UserExerciseAttempt.exercise_id).where(
                UserExerciseAttempt.user_id == user.id,
                UserExerciseAttempt.lesson_id == lesson.id,
            )
        )
    )
    attempted_ids.add(exercise.id)
    if exercise_ids and exercise_ids <= attempted_ids:
        already = await session.scalar(
            select(UserLessonProgress).where(
                UserLessonProgress.user_id == user.id,
                UserLessonProgress.lesson_id == lesson.id,
            )
        )
        if already is None:
            session.add(
                UserLessonProgress(
                    user_id=user.id,
                    lesson_id=lesson.id,
                    completed_at=utcnow(),
                )
            )
            await gamification_service.record_lesson_completion(session, user.id, lesson.xp_reward)
            lesson_completed = True
            lesson_xp = lesson.xp_reward

    gam = await gamification_service.get_or_create_gamification(session, user.id)
    stat = await gamification_service.get_or_create_daily_stat(session, user.id)

    await session.commit()
    return AttemptOut(
        ok=True,
        attempt_id=attempt.id,
        correct=grade.correct,
        score=grade.score,
        expected=grade.expected,
        feedback=grade.feedback,
        corrected_answer=grade.corrected_answer,
        items=[
            AttemptItemOut(wrong=item.wrong, right=item.right, why=item.why)
            for item in grade.items
        ],
        graded_by=grade.graded_by,
        cached=grade.cached,
        degraded=grade.degraded,
        replay=is_replay,
        xp_earned=xp_earned,
        missions_updated=missions_updated,
        lesson_completed=lesson_completed,
        lesson_xp=lesson_xp,
        daily_xp=stat.xp,
        daily_goal=gam.daily_goal_xp,
        streak=gam.current_streak,
    )


@router.post("/curriculum/lessons/{lesson_id}/complete", response_model=CompleteOut)
async def complete_lesson(
    lesson_id: uuid.UUID,
    payload: CompleteIn,
    user: CurrentUser,
    session: SessionDep,
) -> CompleteOut:
    lesson, _unit, unit_status = await _load_lesson(session, lesson_id, user.id)
    if unit_status == "locked":
        raise HTTPException(
            status_code=403, detail="Conclua a unidade anterior para abrir esta lição."
        )
    existing = await session.scalar(
        select(UserLessonProgress).where(
            UserLessonProgress.user_id == user.id,
            UserLessonProgress.lesson_id == lesson.id,
        )
    )
    if existing is not None:
        return CompleteOut(
            lesson_id=lesson.id,
            status="already_completed",
            xp_earned=0,
            completed_at=existing.completed_at,
        )

    score = payload.score
    if score is None:
        # Sem nota do cliente: usa a média das tentativas registradas.
        attempts = list(
            await session.scalars(
                select(UserExerciseAttempt).where(
                    UserExerciseAttempt.user_id == user.id,
                    UserExerciseAttempt.lesson_id == lesson.id,
                )
            )
        )
        scores = [attempt.score for attempt in attempts if attempt.score is not None]
        if scores:
            score = int(round(sum(scores) / len(scores)))

    progress = UserLessonProgress(
        user_id=user.id, lesson_id=lesson.id, score=score, completed_at=utcnow()
    )
    session.add(progress)

    # Gamificação: XP, streak, selos (antes do commit para mesma transação)
    await gamification_service.record_lesson_completion(session, user.id, lesson.xp_reward)

    await session.commit()

    return CompleteOut(
        lesson_id=lesson.id,
        status="completed",
        xp_earned=lesson.xp_reward,
        completed_at=progress.completed_at,
    )


@router.get("/me/session", response_model=SessionOut)
async def skill_session(
    user: CurrentUser,
    session: SessionDep,
    skill: Annotated[str, Query()],
    replay: Annotated[uuid.UUID | None, Query()] = None,
) -> SessionOut:
    """Fila de exercícios de uma habilidade para as telas `/fala` etc.

    A lição continua sendo a unidade de progresso e a fila fica **na lição
    atual da trilha** (a mesma que a home mostra), sem pular adiante. Se a
    lição não tem exercício da habilidade, a resposta volta com
    `skill_missing`; se todos já foram tentados, com `skill_done`.

    `replay=<lesson_id>` devolve uma lição **já concluída** para revisão:
    todos os exercícios da habilidade voltam, do primeiro ao último, para
    melhorar as estrelas. O XP e as missões não são pagos de novo (ver
    `record_exercise_attempt`).
    """
    if skill not in EXERCISE_SKILLS:
        raise HTTPException(status_code=400, detail="Habilidade inválida.")

    target = _target_language(user, None)
    units = await _published_units(session, target, user.id)
    unit_ids = [unit.id for unit in units]
    lessons = (
        list(
            await session.scalars(
                select(Lesson)
                .where(Lesson.unit_id.in_(unit_ids), Lesson.is_published.is_(True))
                .order_by(Lesson.order_index)
            )
        )
        if unit_ids
        else []
    )
    lessons_by_unit: dict[uuid.UUID, list[Lesson]] = defaultdict(list)
    for lesson in lessons:
        lessons_by_unit[lesson.unit_id].append(lesson)
    ordered_lessons = [lesson for unit in units for lesson in lessons_by_unit.get(unit.id, [])]
    completed = await _completed_ids(session, user.id, [lesson.id for lesson in lessons])
    counts = await _exercise_counts(session, [lesson.id for lesson in lessons])
    statuses = _unit_statuses(units, lessons_by_unit, completed)
    mastery = await lesson_mastery(session, user.id, lessons, completed, counts)

    lesson_ids = [lesson.id for lesson in lessons]
    exercises = (
        list(
            await session.scalars(
                select(Exercise)
                .where(Exercise.lesson_id.in_(lesson_ids))
                .order_by(Exercise.order_index)
            )
        )
        if lesson_ids
        else []
    )
    exercises_by_lesson: dict[uuid.UUID, list[Exercise]] = defaultdict(list)
    for exercise in exercises:
        exercises_by_lesson[exercise.lesson_id].append(exercise)

    def effective_skill(exercise: Exercise) -> str | None:
        return exercise.skill or EXERCISE_TYPE_TO_SKILL.get(exercise.type)

    def matching(lesson: Lesson) -> list[Exercise]:
        return [
            exercise
            for exercise in exercises_by_lesson.get(lesson.id, [])
            if effective_skill(exercise) == skill
        ]

    attempted = set(
        await session.scalars(
            select(UserExerciseAttempt.exercise_id).where(
                UserExerciseAttempt.user_id == user.id,
                UserExerciseAttempt.lesson_id.in_(lesson_ids),
            )
        )
    )

    candidates = [lesson for lesson in ordered_lessons if statuses.get(lesson.unit_id) != "locked"]
    current, _current_unit = _current_lesson(units, lessons_by_unit, statuses, completed, counts)

    is_replay = False
    skill_missing = False
    skill_done = False
    trail_completed = False

    if replay is not None:
        # Revisão explícita: a lição precisa estar concluída, liberada e ter
        # exercício desta habilidade. Nada de revisar unidade trancada.
        chosen = next(
            (
                lesson
                for lesson in candidates
                if lesson.id == replay and lesson.id in completed and matching(lesson)
            ),
            None,
        )
        if chosen is None:
            raise HTTPException(
                status_code=404,
                detail="Esta lição não está disponível para revisão nesta habilidade.",
            )
        is_replay = True
        filtered = _dedupe_exercises(matching(chosen), attempted)
        position = 1
    elif current is not None:
        # A trilha manda: a fila é da lição atual, mesmo que outra lição mais
        # adiante já tenha exercício desta habilidade.
        chosen = current
        filtered = _dedupe_exercises(matching(chosen), attempted)
        if not filtered:
            skill_missing = True
            position = 0
        else:
            skill_done = all(exercise.id in attempted for exercise in filtered)
            position = next(
                (
                    index + 1
                    for index, exercise in enumerate(filtered)
                    if exercise.id not in attempted
                ),
                len(filtered),
            )
    else:
        # Sem lição pendente: a trilha acabou. Devolvemos a última lição só
        # como contexto para a tela de conclusão (nada é repetido nem recontado).
        trail_completed = True
        chosen = next((lesson for lesson in reversed(candidates) if matching(lesson)), None)
        if chosen is None:
            raise HTTPException(
                status_code=404,
                detail="Ainda não há exercícios desta habilidade para o seu idioma.",
            )
        filtered = _dedupe_exercises(matching(chosen), attempted)
        position = len(filtered)

    assert chosen is not None  # os ramos acima garantem ou dão 404

    item_list = list(
        await session.scalars(
            select(Item).where(Item.lesson_id == chosen.id).order_by(Item.order_index)
        )
    )
    item_ids = [item.id for item in item_list] + [
        exercise.item_id for exercise in filtered if exercise.item_id is not None
    ]
    locale = _locale(user)
    translations = await _translations(session, item_ids)
    has_image_route = bool(await resolve_chain(session, user.id, "image"))
    unit = next(unit for unit in units if unit.id == chosen.unit_id)
    unit_index = next(index for index, candidate in enumerate(units) if candidate.id == unit.id)
    unit_lessons = lessons_by_unit.get(unit.id, [])

    # O que vem depois: a próxima unidade ainda trancada (o cadeado do mapa).
    next_unit_title = next(
        (row.title for row in units[unit_index + 1 :] if statuses.get(row.id) == "locked"),
        None,
    )

    review_lessons = [
        ReviewLessonOut(
            id=lesson.id,
            title=lesson.title,
            unit_title=next(row.title for row in units if row.id == lesson.unit_id),
            stars=mastery[lesson.id].stars,
            accuracy=mastery[lesson.id].accuracy,
        )
        for lesson in candidates
        if lesson.id in completed and matching(lesson)
    ]

    return SessionOut(
        lesson=_lesson_out(
            chosen,
            statuses[chosen.unit_id],
            completed,
            counts.get(chosen.id, 0),
            mastery.get(chosen.id),
        ),
        unit=SessionUnitOut(
            id=unit.id,
            title=unit.title,
            level=unit.level,
            number=unit_index + 1,
        ),
        target_language=target,
        skill=skill,
        position=position,
        total=len(filtered),
        completed=trail_completed,
        replay=is_replay,
        skill_missing=skill_missing,
        skill_done=skill_done,
        lesson_done=sum(
            1
            for exercise in exercises_by_lesson.get(chosen.id, [])
            if exercise.id in attempted
        ),
        lesson_total=counts.get(chosen.id, 0),
        lesson_number=next(
            (index + 1 for index, row in enumerate(unit_lessons) if row.id == chosen.id), 1
        ),
        lesson_count=len(unit_lessons),
        next_unit_title=next_unit_title,
        review_lessons=review_lessons,
        items=[_item_out(item, translations, locale) for item in item_list],
        exercises=[
            _exercise_out(exercise, translations, locale, image_available=has_image_route)
            for exercise in filtered
        ],
    )


@router.post("/decks/{deck_id}/review", response_model=DeckReviewOut)
async def review_deck_card(
    deck_id: uuid.UUID,
    payload: DeckReviewIn,
    user: CurrentUser,
    session: SessionDep,
) -> DeckReviewOut:
    """Registra "Errei/Acertei" de uma carta e cria/atualiza o SRS.

    Baralho oficial revisa um `item_id` do currículo; baralho próprio revisa um
    `card_id` de `user_deck_cards`. Nos dois casos o SRS é do usuário: a
    primeira revisão cria o registro e as seguintes só reagendam.
    """
    deck = await session.get(Deck, deck_id)
    if deck is None or (not deck.is_official and deck.user_id != user.id):
        raise HTTPException(status_code=404, detail="Baralho não encontrado.")

    quality = 5 if payload.correct else 2
    if deck.is_official:
        if payload.item_id is None:
            raise HTTPException(status_code=422, detail="Informe o item da carta.")
        in_deck = await session.scalar(
            select(DeckItem.item_id).where(
                DeckItem.deck_id == deck.id, DeckItem.item_id == payload.item_id
            )
        )
        if in_deck is None:
            raise HTTPException(status_code=404, detail="Carta não encontrada.")
        due_date = (
            await gamification_service.update_srs(session, user.id, payload.item_id, quality)
        ).due_date
    else:
        if payload.card_id is None:
            raise HTTPException(status_code=422, detail="Informe a carta.")
        in_deck = await session.scalar(
            select(UserDeckCard.id).where(
                UserDeckCard.deck_id == deck.id, UserDeckCard.id == payload.card_id
            )
        )
        if in_deck is None:
            raise HTTPException(status_code=404, detail="Carta não encontrada.")
        due_date = (
            await gamification_service.update_card_srs(session, user.id, payload.card_id, quality)
        ).due_date

    xp, stat, _badges = await gamification_service.record_card_result(
        session,
        user.id,
        correct=payload.correct,
        streak=payload.streak,
    )
    gam = await gamification_service.get_or_create_gamification(session, user.id)
    await gamification_service.add_league_xp(session, gam, xp)
    await gamification_service.sync_counter_missions(session, user.id)
    await session.commit()
    return DeckReviewOut(
        ok=True,
        item_id=payload.item_id,
        card_id=payload.card_id,
        xp_earned=xp,
        cards_today=stat.cards_reviewed,
        cards_streak_max=stat.cards_streak_max,
        daily_xp=stat.xp,
        daily_goal=gam.daily_goal_xp,
        streak=gam.current_streak,
        due_date=due_date,
    )


@router.get("/decks", response_model=DeckListOut)
async def list_decks(
    user: CurrentUser,
    session: SessionDep,
    target_language: Annotated[str | None, Query()] = None,
) -> DeckListOut:
    """Baralhos oficiais do idioma + os baralhos próprios do usuário."""
    target = _target_language(user, target_language)
    base = base_language(target)

    official = list(
        await session.scalars(
            select(Deck)
            .where(Deck.target_language.in_([target, base]), Deck.is_official.is_(True))
            .order_by(Deck.title)
        )
    )
    own = list(
        await session.scalars(
            select(Deck)
            .where(
                Deck.user_id == user.id,
                Deck.is_official.is_(False),
                Deck.target_language.in_([target, base]),
            )
            .order_by(Deck.title)
        )
    )

    counts: dict[uuid.UUID, int] = defaultdict(int)
    official_ids = [deck.id for deck in official]
    if official_ids:
        rows = await session.execute(
            select(DeckItem.deck_id, func.count())
            .where(DeckItem.deck_id.in_(official_ids))
            .group_by(DeckItem.deck_id)
        )
        counts.update({deck_id: int(count) for deck_id, count in rows.all()})
    own_ids = [deck.id for deck in own]
    if own_ids:
        rows = await session.execute(
            select(UserDeckCard.deck_id, func.count())
            .where(UserDeckCard.deck_id.in_(own_ids))
            .group_by(UserDeckCard.deck_id)
        )
        counts.update({deck_id: int(count) for deck_id, count in rows.all()})

    return DeckListOut(
        target_language=base if official else target,
        decks=[
            DeckOut(
                id=deck.id,
                slug=deck.slug,
                title=deck.title,
                description=deck.description,
                level=deck.level,
                item_count=counts.get(deck.id, 0),
                official=deck.is_official,
            )
            for deck in [*official, *own]
        ],
    )


def _slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return slug[:60] or "baralho"


async def _owned_deck(session: AsyncSession, deck_id: uuid.UUID, user_id: uuid.UUID) -> Deck:
    """Baralho próprio do usuário; oficial ou de outro membro não é editável."""
    deck = await session.get(Deck, deck_id)
    if deck is None or deck.is_official or deck.user_id != user_id:
        raise HTTPException(status_code=404, detail="Baralho não encontrado.")
    return deck


async def _deck_out(
    session: AsyncSession, deck: Deck, user: User, *, with_content: bool = False
) -> DeckOut:
    if deck.is_official:
        rows = await session.execute(
            select(Item)
            .join(DeckItem, DeckItem.item_id == Item.id)
            .where(DeckItem.deck_id == deck.id)
            .order_by(Item.order_index, Item.front_text)
        )
        items = list(rows.scalars())
        locale = _locale(user)
        translations = await _translations(session, [item.id for item in items])
        return DeckOut(
            id=deck.id,
            slug=deck.slug,
            title=deck.title,
            description=deck.description,
            level=deck.level,
            item_count=len(items),
            official=True,
            items=(
                [_item_out(item, translations, locale) for item in items] if with_content else []
            ),
        )

    cards = list(
        await session.scalars(
            select(UserDeckCard)
            .where(UserDeckCard.deck_id == deck.id)
            .order_by(UserDeckCard.created_at)
        )
    )
    return DeckOut(
        id=deck.id,
        slug=deck.slug,
        title=deck.title,
        description=deck.description,
        level=deck.level,
        item_count=len(cards),
        official=False,
        cards=(
            [
                DeckCardOut(
                    id=card.id,
                    front_text=card.front_text,
                    back_text=card.back_text,
                    example=card.example,
                )
                for card in cards
            ]
            if with_content
            else []
        ),
    )


@router.post("/decks", response_model=DeckOut, status_code=201)
async def create_deck(payload: DeckCreateIn, user: CurrentUser, session: SessionDep) -> DeckOut:
    """Cria um baralho próprio do usuário no idioma estudado."""
    if payload.level not in LEVELS:
        raise HTTPException(status_code=422, detail="Nível inválido.")
    target = base_language(_target_language(user, None))
    base_slug = _slugify(payload.title)
    slug = base_slug
    suffix = 2
    while await session.scalar(select(Deck.id).where(Deck.user_id == user.id, Deck.slug == slug)):
        slug = f"{base_slug}-{suffix}"
        suffix += 1
        if suffix > 50:
            raise HTTPException(status_code=409, detail="Escolha outro título.")
    deck = Deck(
        target_language=target,
        level=payload.level,
        slug=slug,
        title=payload.title,
        description=payload.description,
        is_official=False,
        user_id=user.id,
    )
    session.add(deck)
    await session.commit()
    return await _deck_out(session, deck, user)


@router.patch("/decks/{deck_id}", response_model=DeckOut)
async def update_deck(
    deck_id: uuid.UUID, payload: DeckUpdateIn, user: CurrentUser, session: SessionDep
) -> DeckOut:
    deck = await _owned_deck(session, deck_id, user.id)
    if payload.title is not None:
        deck.title = payload.title
    if payload.description is not None:
        deck.description = payload.description
    await session.commit()
    return await _deck_out(session, deck, user)


@router.delete("/decks/{deck_id}", status_code=204)
async def delete_deck(deck_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Apaga o baralho próprio, as cartas e o SRS delas."""
    deck = await _owned_deck(session, deck_id, user.id)
    card_ids = select(UserDeckCard.id).where(UserDeckCard.deck_id == deck.id)
    await session.execute(delete(UserCardSRS).where(UserCardSRS.card_id.in_(card_ids)))
    await session.execute(delete(UserDeckCard).where(UserDeckCard.deck_id == deck.id))
    await session.delete(deck)
    await session.commit()
    return Response(status_code=204)


@router.get("/decks/{deck_id}", response_model=DeckOut)
async def deck_detail(deck_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> DeckOut:
    deck = await session.get(Deck, deck_id)
    if deck is None or (not deck.is_official and deck.user_id != user.id):
        raise HTTPException(status_code=404, detail="Baralho não encontrado.")
    return await _deck_out(session, deck, user, with_content=True)


async def _add_card(session: AsyncSession, deck: Deck, payload: DeckCardIn) -> UserDeckCard | None:
    """Cria a carta; `None` quando a frente já existe no baralho (idempotente)."""
    exists = await session.scalar(
        select(UserDeckCard.id).where(
            UserDeckCard.deck_id == deck.id,
            UserDeckCard.front_text == payload.front_text.strip(),
        )
    )
    if exists is not None:
        return None
    card = UserDeckCard(
        deck_id=deck.id,
        front_text=payload.front_text.strip(),
        back_text=payload.back_text.strip(),
        example=(payload.example or "").strip() or None,
    )
    session.add(card)
    return card


@router.post("/decks/{deck_id}/cards", response_model=DeckOut, status_code=201)
async def add_deck_card(
    deck_id: uuid.UUID, payload: DeckCardIn, user: CurrentUser, session: SessionDep
) -> DeckOut:
    deck = await _owned_deck(session, deck_id, user.id)
    card = await _add_card(session, deck, payload)
    if card is None:
        raise HTTPException(status_code=409, detail="Essa carta já está no baralho.")
    await session.commit()
    return await _deck_out(session, deck, user, with_content=True)


@router.delete("/decks/{deck_id}/cards/{card_id}", response_model=DeckOut)
async def delete_deck_card(
    deck_id: uuid.UUID, card_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> DeckOut:
    deck = await _owned_deck(session, deck_id, user.id)
    card = await session.scalar(
        select(UserDeckCard).where(UserDeckCard.id == card_id, UserDeckCard.deck_id == deck.id)
    )
    if card is None:
        raise HTTPException(status_code=404, detail="Carta não encontrada.")
    await session.delete(card)
    await session.commit()
    return await _deck_out(session, deck, user, with_content=True)


def _parse_import(format: str, content: str) -> list[DeckCardIn]:
    """Lê CSV (frente, verso[, exemplo]) ou JSON em lista de cartas."""
    cards: list[DeckCardIn] = []
    if format == "csv":
        reader = csv.reader(io.StringIO(content))
        for index, row in enumerate(reader):
            cells = [cell.strip() for cell in row]
            if not cells or not any(cells):
                continue
            head = cells[0].lower()
            if index == 0 and head in {"front", "frente", "front_text"}:
                continue
            if len(cells) < 2:
                raise HTTPException(
                    status_code=422,
                    detail=f"Linha {index + 1}: esperado frente e verso.",
                )
            cards.append(
                DeckCardIn(
                    front_text=cells[0],
                    back_text=cells[1],
                    example=cells[2] if len(cells) > 2 and cells[2] else None,
                )
            )
        return cards

    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail="JSON inválido.") from exc
    rows = data.get("cards", data) if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise HTTPException(status_code=422, detail="Envie uma lista de cartas.")
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise HTTPException(status_code=422, detail=f"Carta {index + 1} deve ser um objeto.")
        front = row.get("front_text") or row.get("front") or row.get("frente")
        back = row.get("back_text") or row.get("back") or row.get("verso")
        if not front or not back:
            raise HTTPException(
                status_code=422,
                detail=f"Carta {index + 1}: informe frente e verso.",
            )
        cards.append(
            DeckCardIn(
                front_text=str(front),
                back_text=str(back),
                example=row.get("example") or row.get("exemplo"),
            )
        )
    return cards


@router.post("/decks/{deck_id}/import", response_model=DeckImportOut)
async def import_deck_cards(
    deck_id: uuid.UUID, payload: DeckImportIn, user: CurrentUser, session: SessionDep
) -> DeckImportOut:
    """Importa CSV/JSON de cartas; frentes repetidas são ignoradas."""
    deck = await _owned_deck(session, deck_id, user.id)
    parsed = _parse_import(payload.format, payload.content)
    if len(parsed) > 500:
        raise HTTPException(status_code=422, detail="Máximo de 500 cartas por importação.")

    imported = 0
    skipped = 0
    for card in parsed:
        created = await _add_card(session, deck, card)
        if created is None:
            skipped += 1
        else:
            imported += 1
    await session.commit()
    return DeckImportOut(
        imported=imported,
        skipped=skipped,
        deck=await _deck_out(session, deck, user, with_content=True),
    )


_ANKI_FIELD_SEP = "\x1f"
_ANKI_MAX_BYTES = 20 * 1024 * 1024


def _anki_text(value: str) -> str:
    """Campo do Anki em texto simples: sem HTML, mídia ou espaços duplicados."""
    text = re.sub(r"<br\s*/?>", " ", value, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\[sound:[^\]]+\]|\[\[?type:[^\]]+\]\]?", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _anki_notes(blob: bytes) -> list[tuple[str, str]]:
    """Lê as notas (frente, verso) de um .apkg exportado pelo Anki."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=422, detail="Arquivo não é um .apkg válido.") from exc

    names = set(archive.namelist())
    # collection.anki2/anki21 são SQLite puro; anki21b é SQLite comprimido
    # com zstd (Anki novo), que não temos como descomprimir sem dependência.
    db_name = next(
        (name for name in ("collection.anki21", "collection.anki2") if name in names),
        None,
    )
    if db_name is None:
        if "collection.anki21b" in names:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Este .apkg usa a compressão nova do Anki. Exporte em "
                    "«Anki 2.1 legacy» ou use CSV/JSON."
                ),
            )
        raise HTTPException(status_code=422, detail="O .apkg não tem coleção.")

    connection = sqlite3.connect(":memory:")
    try:
        connection.deserialize(archive.read(db_name))
        rows = connection.execute("SELECT flds FROM notes").fetchall()
    except sqlite3.DatabaseError as exc:
        raise HTTPException(status_code=422, detail="Coleção do Anki inválida.") from exc
    finally:
        connection.close()

    notes: list[tuple[str, str]] = []
    for (fields,) in rows:
        parts = str(fields).split(_ANKI_FIELD_SEP)
        if len(parts) < 2:
            continue
        front, back = _anki_text(parts[0]), _anki_text(parts[1])
        if front and back:
            notes.append((front, back))
    return notes


@router.post("/decks/{deck_id}/import/anki", response_model=DeckImportOut)
async def import_anki_deck(
    deck_id: uuid.UUID,
    file: Annotated[UploadFile, File()],
    user: CurrentUser,
    session: SessionDep,
) -> DeckImportOut:
    """Importa um .apkg (Anki) para o baralho próprio.

    Lê a frente e o verso das notas; imagens e áudio não são trazidos (o
    baralho é de texto). Cartas com a mesma frente já existente são puladas.
    """
    deck = await _owned_deck(session, deck_id, user.id)
    blob = await file.read()
    if len(blob) > _ANKI_MAX_BYTES:
        raise HTTPException(status_code=413, detail="O .apkg passa de 20 MB.")
    notes = _anki_notes(blob)
    if not notes:
        raise HTTPException(status_code=422, detail="Nenhuma nota encontrada no .apkg.")

    imported = 0
    skipped = 0
    for front, back in notes:
        created = await _add_card(session, deck, DeckCardIn(front_text=front, back_text=back))
        if created is None:
            skipped += 1
        else:
            imported += 1
    await session.commit()
    return DeckImportOut(
        imported=imported,
        skipped=skipped,
        deck=await _deck_out(session, deck, user, with_content=True),
    )


@router.get("/decks/{deck_id}/due", response_model=list[DeckCardOut])
async def due_deck_cards(
    deck_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> list[DeckCardOut]:
    """Cartas próprias vencidas (ou nunca revisadas) para a sessão de revisão."""
    deck = await _owned_deck(session, deck_id, user.id)
    today = utcnow().date()
    cards = list(
        await session.scalars(
            select(UserDeckCard)
            .outerjoin(UserCardSRS, UserCardSRS.card_id == UserDeckCard.id)
            .where(
                UserDeckCard.deck_id == deck.id,
                (UserCardSRS.id.is_(None)) | (UserCardSRS.due_date <= today),
            )
            .order_by(UserDeckCard.created_at)
        )
    )
    return [
        DeckCardOut(
            id=card.id,
            front_text=card.front_text,
            back_text=card.back_text,
            example=card.example,
        )
        for card in cards
    ]


@router.get("/me/errors", response_model=ErrorListOut)
async def list_errors(
    user: CurrentUser,
    session: SessionDep,
    include_resolved: bool = False,
) -> ErrorListOut:
    """Caderno de erros: exercícios errados, com o contexto da lição."""
    query = (
        select(UserErrorNote, Exercise, Lesson, Unit)
        .join(Exercise, Exercise.id == UserErrorNote.exercise_id)
        .join(Lesson, Lesson.id == UserErrorNote.lesson_id)
        .join(Unit, Unit.id == Lesson.unit_id)
        .where(UserErrorNote.user_id == user.id)
        .order_by(UserErrorNote.resolved_at.is_(None).desc(), UserErrorNote.updated_at.desc())
    )
    if not include_resolved:
        query = query.where(UserErrorNote.resolved_at.is_(None))
    rows = (await session.execute(query)).all()
    open_count = int(
        await session.scalar(
            select(func.count())
            .select_from(UserErrorNote)
            .where(UserErrorNote.user_id == user.id, UserErrorNote.resolved_at.is_(None))
        )
        or 0
    )
    return ErrorListOut(
        open_count=open_count,
        notes=[
            ErrorNoteOut(
                id=note.id,
                exercise_id=exercise.id,
                lesson_id=lesson.id,
                lesson_title=lesson.title,
                unit_title=unit.title,
                skill=note.skill,
                exercise_type=exercise.type,
                prompt=exercise.prompt,
                answer=exercise.answer,
                last_answer=note.last_answer,
                wrong_count=note.wrong_count,
                resolved=note.resolved_at is not None,
                updated_at=note.updated_at,
            )
            for note, exercise, lesson, unit in rows
        ],
    )


@router.post("/me/errors/{note_id}/resolve", response_model=ErrorNoteOut)
async def resolve_error(note_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> ErrorNoteOut:
    """Marca a nota como resolvida sem depender de refazer o exercício."""
    note = await session.scalar(
        select(UserErrorNote).where(UserErrorNote.id == note_id, UserErrorNote.user_id == user.id)
    )
    if note is None:
        raise HTTPException(status_code=404, detail="Anotação não encontrada.")
    note.resolved_at = utcnow()
    exercise = await session.get(Exercise, note.exercise_id)
    lesson = await session.get(Lesson, note.lesson_id)
    unit = await session.get(Unit, lesson.unit_id) if lesson else None
    if exercise is None or lesson is None or unit is None:
        raise HTTPException(status_code=404, detail="Exercício não encontrado.")
    await session.commit()
    return ErrorNoteOut(
        id=note.id,
        exercise_id=exercise.id,
        lesson_id=lesson.id,
        lesson_title=lesson.title,
        unit_title=unit.title,
        skill=note.skill,
        exercise_type=exercise.type,
        prompt=exercise.prompt,
        answer=exercise.answer,
        last_answer=note.last_answer,
        wrong_count=note.wrong_count,
        resolved=True,
        updated_at=note.updated_at,
    )


@router.get("/me/progress", response_model=ProgressOut)
async def my_progress(user: CurrentUser, session: SessionDep) -> ProgressOut:
    """Acerto, tentativas e tempo médio por habilidade (todas as tentativas)."""
    rows = (
        await session.execute(
            select(
                UserExerciseAttempt.skill,
                func.count(),
                func.sum(func.coalesce(UserExerciseAttempt.is_correct, False)),
                func.avg(UserExerciseAttempt.duration_ms),
                func.sum(func.coalesce(UserExerciseAttempt.duration_ms, 0)),
            )
            .where(UserExerciseAttempt.user_id == user.id)
            .group_by(UserExerciseAttempt.skill)
        )
    ).all()

    skills: list[SkillProgressOut] = []
    total_attempts = 0
    total_correct = 0
    total_ms = 0
    for skill, attempts, correct, avg_ms, summed_ms in rows:
        attempt_count = int(cast(Any, attempts))
        correct_count = int(cast(Any, correct) or 0)
        average_ms = float(cast(Any, avg_ms) or 0)
        total_attempts += attempt_count
        total_correct += correct_count
        total_ms += int(cast(Any, summed_ms) or 0)
        skills.append(
            SkillProgressOut(
                skill=str(skill) if skill else "other",
                attempts=attempt_count,
                correct=correct_count,
                accuracy=(
                    round(100 * correct_count / attempt_count) if attempt_count else 0
                ),
                avg_seconds=round(average_ms / 1000, 1),
            )
        )
    skills.sort(key=lambda item: item.skill)
    return ProgressOut(
        total_attempts=total_attempts,
        accuracy=round(100 * total_correct / total_attempts) if total_attempts else 0,
        total_seconds=round(total_ms / 1000),
        skills=skills,
    )


@router.get("/placement", response_model=list[PlacementQuestionOut])
async def placement_questions(user: CurrentUser, session: SessionDep) -> list[PlacementQuestionOut]:
    """Nivelamento: até 2 exercícios de escolha por nível, do seed oficial."""
    target = _target_language(user, None)
    units = await _published_units(session, target, user.id)
    if not units:
        return []
    rows = (
        await session.execute(
            select(Exercise, Unit.level)
            .join(Lesson, Lesson.id == Exercise.lesson_id)
            .join(Unit, Unit.id == Lesson.unit_id)
            .where(
                Unit.id.in_([unit.id for unit in units]),
                Lesson.is_published.is_(True),
                Exercise.options.is_not(None),
            )
            .order_by(Unit.order_index, Lesson.order_index, Exercise.order_index)
        )
    ).all()
    by_level: dict[str, list[Exercise]] = defaultdict(list)
    for exercise, level in rows:
        # `options` pode existir vazio: só serve pergunta com alternativas.
        if exercise.options:
            by_level[level].append(exercise)
    questions: list[PlacementQuestionOut] = []
    for level in ("A1", "A2", "B1", "B2", "C1", "C2"):
        for exercise in by_level.get(level, [])[:2]:
            questions.append(
                PlacementQuestionOut(
                    exercise_id=exercise.id,
                    level=level,
                    type=exercise.type,
                    prompt=exercise.prompt,
                    options=list(exercise.options or []),
                )
            )
    return questions


@router.post("/placement", response_model=PlacementOut)
async def placement_result(
    payload: PlacementIn, user: CurrentUser, session: SessionDep
) -> PlacementOut:
    """Corrige o nivelamento e grava o nível estimado no perfil."""
    ids = [answer.exercise_id for answer in payload.answers]
    rows = (
        await session.execute(
            select(Exercise, Unit.level)
            .join(Lesson, Lesson.id == Exercise.lesson_id)
            .join(Unit, Unit.id == Lesson.unit_id)
            .where(Exercise.id.in_(ids))
        )
    ).all()
    by_id = {exercise.id: (exercise, level) for exercise, level in rows}

    hits: dict[str, list[bool]] = defaultdict(list)
    correct = 0
    for answer in payload.answers:
        found = by_id.get(answer.exercise_id)
        if found is None:
            continue
        exercise, level = found
        ok = normalize_answer(answer.answer) == normalize_answer(exercise.answer)
        hits[level].append(ok)
        correct += 1 if ok else 0

    by_level = {
        level: round(100 * sum(values) / len(values)) for level, values in hits.items() if values
    }
    order = ["A1", "A2", "B1", "B2", "C1", "C2"]
    level = "ZERO"
    for candidate in order:
        if by_level.get(candidate, 0) >= 50:
            level = candidate
        else:
            break

    user.level = level
    settings = dict(user.settings or {})
    settings["level"] = level
    user.settings = settings
    await session.commit()
    return PlacementOut(
        level=level,
        applied=True,
        correct=correct,
        total=sum(len(values) for values in hits.values()),
        by_level=by_level,
    )
