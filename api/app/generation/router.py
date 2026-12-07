"""Rotas do onboarding v3: currículo importado e programas em background."""

from __future__ import annotations

import hashlib
import uuid
from typing import Annotated, Literal, cast

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select

from ..auth.deps import CurrentUser, SessionDep
from ..i18n import DEFAULT_LOCALE, normalize_locale, validate_target_language
from ..models import CurriculumDocument, GenerationJob, LearningProgram, User
from ..models.base import utcnow
from ..providers.client import resolve_chain
from .api_schemas import (
    CurriculumListItem,
    CurriculumOut,
    CurriculumPatchIn,
    CurriculumTextIn,
    CurriculumUrlIn,
    ProgramOut,
)
from .blueprints import get_blueprint
from .curriculum import (
    MAX_BYTES,
    CurriculumError,
    ExtractedDocument,
    build_outline,
    extract_file,
    extract_pasted,
    extract_url,
)
from .schemas import CurriculumOutline
from .service import latest_job, program_payload

router = APIRouter(tags=["generation"])

PREVIEW_CHARS = 600


async def _provider_chain(session: SessionDep, user: User) -> list[dict[str, str]]:
    """Cadeia de texto configurada (principal → fallbacks), para a UI."""

    chain = await resolve_chain(session, user.id, "text")
    return [{"provider": target.provider, "model": target.model} for target in chain]


def _ui(user: User, value: str | None) -> str:
    try:
        return normalize_locale(value or user.ui_language)
    except ValueError:
        return DEFAULT_LOCALE


def _outline_from(document: CurriculumDocument) -> CurriculumOutline:
    if not document.outline:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este material ainda não tem um outline.",
        )
    try:
        return CurriculumOutline.model_validate(document.outline)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="O outline salvo está inválido; importe o material de novo.",
        ) from exc


async def _store(
    session: SessionDep,
    user: User,
    *,
    document: ExtractedDocument,
    outline: CurriculumOutline,
    source_type: Literal["file", "text", "url"],
    outline_source: Literal["llm", "heuristic"],
    filename: str | None = None,
    source_url: str | None = None,
) -> CurriculumOut:
    text = document.text
    row = CurriculumDocument(
        user_id=user.id,
        source_type=source_type,
        source_url=source_url or document.source_url,
        filename=filename,
        content_type=document.content_type,
        size_bytes=document.size_bytes or len(text.encode("utf-8")),
        content_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        extracted_text=text,
        outline=outline.model_dump(mode="json"),
        fetched_at=utcnow() if source_type == "url" else None,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _out(row, outline, outline_source, document)


def _out(
    row: CurriculumDocument,
    outline: CurriculumOutline,
    outline_source: Literal["llm", "heuristic"],
    document: ExtractedDocument,
) -> CurriculumOut:
    warnings = list(dict.fromkeys([*outline.warnings, *document.warnings]))
    return CurriculumOut(
        document_id=row.id,
        source_type=cast(Literal["file", "text", "url"], row.source_type),
        title=outline.title,
        filename=row.filename,
        source_url=row.source_url,
        extracted_chars=len(row.extracted_text),
        preview=row.extracted_text[:PREVIEW_CHARS],
        outline=outline,
        outline_source=outline_source,
        warnings=warnings,
        created_at=row.created_at,
    )


@router.post("/me/curriculum/file", response_model=CurriculumOut)
async def import_curriculum_file(
    user: CurrentUser,
    session: SessionDep,
    file: Annotated[UploadFile, File()],
    target_language: Annotated[str, Form()],
    level: Annotated[str, Form()],
    ui_language: Annotated[str | None, Form()] = None,
) -> CurriculumOut:
    try:
        get_blueprint(level)
        target_language = validate_target_language(target_language)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Arquivo maior que 5 MB.")

    try:
        document = extract_file(file.filename or "material", file.content_type, data)
    except CurriculumError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    outline, source = await build_outline(
        session,
        user.id,
        document,
        target_language=target_language,
        level=level,
        ui_language=_ui(user, ui_language),
        filename=file.filename,
    )
    return await _store(
        session,
        user,
        document=document,
        outline=outline,
        source_type="file",
        outline_source=source,
        filename=file.filename,
    )


@router.post("/me/curriculum/text", response_model=CurriculumOut)
async def import_curriculum_text(
    payload: CurriculumTextIn, user: CurrentUser, session: SessionDep
) -> CurriculumOut:
    try:
        document = extract_pasted(payload.text)
    except CurriculumError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    outline, source = await build_outline(
        session,
        user.id,
        document,
        target_language=payload.target_language,
        level=payload.level,
        ui_language=_ui(user, payload.ui_language),
    )
    return await _store(
        session,
        user,
        document=document,
        outline=outline,
        source_type="text",
        outline_source=source,
    )


@router.post("/me/curriculum/url", response_model=CurriculumOut)
async def import_curriculum_url(
    payload: CurriculumUrlIn, user: CurrentUser, session: SessionDep
) -> CurriculumOut:
    try:
        document = await extract_url(payload.url)
    except CurriculumError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    outline, source = await build_outline(
        session,
        user.id,
        document,
        target_language=payload.target_language,
        level=payload.level,
        ui_language=_ui(user, payload.ui_language),
    )
    return await _store(
        session,
        user,
        document=document,
        outline=outline,
        source_type="url",
        outline_source=source,
        source_url=document.source_url,
    )


@router.get("/me/curriculum", response_model=list[CurriculumListItem])
async def list_curriculum(user: CurrentUser, session: SessionDep) -> list[CurriculumListItem]:
    rows = await session.scalars(
        select(CurriculumDocument)
        .where(CurriculumDocument.user_id == user.id)
        .order_by(CurriculumDocument.created_at.desc())
    )
    return [
        CurriculumListItem(
            document_id=row.id,
            source_type=cast(Literal["file", "text", "url"], row.source_type),
            title=(row.outline or {}).get("title") or row.filename,
            filename=row.filename,
            extracted_chars=len(row.extracted_text),
            created_at=row.created_at,
        )
        for row in rows
    ]


async def _owned_document(
    session: SessionDep, user: User, document_id: uuid.UUID
) -> CurriculumDocument:
    row = await session.scalar(
        select(CurriculumDocument).where(
            CurriculumDocument.id == document_id,
            CurriculumDocument.user_id == user.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Currículo não encontrado.")
    return row


@router.get("/me/curriculum/{document_id}", response_model=CurriculumOut)
async def read_curriculum(
    document_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> CurriculumOut:
    row = await _owned_document(session, user, document_id)
    outline = _outline_from(row)
    document = ExtractedDocument(
        text=row.extracted_text,
        content_type=row.content_type,
        size_bytes=row.size_bytes,
        source_url=row.source_url,
    )
    source: Literal["llm", "heuristic"] = (
        "llm"
        if outline.warnings and "sem IA" not in outline.warnings[0]
        else "heuristic"
    )
    return _out(row, outline, source, document)


@router.patch("/me/curriculum/{document_id}", response_model=CurriculumOut)
async def update_curriculum(
    document_id: uuid.UUID,
    payload: CurriculumPatchIn,
    user: CurrentUser,
    session: SessionDep,
) -> CurriculumOut:
    row = await _owned_document(session, user, document_id)
    outline = payload.outline or _outline_from(row)
    row.outline = outline.model_dump(mode="json")
    await session.commit()
    document = ExtractedDocument(
        text=row.extracted_text,
        content_type=row.content_type,
        size_bytes=row.size_bytes,
        source_url=row.source_url,
    )
    return _out(row, outline, "heuristic" if not payload.outline else "llm", document)


@router.delete("/me/curriculum/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_curriculum(
    document_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> None:
    row = await _owned_document(session, user, document_id)
    await session.delete(row)
    await session.commit()


@router.get("/me/programs", response_model=list[ProgramOut])
async def list_programs(user: CurrentUser, session: SessionDep) -> list[ProgramOut]:
    programs = list(
        await session.scalars(
            select(LearningProgram)
            .where(LearningProgram.user_id == user.id)
            .order_by(LearningProgram.created_at.desc())
        )
    )
    items: list[ProgramOut] = []
    chain = await _provider_chain(session, user)
    for program in programs:
        job = await latest_job(session, program.id)
        items.append(
            ProgramOut.model_validate(program_payload(program, job, provider_chain=chain))
        )
    return items


@router.get("/me/programs/{program_id}", response_model=ProgramOut)
async def read_program(
    program_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ProgramOut:
    program = await session.scalar(
        select(LearningProgram).where(
            LearningProgram.id == program_id,
            LearningProgram.user_id == user.id,
        )
    )
    if program is None:
        raise HTTPException(status_code=404, detail="Programa não encontrado.")
    job = await latest_job(session, program.id)
    chain = await _provider_chain(session, user)
    return ProgramOut.model_validate(
        program_payload(program, job, provider_chain=chain)
    )


@router.post("/me/programs/{program_id}/retry", response_model=ProgramOut)
async def retry_program(
    program_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ProgramOut:
    program = await session.scalar(
        select(LearningProgram).where(
            LearningProgram.id == program_id,
            LearningProgram.user_id == user.id,
        )
    )
    if program is None:
        raise HTTPException(status_code=404, detail="Programa não encontrado.")

    job = await latest_job(session, program.id)
    if job is None:
        job = GenerationJob(
            user_id=user.id,
            program_id=program.id,
            total_lessons=program.total_lessons,
            total_exercises=program.total_exercises,
        )
        session.add(job)
    job.status = "queued"
    job.stage = "queued"
    job.current_label = "Aguardando na fila"
    job.error = None
    job.attempts += 1
    job.finished_at = None
    job.heartbeat_at = None
    job.started_at = None
    program.status = "queued"
    program.error = None
    # Retomar um programa cancelado também o reativa no painel.
    program.is_active = True
    await session.commit()
    await session.refresh(job)
    chain = await _provider_chain(session, user)
    return ProgramOut.model_validate(
        program_payload(program, job, provider_chain=chain)
    )


@router.post("/me/programs/{program_id}/cancel", response_model=ProgramOut)
async def cancel_program(
    program_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ProgramOut:
    program = await session.scalar(
        select(LearningProgram).where(
            LearningProgram.id == program_id,
            LearningProgram.user_id == user.id,
        )
    )
    if program is None:
        raise HTTPException(status_code=404, detail="Programa não encontrado.")

    program.is_active = False
    program.status = "cancelled"
    job = await latest_job(session, program.id)
    if job and job.status in {"queued", "planning", "generating", "validating"}:
        job.status = "cancelled"
        job.finished_at = utcnow()
    await session.commit()
    chain = await _provider_chain(session, user)
    return ProgramOut.model_validate(
        program_payload(program, job, provider_chain=chain)
    )
