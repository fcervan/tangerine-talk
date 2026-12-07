"""Serviço de programas: cria o programa do onboarding e a fila de geração."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import CurriculumDocument, GenerationJob, LearningProgram
from ..models.base import utcnow
from .blueprints import get_blueprint
from .curriculum import program_totals
from .schemas import CurriculumOutline


async def deactivate_user_programs(
    session: AsyncSession, user_id: uuid.UUID, target_language: str
) -> None:
    """Só um programa ativo por usuário e idioma; cancela jobs pendentes antigos."""

    active = list(
        await session.scalars(
            select(LearningProgram).where(
                LearningProgram.user_id == user_id,
                LearningProgram.target_language == target_language,
                LearningProgram.is_active.is_(True),
            )
        )
    )
    for program in active:
        program.is_active = False
        if program.status in {"queued", "planning", "generating", "validating"}:
            program.status = "cancelled"
        await session.execute(
            update(GenerationJob)
            .where(
                GenerationJob.program_id == program.id,
                GenerationJob.status.in_(["queued", "planning", "generating", "validating"]),
            )
            .values(status="cancelled", finished_at=utcnow())
        )


def outline_from_document(document: CurriculumDocument) -> CurriculumOutline | None:
    if not document.outline:
        return None
    try:
        return CurriculumOutline.model_validate(document.outline)
    except ValueError:
        return None


async def create_program(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    target_language: str,
    level: str,
    mode: str,
    curriculum_document: CurriculumDocument | None = None,
) -> tuple[LearningProgram, GenerationJob]:
    """Cria o programa e enfileira a geração. O worker consome o job depois."""

    blueprint = get_blueprint(level)
    outline = outline_from_document(curriculum_document) if curriculum_document else None
    total_units, total_lessons, total_exercises = program_totals(outline, level)
    if mode == "standard":
        total_units = len(blueprint.units)
        total_lessons = blueprint.total_lessons
        total_exercises = blueprint.total_exercises

    await deactivate_user_programs(session, user_id, target_language)

    program = LearningProgram(
        user_id=user_id,
        target_language=target_language,
        level=level,
        mode=mode,
        status="queued",
        curriculum_document_id=curriculum_document.id if curriculum_document else None,
        total_units=total_units,
        total_lessons=total_lessons,
        total_exercises=total_exercises,
        is_active=True,
    )
    session.add(program)
    await session.flush()

    job = GenerationJob(
        user_id=user_id,
        program_id=program.id,
        status="queued",
        stage="queued",
        total_lessons=total_lessons,
        total_exercises=total_exercises,
        current_label="Aguardando na fila",
    )
    session.add(job)
    await session.flush()
    return program, job


def percent(done: int, total: int) -> int:
    if total <= 0:
        return 0
    return min(100, round(done * 100 / total))


def program_payload(
    program: LearningProgram,
    job: GenerationJob | None = None,
    provider_chain: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Formato estável para a UI, sem expor modelos internos do banco."""

    return {
        "id": str(program.id),
        "target_language": program.target_language,
        "level": program.level,
        "mode": program.mode,
        "status": program.status,
        "is_active": program.is_active,
        "curriculum_document_id": (
            str(program.curriculum_document_id) if program.curriculum_document_id else None
        ),
        "totals": {
            "units": program.total_units,
            "lessons": program.total_lessons,
            "exercises": program.total_exercises,
        },
        "generated": {
            "units": program.generated_units,
            "lessons": program.generated_lessons,
            "exercises": program.generated_exercises,
        },
        "percent": percent(program.generated_exercises, program.total_exercises),
        "error": program.error,
        "provider_chain": list(provider_chain or []),
        "job": {
            "id": str(job.id),
            "status": job.status,
            "stage": job.stage,
            "current_label": job.current_label,
            "done_lessons": job.done_lessons,
            "total_lessons": job.total_lessons,
            "done_exercises": job.done_exercises,
            "total_exercises": job.total_exercises,
            "attempts": job.attempts,
            "error": job.error,
            "last_provider": job.last_provider,
            "last_model": job.last_model,
            "heartbeat_at": job.heartbeat_at.isoformat() if job.heartbeat_at else None,
            "started_at": job.started_at.isoformat() if job.started_at else None,
            "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        }
        if job
        else None,
        "created_at": program.created_at.isoformat(),
        "finished_at": program.finished_at.isoformat() if program.finished_at else None,
    }


async def latest_job(session: AsyncSession, program_id: uuid.UUID) -> GenerationJob | None:
    return await session.scalar(
        select(GenerationJob)
        .where(GenerationJob.program_id == program_id)
        .order_by(GenerationJob.created_at.desc())
        .limit(1)
    )
