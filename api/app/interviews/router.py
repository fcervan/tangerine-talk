"""Rotas de entrevistas com IA e do currículo profissional (CV)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.deps import CurrentUser, SessionDep
from ..models import InterviewSession, InterviewTurn, Resume, User
from . import resumes as resumes_service
from . import service
from .schemas import (
    InterviewAudioOut,
    InterviewCreateIn,
    InterviewMetaOut,
    InterviewOut,
    InterviewStartOut,
    InterviewSummaryOut,
    InterviewTurnIn,
    InterviewTurnOut,
    InterviewTurnResultOut,
    ResumeOut,
    ResumeUpdateIn,
)
from .service import InterviewError

router = APIRouter(tags=["interviews"])


def _resume_out(row: Resume) -> ResumeOut:
    data = resumes_service.resume_to_dict(row)
    return ResumeOut(**data)


async def _get_resume(session: AsyncSession, user: User, resume_id: uuid.UUID) -> Resume:
    row = await session.scalar(
        select(Resume).where(Resume.id == resume_id, Resume.user_id == user.id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Currículo não encontrado.")
    return row


@router.get("/resumes", response_model=list[ResumeOut])
async def list_resumes(user: CurrentUser, session: SessionDep) -> list[ResumeOut]:
    rows = await session.scalars(
        select(Resume).where(Resume.user_id == user.id).order_by(Resume.created_at.desc())
    )
    return [_resume_out(row) for row in rows]


@router.post("/resumes", response_model=ResumeOut, status_code=status.HTTP_201_CREATED)
async def create_resume(
    user: CurrentUser,
    session: SessionDep,
    file: Annotated[UploadFile | None, File()] = None,
    text: Annotated[str | None, Form()] = None,
    title: Annotated[str | None, Form()] = None,
    language: Annotated[str | None, Form()] = None,
) -> ResumeOut:
    filename: str | None = None
    content_type: str | None = None
    size_bytes: int | None = None
    source = "text"
    if file is not None and file.filename:
        data = await file.read()
        if len(data) > 5 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Arquivo maior que 5 MB.")
        try:
            raw_text = resumes_service.extract_upload_text(file.filename, file.content_type, data)
        except resumes_service.ResumeError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        filename = file.filename[:255]
        content_type = (file.content_type or "")[:120] or None
        size_bytes = len(data)
        source = "upload"
    elif text and text.strip():
        try:
            raw_text = resumes_service.extract_text_input(text)
        except resumes_service.ResumeError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    else:
        raise HTTPException(
            status_code=422, detail="Envie um arquivo (PDF, DOCX, TXT ou MD) ou cole o texto."
        )

    profile = await resumes_service.build_profile(session, user, raw_text)
    existing = await session.scalar(select(Resume.id).where(Resume.user_id == user.id).limit(1))
    row = Resume(
        user_id=user.id,
        title=(title or filename or "Meu currículo").strip()[:160],
        language=(language or None),
        source=source,
        original_filename=filename,
        content_type=content_type,
        size_bytes=size_bytes,
        raw_text=raw_text,
        profile=profile,
        is_active=existing is None,
    )
    session.add(row)
    await session.flush()
    if row.is_active:
        await resumes_service.deactivate_others(session, user.id, keep_id=row.id)
    await session.commit()
    return _resume_out(row)


@router.patch("/resumes/{resume_id}", response_model=ResumeOut)
async def update_resume(
    resume_id: uuid.UUID,
    payload: ResumeUpdateIn,
    user: CurrentUser,
    session: SessionDep,
) -> ResumeOut:
    row = await _get_resume(session, user, resume_id)
    if payload.title is not None:
        row.title = payload.title.strip()[:160] or row.title
    if payload.language is not None:
        row.language = payload.language or None
    if payload.raw_text is not None:
        row.raw_text = payload.raw_text[: resumes_service.MAX_TEXT_CHARS]
    if payload.profile is not None:
        row.profile = payload.profile.model_dump()
    await session.commit()
    return _resume_out(row)


@router.post("/resumes/{resume_id}/activate", response_model=ResumeOut)
async def activate_resume(
    resume_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ResumeOut:
    row = await _get_resume(session, user, resume_id)
    await resumes_service.deactivate_others(session, user.id, keep_id=row.id)
    row.is_active = True
    await session.commit()
    return _resume_out(row)


@router.delete("/resumes/{resume_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_resume(resume_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    row = await _get_resume(session, user, resume_id)
    was_active = row.is_active
    await session.delete(row)
    await session.flush()
    if was_active:
        nxt = await session.scalar(
            select(Resume)
            .where(Resume.user_id == user.id)
            .order_by(Resume.created_at.desc())
            .limit(1)
        )
        if nxt is not None:
            nxt.is_active = True
    await session.commit()


# ── Entrevistas ────────────────────────────────────────────────────────────


def _turn_out(turn: InterviewTurn) -> InterviewTurnOut:
    return InterviewTurnOut(
        id=str(turn.id),
        seq=turn.seq,
        role=turn.role,  # type: ignore[arg-type]
        text=turn.text,
        translation=turn.translation,
        duration_ms=turn.duration_ms,
    )


def _audio_out(audio: dict[str, Any] | None) -> InterviewAudioOut:
    if not audio:
        return InterviewAudioOut()
    return InterviewAudioOut(
        audio_base64=audio.get("audio_base64"),
        content_type=audio.get("content_type"),
    )


async def _turns(session: AsyncSession, session_id: uuid.UUID) -> list[InterviewTurn]:
    return list(
        await session.scalars(
            select(InterviewTurn)
            .where(InterviewTurn.session_id == session_id)
            .order_by(InterviewTurn.seq)
        )
    )


async def _interview_out(session: AsyncSession, row: InterviewSession) -> InterviewOut:
    turns = await _turns(session, row.id)
    return InterviewOut(
        id=str(row.id),
        target_language=row.target_language,
        ui_language=row.ui_language,
        stage=row.stage,
        stage_key=service.stage_key(row.stage),
        mode=row.mode,
        status=row.status,
        score=row.score,
        report=row.report,
        xp_awarded=row.xp_awarded,
        turns=[_turn_out(turn) for turn in turns],
        started_at=row.started_at,
        ended_at=row.ended_at,
        duration_ms=row.duration_ms,
    )


async def _get_session(
    session: AsyncSession, user: User, interview_id: uuid.UUID
) -> InterviewSession:
    row = await session.scalar(
        select(InterviewSession).where(
            InterviewSession.id == interview_id,
            InterviewSession.user_id == user.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Entrevista não encontrada.")
    return row


@router.get("/interviews/meta", response_model=InterviewMetaOut)
async def interview_meta(user: CurrentUser, session: SessionDep) -> InterviewMetaOut:
    data = await service.progress_meta(session, user)
    resume = await service.active_resume(session, user.id)
    return InterviewMetaOut(**data, active_resume_id=str(resume.id) if resume else None)


@router.post("/interviews", response_model=InterviewStartOut, status_code=status.HTTP_201_CREATED)
async def create_interview(
    payload: InterviewCreateIn, user: CurrentUser, session: SessionDep
) -> InterviewStartOut:
    try:
        row, turn, audio = await service.start_session(session, user, payload.stage)
    except InterviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return InterviewStartOut(
        session=await _interview_out(session, row),
        reply=_turn_out(turn),
        audio=_audio_out(audio),
        tts_ok=bool(audio),
    )


@router.get("/interviews", response_model=list[InterviewSummaryOut])
async def list_interviews(
    user: CurrentUser, session: SessionDep, limit: int = 30
) -> list[InterviewSummaryOut]:
    limit = max(1, min(limit, 100))
    rows = await session.scalars(
        select(InterviewSession)
        .where(InterviewSession.user_id == user.id)
        .order_by(InterviewSession.created_at.desc())
        .limit(limit)
    )
    return [
        InterviewSummaryOut(
            id=str(row.id),
            target_language=row.target_language,
            stage=row.stage,
            stage_key=service.stage_key(row.stage),
            status=row.status,
            score=row.score,
            turns=row.turn_count,
            started_at=row.started_at,
            ended_at=row.ended_at,
            duration_ms=row.duration_ms,
            xp_awarded=row.xp_awarded,
        )
        for row in rows
    ]


@router.get("/interviews/{interview_id}", response_model=InterviewOut)
async def get_interview(
    interview_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> InterviewOut:
    row = await _get_session(session, user, interview_id)
    return await _interview_out(session, row)


@router.post("/interviews/{interview_id}/turn", response_model=InterviewTurnResultOut)
async def interview_turn(
    interview_id: uuid.UUID,
    payload: InterviewTurnIn,
    user: CurrentUser,
    session: SessionDep,
) -> InterviewTurnResultOut:
    row = await _get_session(session, user, interview_id)
    try:
        result = await service.answer(session, user, row, payload.text, payload.duration_ms)
    except InterviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return InterviewTurnResultOut(
        ok=True,
        transcript=result.transcript,
        matched=result.matched,
        action=result.action,  # type: ignore[arg-type]
        reply=_turn_out(result.turn),
        audio=_audio_out(result.audio),
        tts_ok=bool(result.audio),
        session=await _interview_out(session, row),
    )


@router.post("/interviews/{interview_id}/repeat", response_model=InterviewAudioOut)
async def repeat_interview_line(
    interview_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> InterviewAudioOut:
    row = await _get_session(session, user, interview_id)
    try:
        audio = await service.repeat_line(session, user, row)
    except InterviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _audio_out(audio)


@router.post("/interviews/{interview_id}/end", response_model=InterviewOut)
async def end_interview(
    interview_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> InterviewOut:
    row = await _get_session(session, user, interview_id)
    try:
        await service.end_session(session, user, row)
    except InterviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return await _interview_out(session, row)


@router.delete("/interviews/{interview_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_interview(interview_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    row = await _get_session(session, user, interview_id)
    await session.delete(row)
    await session.commit()
