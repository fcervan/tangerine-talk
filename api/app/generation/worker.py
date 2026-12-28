"""Worker de geração: consome a fila e produz o programa do usuário.

O worker roda dentro da API como uma tarefa de background. Cada job é
retomável: as unidades e lições já gravadas são puladas, então reiniciar o
processo não perde trabalho nem duplica conteúdo.

Fluxo de um job:

1. `planning` — resolve o plano (blueprint do nível ou outline do currículo) e
   cria as unidades.
2. `generating` — gera uma lição por chamada, valida e grava; atualiza o
   heartbeat e as contagens a cada lição.
3. `ready` — programa completo; `partial`/`failed` quando alguma lição não
   passou na validação depois das tentativas.

Sem provedor de texto configurado o job falha com mensagem clara — a geração
nunca inventa conteúdo localmente.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import random
import re
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..config import settings
from ..db import get_session_factory
from ..i18n import base_language, normalize_locale
from ..models import (
    CurriculumDocument,
    Exercise,
    GenerationJob,
    Item,
    ItemTranslation,
    LearningProgram,
    Lesson,
    Unit,
    User,
)
from ..models.base import utcnow
from ..providers.client import ChatResult, chat_with_fallback
from .blueprints import (
    EXERCISES_PER_LESSON,
    LessonBlueprint,
    LevelBlueprint,
    get_blueprint,
    script_profile,
)
from .curriculum import program_totals
from .prompts import lesson_generation_prompt
from .repair import repair_lesson_draft
from .schemas import CurriculumOutline, ExerciseDraft, LessonBatch, LessonDraft
from .validator import normalize_text, validate_lesson_draft

logger = logging.getLogger(__name__)

ChatFn = Callable[..., Awaitable[tuple[ChatResult, list[str]]]]

# O worker tenta uma lição duas vezes por padrão (a segunda com os erros do
# validador no contexto). Configurável para testes.
LESSON_ATTEMPTS = 2

# Trechos do currículo enviados por lição: o material inteiro se for pequeno,
# ou uma janela ao redor da seção citada pelo outline.
CURRICULUM_WINDOW = 4_000

# Erros que valem uma nova tentativa: a rede falhou, a cota estourou ou o
# provedor caiu. Chave inválida e erro de requisição (400/404) não valem:
# só o usuário resolve.
_RETRYABLE_STATUSES = frozenset({"network", "quota"})


class GenerationError(Exception):
    """Falha definitiva de um job, com mensagem pronta para a UI.

    `kind` separa o que é problema do provedor (a chave, a cota, a rede — o
    job não adianta) do que é problema de conteúdo (a lição é refeita ou
    pulada, o resto do programa continua).
    """

    def __init__(self, message: str, *, kind: str = "content") -> None:
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class PlannedLesson:
    slug: str
    title: str
    objective: str
    unit_slug: str
    source_ref: str | None = None


@dataclass(frozen=True)
class PlannedUnit:
    slug: str
    title: str
    goal: str
    source_ref: str | None
    lessons: tuple[PlannedLesson, ...]


_STAGE_TITLES: dict[str, tuple[str, str, str, str]] = {
    "pt": ("Introdução", "Prática guiada", "Uso real", "Revisão"),
    "en": ("Introduction", "Guided practice", "Real use", "Review"),
}

_LABELS: dict[str, dict[str, str]] = {
    "pt": {
        "planning": "Montando o plano do programa",
        "lesson": "Gerando a lição {done} de {total}: {title}",
        "done": "Programa pronto",
        "partial": "Programa pronto parcialmente",
        "failed": "A geração falhou",
        "cancelled": "Geração cancelada",
        "no_provider": (
            "Nenhum provedor de texto configurado. Cadastre uma chave em "
            "Provedores de IA e tente de novo."
        ),
    },
    "en": {
        "planning": "Building the program plan",
        "lesson": "Generating lesson {done} of {total}: {title}",
        "done": "Program ready",
        "partial": "Program partially ready",
        "failed": "Generation failed",
        "cancelled": "Generation cancelled",
        "no_provider": (
            "No text provider configured. Add a key in AI providers and try again."
        ),
    },
}


def _ui_base(ui_language: str | None) -> str:
    try:
        locale = normalize_locale(ui_language or "pt-BR")
    except ValueError:
        locale = "pt-BR"
    base = base_language(locale).lower()
    return base if base in _LABELS else "pt"


def _label(ui_language: str | None, key: str, **values: Any) -> str:
    template = _LABELS[_ui_base(ui_language)][key]
    return template.format(**values)


def _stages(ui_language: str) -> tuple[str, str, str, str]:
    try:
        base = base_language(normalize_locale(ui_language)).lower()
    except ValueError:
        base = "pt"
    return _STAGE_TITLES.get(base, _STAGE_TITLES["pt"])


def _curriculum_outline(document: CurriculumDocument | None) -> CurriculumOutline | None:
    if document is None or not document.outline:
        return None
    try:
        return CurriculumOutline.model_validate(document.outline)
    except ValueError:
        return None


def plan_units(
    program: LearningProgram,
    blueprint: LevelBlueprint,
    document: CurriculumDocument | None,
    *,
    ui_language: str = "pt-BR",
) -> list[PlannedUnit]:
    """Resolve o plano do programa sem chamar o modelo.

    `standard` usa o blueprint; `curriculum` usa as unidades aprovadas no
    outline e deriva quatro lições por unidade. O plano é determinístico para
    que o job possa ser retomado sem perder a correspondência de slugs.
    """

    if program.mode == "standard":
        return [
            PlannedUnit(
                slug=unit.slug,
                title=unit.title,
                goal=unit.goal,
                source_ref=None,
                lessons=tuple(
                    PlannedLesson(
                        slug=lesson.slug,
                        title=lesson.title,
                        objective=lesson.objective,
                        unit_slug=unit.slug,
                    )
                    for lesson in unit.lessons
                ),
            )
            for unit in blueprint.units
        ]

    outline = _curriculum_outline(document)
    if outline is None or not outline.units:
        raise GenerationError(
            "O currículo não tem outline aprovado. Importe o material de novo."
        )

    stages = _stages(ui_language)
    units: list[PlannedUnit] = []
    selected = outline.units[: len(blueprint.units)]
    for unit in selected:
        source_ref = unit.source_ref or outline.title
        lessons = tuple(
            PlannedLesson(
                slug=f"{unit.slug}-{lesson_index}",
                title=f"{unit.title} · {stage}",
                objective=unit.goal,
                unit_slug=unit.slug,
                source_ref=source_ref,
            )
            for lesson_index, stage in enumerate(stages, start=1)
        )
        units.append(
            PlannedUnit(
                slug=unit.slug,
                title=unit.title,
                goal=unit.goal,
                source_ref=source_ref,
                lessons=lessons,
            )
        )

    # O volume do programa é fixo (5 unidades × 4 lições). Se o material rendeu
    # menos unidades, completa com prática e revisão do próprio material.
    while len(units) < len(blueprint.units):
        number = len(units) + 1
        title = f"Prática e revisão {number}"
        source_ref = outline.summary or outline.title
        units.append(
            PlannedUnit(
                slug=f"curriculum-review-{number}",
                title=title,
                goal="Consolidar o conteúdo do material com prática e revisão.",
                source_ref=source_ref,
                lessons=tuple(
                    PlannedLesson(
                        slug=f"curriculum-review-{number}-{lesson_index}",
                        title=f"{title} · {stage}",
                        objective="Consolidar o conteúdo do material.",
                        unit_slug=f"curriculum-review-{number}",
                        source_ref=source_ref,
                    )
                    for lesson_index, stage in enumerate(stages, start=1)
                ),
            )
        )
    return units


def curriculum_excerpt(
    document: CurriculumDocument | None, source_ref: str | None
) -> str | None:
    """Trecho do material relevante para a lição, ou o texto inteiro."""

    if document is None or not document.extracted_text:
        return None
    text = document.extracted_text
    if len(text) <= CURRICULUM_WINDOW or not source_ref:
        return text
    needle = source_ref.strip()
    if not needle:
        return text
    position = text.lower().find(needle.lower())
    if position < 0:
        # Tenta a primeira linha do trecho (títulos costumam vir completos).
        first_line = needle.splitlines()[0][:80]
        position = text.lower().find(first_line.lower())
    if position < 0:
        return text
    start = max(0, position - CURRICULUM_WINDOW // 2)
    return text[start : start + CURRICULUM_WINDOW]


def _loads_json(raw: str) -> Any:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end <= start:
            raise
        return json.loads(cleaned[start : end + 1])


def parse_lesson(raw: str) -> LessonDraft:
    data = _loads_json(raw)
    if isinstance(data, dict) and "lesson" in data:
        return LessonBatch.model_validate(data).lesson
    return LessonDraft.model_validate(data)


def _fill_curriculum_refs(draft: LessonDraft, fallback: str | None) -> None:
    """Garante a citação de origem; o outline já aponta a seção do material."""

    if not fallback:
        return
    draft.source_ref = draft.source_ref or fallback
    for item in draft.items:
        item.source_ref = item.source_ref or fallback
    for exercise in draft.exercises:
        exercise.source_ref = exercise.source_ref or fallback


def _is_retryable(result: ChatResult) -> bool:
    """O erro vale uma nova tentativa?"""
    if result.ok:
        return False
    if result.status in _RETRYABLE_STATUSES:
        return True
    return result.status == "provider_error" and (result.status_code or 0) >= 500


def _retry_delay(attempt: int, retry_after: float | None) -> float:
    """Espera antes de repetir: usa a sugestão do provedor ou backoff."""
    limit = float(settings.generation_retry_max_seconds)
    if retry_after is not None:
        return min(max(retry_after, 0.25), limit)
    base = max(0.1, float(settings.generation_retry_base_seconds)) * (2**attempt)
    jittered: float = base * random.uniform(0.8, 1.2)
    return min(jittered, limit)


async def _chat_with_retries(
    session: AsyncSession,
    job: GenerationJob,
    messages: list[dict[str, str]],
    chat: ChatFn,
    *,
    max_tokens: int,
) -> ChatResult:
    """Chama o provedor repetindo erro transitório (429, timeout, 5xx).

    O free tier do Groq estourou a cota de tokens por minuto com frequência;
    sem esta espera o programa inteiro morria na terceira lição.
    """
    attempts = max(1, settings.generation_request_retries)
    result: ChatResult | None = None
    for attempt in range(attempts):
        result, _tried = await chat(
            session,
            job.user_id,
            "text",
            messages,
            temperature=0.5,
            max_tokens=max_tokens,
            timeout=settings.generation_timeout_seconds,
        )
        if result.ok or not _is_retryable(result) or attempt + 1 >= attempts:
            return result
        delay = _retry_delay(attempt, result.retry_after)
        logger.warning(
            "Provedor %s respondeu %s (%s). Nova tentativa em %.1fs (%d/%d).",
            result.provider or "?",
            result.status,
            result.message,
            delay,
            attempt + 1,
            attempts,
        )
        await asyncio.sleep(delay)
    assert result is not None
    return result


def _provider_detail(result: ChatResult) -> str:
    """Descrição curta do provedor para a mensagem de erro."""
    if result.provider and result.model:
        return f"{result.provider} ({result.model})"
    return result.provider or ""


def _failure_summary(failed: list[str], cause: str | None = None) -> str:
    names = ", ".join(failed[:5])
    summary = f"{len(failed)} lição(ões) não puderam ser geradas: {names}."
    if cause:
        summary += f" Último erro: {cause}"
    return summary


async def _generate_draft(
    session: AsyncSession,
    job: GenerationJob,
    program: LearningProgram,
    blueprint: LevelBlueprint,
    lesson: PlannedLesson,
    document: CurriculumDocument | None,
    chat: ChatFn,
    ui_language: str,
    seen_answers: dict[str, int] | None = None,
) -> LessonDraft:
    prompt = lesson_generation_prompt(
        blueprint,
        _lesson_blueprint(lesson),
        target_language=program.target_language,
        ui_language=ui_language,
        script=script_profile(program.target_language),
        curriculum_excerpt=curriculum_excerpt(document, lesson.source_ref),
    )
    messages = prompt.as_messages()
    last_errors: list[str] = []
    budget = settings.generation_lesson_max_tokens or 6000

    for _attempt in range(settings.generation_lesson_attempts or LESSON_ATTEMPTS):
        result = await _chat_with_retries(
            session,
            job,
            messages,
            chat,
            max_tokens=budget,
        )
        if not result.ok:
            detail = _provider_detail(result)
            prefix = f"{detail}: " if detail else ""
            raise GenerationError(
                f"Não foi possível gerar a lição {lesson.title!r}. "
                f"{prefix}{result.message or _label(ui_language, 'no_provider')}",
                kind="provider",
            )

        # O fallback pode assumir: guarda quem realmente respondeu para o painel.
        job.last_provider = result.provider
        job.last_model = result.model

        if result.finish_reason == "length":
            # O modelo cortou a resposta no meio do JSON: aumenta o orçamento
            # e pede a lição de novo.
            last_errors = ["A resposta foi truncada pelo provedor."]
            budget = min(budget * 2, 16_000)
        else:
            try:
                draft = parse_lesson(result.content)
            except (ValueError, json.JSONDecodeError) as exc:
                last_errors = [f"JSON inválido: {exc}"]
            else:
                # Correções mecânicas antes do validador: blocos, áudio,
                # transcrição normalizada e alternativas.
                fixes = repair_lesson_draft(draft)
                if fixes:
                    logger.info("Reparo automático na lição %s: %s", lesson.slug, "; ".join(fixes))
                if program.mode == "curriculum":
                    _fill_curriculum_refs(draft, lesson.source_ref)
                report = validate_lesson_draft(
                    draft,
                    blueprint,
                    require_curriculum_refs=program.mode == "curriculum",
                    seen_answers=seen_answers,
                )
                if report.approved:
                    return draft
                last_errors = list(report.errors)

        # Segunda tentativa: devolve a resposta e os erros, pedindo correção.
        messages = [
            *prompt.as_messages(),
            {"role": "assistant", "content": result.content[:6000]},
            {
                "role": "user",
                "content": (
                    "A resposta foi reprovada pelo validador. Corrija apenas o "
                    "que está listado e devolva o JSON completo da lição.\n"
                    + "\n".join(f"- {error}" for error in last_errors[:12])
                ),
            },
        ]

    detail = "; ".join(last_errors[:3]) or "resposta fora do formato"
    raise GenerationError(f"A lição {lesson.title!r} não passou na validação: {detail}")


def _lesson_blueprint(lesson: PlannedLesson) -> LessonBlueprint:
    return LessonBlueprint(
        slug=lesson.slug,
        title=lesson.title,
        objective=lesson.objective,
        can_do=lesson.objective,
    )


def _is_review_lesson(lesson: PlannedLesson) -> bool:
    """Lição de revisão pode retomar o vocabulário das anteriores."""
    text = f"{lesson.slug} {lesson.title}".casefold()
    return "revis" in text or "review" in text


async def _ensure_units(
    session: AsyncSession,
    program: LearningProgram,
    planned: list[PlannedUnit],
) -> dict[str, Unit]:
    existing = {
        unit.slug: unit
        for unit in await session.scalars(
            select(Unit).where(Unit.program_id == program.id)
        )
    }
    scope = f"program:{program.id.hex}"
    previous: Unit | None = None
    for index, unit in enumerate(planned):
        row = existing.get(unit.slug)
        if row is None:
            row = Unit(
                target_language=program.target_language,
                level=program.level,
                slug=unit.slug,
                title=unit.title,
                description=unit.goal,
                order_index=index,
                program_id=program.id,
                owner_user_id=program.user_id,
                scope=scope,
                source_ref=unit.source_ref,
                prerequisite_id=previous.id if previous is not None else None,
                is_published=True,
            )
            session.add(row)
            await session.flush()
        previous = row
        existing[unit.slug] = row
    return existing


def _item_kind(front_text: str) -> str:
    return "phrase" if len(front_text.split()) > 1 else "word"


async def _persist_lesson(
    session: AsyncSession,
    *,
    program: LearningProgram,
    unit: Unit,
    lesson_plan: PlannedLesson,
    draft: LessonDraft,
    ui_language: str,
    order_index: int,
) -> Lesson:
    lesson = Lesson(
        unit_id=unit.id,
        slug=lesson_plan.slug,
        title=draft.title or lesson_plan.title,
        order_index=order_index,
        kind="lesson",
        source_ref=draft.source_ref or lesson_plan.source_ref,
        is_published=True,
    )
    session.add(lesson)
    await session.flush()

    item_ids: dict[str, uuid.UUID] = {}
    for item_index, item in enumerate(draft.items):
        row = Item(
            lesson_id=lesson.id,
            kind=_item_kind(item.front_text),
            front_text=item.front_text,
            example=item.example,
            source_ref=item.source_ref,
            order_index=item_index,
        )
        session.add(row)
        await session.flush()
        session.add(ItemTranslation(item_id=row.id, locale=ui_language, gloss=item.gloss))
        item_ids[normalize_text(item.front_text)] = row.id

    for exercise_index, exercise in enumerate(draft.exercises):
        await _persist_exercise(
            session,
            lesson=lesson,
            exercise=exercise,
            item_ids=item_ids,
            order_index=exercise_index,
        )
    return lesson


async def _persist_exercise(
    session: AsyncSession,
    *,
    lesson: Lesson,
    exercise: ExerciseDraft,
    item_ids: dict[str, uuid.UUID],
    order_index: int,
) -> None:
    item_id = item_ids.get(normalize_text(exercise.answer))
    session.add(
        Exercise(
            lesson_id=lesson.id,
            item_id=item_id,
            type=exercise.type,
            skill=exercise.skill,
            prompt=exercise.prompt,
            answer=exercise.answer,
            options=exercise.options,
            payload=exercise.payload or None,
            audio_text=exercise.audio_text,
            explanation=exercise.explanation,
            source_ref=exercise.source_ref,
            image_prompt=exercise.image_prompt,
            validated_at=utcnow(),
            order_index=order_index,
        )
    )


async def _existing_lessons(session: AsyncSession, unit_ids: list[uuid.UUID]) -> set[str]:
    if not unit_ids:
        return set()
    rows = await session.scalars(
        select(Lesson.slug).where(Lesson.unit_id.in_(unit_ids))
    )
    return set(rows)


async def claim_job(session: AsyncSession) -> GenerationJob | None:
    """Pega o job mais antigo da fila. `FOR UPDATE SKIP LOCKED` evita duplicidade."""

    job = await session.scalar(
        select(GenerationJob)
        .where(GenerationJob.status == "queued")
        .order_by(GenerationJob.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None

    job.status = "planning"
    job.stage = "planning"
    job.attempts += 1
    job.started_at = job.started_at or utcnow()
    job.heartbeat_at = utcnow()
    job.error = None
    program = await session.get(LearningProgram, job.program_id)
    if program is not None:
        program.status = "planning"
    await session.commit()
    return job


async def _touch(
    session: AsyncSession,
    job: GenerationJob,
    program: LearningProgram,
    *,
    status: str | None = None,
    stage: str | None = None,
    label: str | None = None,
) -> None:
    if status is not None:
        job.status = status
        program.status = status
    if stage is not None:
        job.stage = stage
    if label is not None:
        job.current_label = label
    job.heartbeat_at = utcnow()
    await session.commit()


async def _finish(
    session: AsyncSession,
    job: GenerationJob,
    program: LearningProgram,
    user: User | None,
    *,
    status: Literal["ready", "partial", "failed", "cancelled"],
    label: str,
    error: str | None = None,
) -> None:
    now = utcnow()
    job.status = status
    job.stage = "done" if status in {"ready", "partial"} else status
    job.current_label = label
    job.error = error
    job.finished_at = now
    job.heartbeat_at = now
    program.status = status
    program.error = error
    if status in {"ready", "partial", "failed", "cancelled"}:
        program.finished_at = now
    await session.commit()


async def execute_job(
    session: AsyncSession,
    job_id: uuid.UUID,
    *,
    chat: ChatFn = chat_with_fallback,
) -> str:
    """Executa um job já reivindicado e devolve o status final."""

    job = await session.get(GenerationJob, job_id)
    if job is None:
        raise GenerationError("Job não encontrado.")
    program = await session.get(LearningProgram, job.program_id)
    if program is None:
        raise GenerationError("Programa não encontrado.")
    user = await session.get(User, job.user_id)
    if user is None:
        raise GenerationError("Usuário não encontrado.")
    # Guardado antes do try: depois de um rollback o ORM expira os atributos e
    # qualquer acesso dispararia IO fora do greenlet.
    ui_language = user.ui_language

    try:
        blueprint = get_blueprint(program.level)
        document = (
            await session.get(CurriculumDocument, program.curriculum_document_id)
            if program.curriculum_document_id
            else None
        )
        planned = plan_units(program, blueprint, document, ui_language=user.ui_language)
        total_units, total_lessons, total_exercises = program_totals(
            _curriculum_outline(document), program.level
        )
        program.total_units = min(total_units, len(planned))
        program.total_lessons = sum(len(unit.lessons) for unit in planned) or total_lessons
        program.total_exercises = (
            program.total_lessons * EXERCISES_PER_LESSON or total_exercises
        )
        job.total_lessons = program.total_lessons
        job.total_exercises = program.total_exercises
        await _touch(
            session,
            job,
            program,
            status="planning",
            stage="planning",
            label=_label(ui_language, "planning"),
        )

        units = await _ensure_units(session, program, planned)
        done_slugs = await _existing_lessons(session, [unit.id for unit in units.values()])
        program.generated_units = len(units)
        await session.commit()

        # Vocabulário já gravado: retomar um job não repete o que as lições
        # anteriores do mesmo programa já usaram.
        seen_answers: dict[str, int] = {}
        existing_rows = await session.execute(
            select(Exercise.answer, Lesson.title)
            .join(Lesson, Lesson.id == Exercise.lesson_id)
            .join(Unit, Unit.id == Lesson.unit_id)
            .where(Unit.program_id == program.id)
        )
        for answer, _title in existing_rows.all():
            key = normalize_text(answer or "")
            if key:
                seen_answers[key] = seen_answers.get(key, 0) + 1

        total = program.total_lessons or 1
        done = sum(1 for plan in planned for lesson in plan.lessons if lesson.slug in done_slugs)
        failed_lessons: list[str] = []
        consecutive_provider_failures = 0
        content_failures = 0
        max_provider_failures = max(1, settings.generation_max_consecutive_failures)
        # Se mais da metade das lições é reprovada, o modelo não está
        # seguindo o contrato: adianta mais insistir.
        max_content_failures = max(3, total // 2)
        for unit_plan in planned:
            unit = units[unit_plan.slug]
            for lesson_index, lesson_plan in enumerate(unit_plan.lessons):
                await session.refresh(program)
                if program.status == "cancelled" or not program.is_active:
                    await _finish(
                        session,
                        job,
                        program,
                        user,
                        status="cancelled",
                        label=_label(ui_language, "cancelled"),
                    )
                    return "cancelled"
                if lesson_plan.slug in done_slugs:
                    continue

                await _touch(
                    session,
                    job,
                    program,
                    status="generating",
                    stage="generating",
                    label=_label(
                        ui_language,
                        "lesson",
                        done=done + 1,
                        total=total,
                        title=lesson_plan.title,
                    ),
                )
                try:
                    draft = await _generate_draft(
                        session,
                        job,
                        program,
                        blueprint,
                        lesson_plan,
                        document,
                        chat,
                        ui_language,
                        seen_answers=(
                            None if _is_review_lesson(lesson_plan) else seen_answers
                        ),
                    )
                except GenerationError as exc:
                    # Uma lição problemática não pode derrubar as outras 19:
                    # o programa termina parcial e o retry gera só o que falta.
                    failed_lessons.append(lesson_plan.title)
                    logger.warning("Lição %s falhou: %s", lesson_plan.slug, exc)
                    if exc.kind == "provider":
                        consecutive_provider_failures += 1
                        if consecutive_provider_failures >= max_provider_failures:
                            raise GenerationError(
                                _failure_summary(failed_lessons, str(exc)), kind="provider"
                            ) from exc
                    else:
                        content_failures += 1
                        if content_failures > max_content_failures:
                            raise GenerationError(
                                _failure_summary(failed_lessons, str(exc)), kind="content"
                            ) from exc
                    continue

                consecutive_provider_failures = 0
                await _persist_lesson(
                    session,
                    program=program,
                    unit=unit,
                    lesson_plan=lesson_plan,
                    draft=draft,
                    ui_language=ui_language,
                    order_index=lesson_index,
                )
                done += 1
                job.done_lessons = done
                job.done_exercises += len(draft.exercises)
                program.generated_lessons = done
                program.generated_exercises += len(draft.exercises)
                if not _is_review_lesson(lesson_plan):
                    for exercise in draft.exercises:
                        key = normalize_text(exercise.answer)
                        if key:
                            seen_answers[key] = seen_answers.get(key, 0) + 1
                await session.commit()

        ready = program.generated_lessons >= program.total_lessons
        if failed_lessons and program.generated_lessons == 0:
            # Nada saiu: é falha do provedor (ou da chave), não do conteúdo.
            raise GenerationError(_failure_summary(failed_lessons))
        final: Literal["ready", "partial"] = "ready" if ready else "partial"
        await _finish(
            session,
            job,
            program,
            user,
            status=final,
            label=_label(ui_language, "done" if ready else "partial"),
            error=None if ready else _failure_summary(failed_lessons),
        )
        return final

    except GenerationError as exc:
        await session.rollback()
        job = await session.get(GenerationJob, job_id)
        program = await session.get(LearningProgram, job.program_id) if job else None
        if job is not None and program is not None:
            await _finish(
                session,
                job,
                program,
                user,
                status="failed",
                label=_label(ui_language, "failed"),
                error=str(exc)[:500],
            )
        return "failed"
    except Exception as exc:  # noqa: BLE001 - o job nunca derruba o worker
        logger.exception("Falha inesperada no job %s", job_id)
        await session.rollback()
        job = await session.get(GenerationJob, job_id)
        program = await session.get(LearningProgram, job.program_id) if job else None
        if job is not None and program is not None:
            await _finish(
                session,
                job,
                program,
                user,
                status="failed",
                label=_label(ui_language, "failed"),
                error=f"Falha inesperada: {exc}"[:500],
            )
        return "failed"


async def requeue_stale_jobs(
    session: AsyncSession, *, older_than: timedelta | None = None
) -> int:
    """Devolve à fila jobs órfãos (processo caiu no meio da geração)."""

    window = (
        older_than
        if older_than is not None
        else timedelta(minutes=settings.generation_stale_minutes)
    )
    cutoff = utcnow() - window
    jobs = list(
        await session.scalars(
            select(GenerationJob).where(
                GenerationJob.status.in_(["planning", "generating", "validating"]),
                GenerationJob.heartbeat_at.is_not(None),
                GenerationJob.heartbeat_at < cutoff,
            )
        )
    )
    for job in jobs:
        job.status = "queued"
        job.stage = "queued"
        job.current_label = "Aguardando na fila"
        program = await session.get(LearningProgram, job.program_id)
        if program is not None and program.is_active:
            program.status = "queued"
    await session.commit()
    return len(jobs)


async def run_once(
    *,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    chat: ChatFn = chat_with_fallback,
) -> str | None:
    """Processa um job da fila; devolve o status final ou `None` se vazia."""

    factory = session_factory or get_session_factory()
    async with factory() as session:
        job = await claim_job(session)
        if job is None:
            return None
        return await execute_job(session, job.id, chat=chat)


async def worker_loop(stop: asyncio.Event) -> None:
    """Laço contínuo; só roda quando `generation_worker_enabled` é verdadeiro."""

    poll = max(1.0, settings.generation_worker_poll_seconds)
    logger.info("Worker de geração iniciado (poll %.1fs).", poll)
    # No arranque, jobs que estavam em andamento pertencem a um processo
    # anterior: voltam para a fila em vez de esperar o tempo de expiração.
    try:
        factory = get_session_factory()
        async with factory() as session:
            requeued = await requeue_stale_jobs(
                session,
                older_than=timedelta(seconds=settings.generation_startup_grace_seconds),
            )
            if requeued:
                logger.info("%d job(s) órfão(s) voltaram para a fila.", requeued)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - o laço não pode morrer
        logger.exception("Erro ao requeuear jobs órfãos")

    while not stop.is_set():
        processed: str | None = None
        try:
            factory = get_session_factory()
            async with factory() as session:
                await requeue_stale_jobs(session)
            processed = await run_once()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - o laço não pode morrer
            logger.exception("Erro no worker de geração")
        if processed is None:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=poll)
    logger.info("Worker de geração encerrado.")


def start_worker() -> tuple[asyncio.Task[None], asyncio.Event] | None:
    """Cria a tarefa de background; usado pelo lifespan da API."""

    if not settings.generation_worker_enabled or settings.app_env == "test":
        return None
    stop = asyncio.Event()
    task = asyncio.create_task(worker_loop(stop), name="generation-worker")
    return task, stop


async def stop_worker(handle: tuple[asyncio.Task[None], asyncio.Event] | None) -> None:
    if handle is None:
        return
    task, stop = handle
    stop.set()
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await task
