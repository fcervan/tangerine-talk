"""Rotas de entrevistas com IA e do currículo profissional (CV)."""

from __future__ import annotations

import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.deps import CurrentUser, SessionDep
from ..config import settings
from ..models import InterviewRecording, InterviewSession, InterviewTurn, Resume, User
from . import recordings as rec_service
from . import resumes as resumes_service
from . import service
from .schemas import (
    InterviewAudioOut,
    InterviewCleanupOut,
    InterviewCreateIn,
    InterviewMetaOut,
    InterviewOut,
    InterviewRecordingCompleteIn,
    InterviewRecordingCreatedOut,
    InterviewRecordingCreateIn,
    InterviewRecordingItemOut,
    InterviewRecordingOut,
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


def _recording_dict(rec: InterviewRecording) -> dict[str, Any]:
    return {
        "id": str(rec.id),
        "session_id": str(rec.session_id),
        "status": rec.status,
        "content_type": rec.content_type,
        "size_bytes": rec.size_bytes,
        "duration_ms": rec.duration_ms,
        "width": rec.width,
        "height": rec.height,
        "created_at": rec.created_at,
        "updated_at": rec.updated_at,
    }


def _recording_out(rec: InterviewRecording) -> InterviewRecordingOut:
    return InterviewRecordingOut(**_recording_dict(rec))


async def _session_recording(
    session: AsyncSession, session_id: uuid.UUID
) -> InterviewRecording | None:
    return await session.scalar(
        select(InterviewRecording).where(InterviewRecording.session_id == session_id)
    )


async def _delete_interview_rows(session: AsyncSession, row: InterviewSession) -> None:
    """Remove arquivos e registros da entrevista (turnos, gravação e sessão)."""
    rec_service.remove_session_files(row.user_id, row.id)
    await session.execute(delete(InterviewRecording).where(InterviewRecording.session_id == row.id))
    await session.execute(delete(InterviewTurn).where(InterviewTurn.session_id == row.id))
    await session.delete(row)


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
    recording = await _session_recording(session, row.id)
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
        question_count=service.question_count(row),
        recording=_recording_out(recording) if recording else None,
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
    used = await rec_service.user_usage(session, user.id)
    count = await rec_service.user_recording_count(session, user.id)
    is_owner = user.role == "owner"
    server_used = await rec_service.server_usage(session) if is_owner else None
    return InterviewMetaOut(
        **data,
        active_resume_id=str(resume.id) if resume else None,
        storage_used_bytes=used,
        storage_limit_bytes=settings.interview_user_quota_bytes,
        recording_count=count,
        server_used_bytes=server_used,
        server_limit_bytes=(settings.interview_server_quota_bytes if is_owner else None),
    )


@router.post("/interviews", response_model=InterviewStartOut, status_code=status.HTTP_201_CREATED)
async def create_interview(
    payload: InterviewCreateIn, user: CurrentUser, session: SessionDep
) -> InterviewStartOut:
    try:
        row, turn, audio = await service.start_session(
            session, user, payload.stage, job_description=payload.job_description
        )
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
    rows = list(
        await session.scalars(
            select(InterviewSession)
            .where(InterviewSession.user_id == user.id)
            .order_by(InterviewSession.created_at.desc())
            .limit(limit)
        )
    )
    session_ids = [row.id for row in rows]
    recordings: dict[uuid.UUID, InterviewRecording] = {}
    if session_ids:
        rec_rows = await session.scalars(
            select(InterviewRecording).where(
                InterviewRecording.session_id.in_(session_ids),
                InterviewRecording.status == "ready",
            )
        )
        recordings = {rec.session_id: rec for rec in rec_rows}
    return [
        InterviewSummaryOut(
            id=str(row.id),
            target_language=row.target_language,
            stage=row.stage,
            stage_key=service.stage_key(row.stage),
            status=row.status,
            score=row.score,
            turns=row.turn_count,
            has_recording=row.id in recordings,
            recording_size_bytes=(recordings[row.id].size_bytes if row.id in recordings else None),
            started_at=row.started_at,
            ended_at=row.ended_at,
            duration_ms=row.duration_ms,
            xp_awarded=row.xp_awarded,
        )
        for row in rows
    ]


@router.get("/interviews/recordings", response_model=list[InterviewRecordingItemOut])
async def list_interview_recordings(
    user: CurrentUser, session: SessionDep, limit: int = 100
) -> list[InterviewRecordingItemOut]:
    limit = max(1, min(limit, 200))
    rows = await session.execute(
        select(InterviewRecording, InterviewSession)
        .join(InterviewSession, InterviewSession.id == InterviewRecording.session_id)
        .where(
            InterviewRecording.user_id == user.id,
            InterviewRecording.status == "ready",
        )
        .order_by(InterviewRecording.created_at.desc())
        .limit(limit)
    )
    return [
        InterviewRecordingItemOut(
            id=str(rec.id),
            session_id=str(session_row.id),
            target_language=session_row.target_language,
            stage=session_row.stage,
            stage_key=service.stage_key(session_row.stage),
            session_status=session_row.status,
            score=session_row.score,
            content_type=rec.content_type,
            size_bytes=rec.size_bytes,
            duration_ms=rec.duration_ms,
            width=rec.width,
            height=rec.height,
            created_at=rec.created_at,
            started_at=session_row.started_at,
            ended_at=session_row.ended_at,
        )
        for rec, session_row in rows.all()
    ]


@router.post("/interviews/recordings/cleanup", response_model=InterviewCleanupOut)
async def cleanup_interview_recordings(
    user: CurrentUser, session: SessionDep
) -> InterviewCleanupOut:
    if user.role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o owner pode limpar as gravações do servidor.",
        )
    result = await rec_service.cleanup(session)
    return InterviewCleanupOut(**result)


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


@router.post("/interviews/{interview_id}/turn/stream")
async def interview_turn_stream(
    interview_id: uuid.UUID,
    payload: InterviewTurnIn,
    user: CurrentUser,
    session: SessionDep,
) -> StreamingResponse:
    """Resposta do turno em SSE: texto primeiro, depois o áudio por frases.

    O turno (e, se for o caso, o relatório/XP) é processado e gravado antes de
    abrir o stream. Os eventos `audio` chegam conforme cada frase é sintetizada
    pelo TTS (com cache por frase), então a primeira fala começa antes de a
    última ficar pronta. Eventos: `turn`, `audio` e `done`.
    """
    row = await _get_session(session, user, interview_id)
    try:
        prepared = await service.prepare_answer(
            session, user, row, payload.text, payload.duration_ms
        )
    except InterviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    session_out = await _interview_out(session, row)
    turn_payload: dict[str, Any] = {
        "ok": True,
        "transcript": prepared.transcript,
        "matched": prepared.matched,
        "action": prepared.action,
        "reply": _turn_out(prepared.turn).model_dump(mode="json"),
        "session": session_out.model_dump(mode="json"),
    }
    spoken = prepared.spoken_text
    language = row.target_language

    async def events() -> Any:
        def frame(event: str, data: dict[str, Any]) -> str:
            return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

        yield frame("turn", turn_payload)
        chunks = service.split_sentences(spoken)
        any_audio = False
        for index, chunk in enumerate(chunks):
            audio = await service.synthesize_line(session, user, chunk, language)
            if audio and audio.get("audio_base64"):
                any_audio = True
                yield frame(
                    "audio",
                    {
                        "index": index,
                        "total": len(chunks),
                        "audio_base64": audio["audio_base64"],
                        "content_type": audio.get("content_type") or "audio/mpeg",
                    },
                )
        yield frame("done", {"tts_ok": any_audio, "chunks": len(chunks)})

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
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
    await _delete_interview_rows(session, row)
    await session.commit()


# ── Gravação em vídeo (upload em partes, cota e streaming) ──────────────────


async def _get_recording(session: AsyncSession, row: InterviewSession) -> InterviewRecording:
    rec = await _session_recording(session, row.id)
    if rec is None:
        raise HTTPException(status_code=404, detail="Gravação não encontrada.")
    return rec


@router.post(
    "/interviews/{interview_id}/recording",
    response_model=InterviewRecordingCreatedOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_recording(
    interview_id: uuid.UUID,
    payload: InterviewRecordingCreateIn,
    user: CurrentUser,
    session: SessionDep,
) -> InterviewRecordingCreatedOut:
    row = await _get_session(session, user, interview_id)
    try:
        rec = await rec_service.create_upload(
            session,
            user,
            row,
            content_type=payload.content_type,
            size_bytes=payload.size_bytes,
            duration_ms=payload.duration_ms,
            width=payload.width,
            height=payload.height,
        )
    except rec_service.RecordingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return InterviewRecordingCreatedOut(
        **_recording_dict(rec),
        chunk_size=settings.interview_chunk_size_bytes,
        uploaded_bytes=rec.size_bytes,
    )


@router.put(
    "/interviews/{interview_id}/recording/chunk",
    response_model=InterviewRecordingOut,
)
async def upload_recording_chunk(
    interview_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
    offset: int = Query(default=0, ge=0),
) -> InterviewRecordingOut:
    row = await _get_session(session, user, interview_id)
    rec = await _get_recording(session, row)
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > settings.interview_chunk_size_bytes:
        raise HTTPException(status_code=413, detail="Parte grande demais.")
    data = await request.body()
    try:
        updated = await rec_service.append_chunk(session, rec, offset, data)
    except rec_service.RecordingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _recording_out(updated)


@router.post(
    "/interviews/{interview_id}/recording/complete",
    response_model=InterviewRecordingOut,
)
async def complete_recording(
    interview_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
    payload: InterviewRecordingCompleteIn | None = None,
) -> InterviewRecordingOut:
    row = await _get_session(session, user, interview_id)
    rec = await _get_recording(session, row)
    try:
        done = await rec_service.complete_upload(
            session, rec, payload.expected_bytes if payload else None
        )
    except rec_service.RecordingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return _recording_out(done)


@router.get("/interviews/{interview_id}/recording")
async def stream_recording(
    interview_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    session: SessionDep,
) -> Response:
    row = await _get_session(session, user, interview_id)
    rec = await _get_recording(session, row)
    if rec.status != "ready":
        raise HTTPException(status_code=404, detail="Gravação ainda não está pronta.")
    path = rec_service.resolve_stored(rec)
    if path is None:
        raise HTTPException(status_code=404, detail="Arquivo da gravação não encontrado.")
    size = path.stat().st_size
    try:
        byte_range = rec_service.parse_range(request.headers.get("range"), size)
    except rec_service.RecordingError as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message},
            headers={"Content-Range": f"bytes */{size}"},
        )
    headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
        "Content-Disposition": f'inline; filename="entrevista-{row.id}.mp4"',
    }
    if byte_range is None:
        headers["Content-Length"] = str(size)
        return StreamingResponse(
            rec_service.iter_file(path, 0, size - 1),
            media_type=rec.content_type,
            headers=headers,
        )
    start, end = byte_range
    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    headers["Content-Length"] = str(end - start + 1)
    return StreamingResponse(
        rec_service.iter_file(path, start, end),
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        media_type=rec.content_type,
        headers=headers,
    )


@router.delete("/interviews/{interview_id}/recording", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recording(interview_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> None:
    """Apagar a gravação apaga a entrevista inteira (relatório e conversa)."""
    row = await _get_session(session, user, interview_id)
    await _delete_interview_rows(session, row)
    await session.commit()
