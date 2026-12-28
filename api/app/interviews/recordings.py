"""Gravações em vídeo das entrevistas: upload em partes, cota e arquivo final.

O navegador grava a chamada (câmera + microfone + voz da IA mixada) e envia o
arquivo em partes sequenciais. O arquivo final fica no volume da API
(`data/storage/interviews/recordings/{user}/{session}/{recording}.webm`) e os
metadados no MySQL. O streaming é autenticado e aceita `Range`.
"""

from __future__ import annotations

import contextlib
import hashlib
import shutil
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..models import InterviewRecording, InterviewSession, User
from ..models.base import utcnow

ALLOWED_TYPES: dict[str, str] = {"video/webm": "webm", "video/mp4": "mp4"}
CHUNK_READ_BYTES = 64 * 1024


class RecordingError(ValueError):
    """Erro de regra da gravação, com status HTTP e mensagem para a UI."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def storage_root() -> Path:
    root = (Path(settings.interview_storage_dir) / "recordings").resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def session_dir(user_id: uuid.UUID, session_id: uuid.UUID) -> Path:
    return storage_root() / str(user_id) / str(session_id)


def part_path(rec: InterviewRecording) -> Path:
    return session_dir(rec.user_id, rec.session_id) / f"{rec.id}.part"


def final_path(rec: InterviewRecording) -> Path:
    extension = ALLOWED_TYPES.get(rec.content_type, "webm")
    return session_dir(rec.user_id, rec.session_id) / f"{rec.id}.{extension}"


def resolve_stored(rec: InterviewRecording) -> Path | None:
    """Resolve o caminho guardado no banco sem sair da raiz de armazenamento."""
    if not rec.storage_path:
        return None
    root = storage_root()
    candidate = (root / rec.storage_path).resolve()
    if root not in candidate.parents or not candidate.is_file():
        return None
    return candidate


def remove_session_files(user_id: uuid.UUID, session_id: uuid.UUID) -> None:
    shutil.rmtree(session_dir(user_id, session_id), ignore_errors=True)


def remove_user_files(user_id: uuid.UUID) -> None:
    shutil.rmtree(storage_root() / str(user_id), ignore_errors=True)


def normalize_content_type(raw: str | None) -> str:
    base = (raw or "").split(";", 1)[0].strip().lower()
    if not base:
        return "video/webm"
    if base not in ALLOWED_TYPES:
        raise RecordingError("Formato de vídeo não suportado (use WebM ou MP4).", 422)
    return base


async def user_usage(
    session: AsyncSession, user_id: uuid.UUID, *, exclude_id: uuid.UUID | None = None
) -> int:
    query = select(func.coalesce(func.sum(InterviewRecording.size_bytes), 0)).where(
        InterviewRecording.user_id == user_id,
        InterviewRecording.status != "failed",
    )
    if exclude_id is not None:
        query = query.where(InterviewRecording.id != exclude_id)
    value = await session.scalar(query)
    return int(value or 0)


async def server_usage(session: AsyncSession, *, exclude_id: uuid.UUID | None = None) -> int:
    query = select(func.coalesce(func.sum(InterviewRecording.size_bytes), 0)).where(
        InterviewRecording.status != "failed"
    )
    if exclude_id is not None:
        query = query.where(InterviewRecording.id != exclude_id)
    value = await session.scalar(query)
    return int(value or 0)


def _quota_message(limit: int, *, server: bool) -> str:
    if server:
        return "O armazenamento de vídeos do servidor está cheio."
    return "Sua cota de vídeos foi atingida. Apague uma gravação antiga para liberar espaço."


async def check_quota(
    session: AsyncSession,
    user_id: uuid.UUID,
    extra_bytes: int,
    *,
    exclude_id: uuid.UUID | None = None,
) -> None:
    user_total = await user_usage(session, user_id, exclude_id=exclude_id)
    if user_total + extra_bytes > settings.interview_user_quota_bytes:
        raise RecordingError(_quota_message(settings.interview_user_quota_bytes, server=False), 413)
    server_total = await server_usage(session, exclude_id=exclude_id)
    if server_total + extra_bytes > settings.interview_server_quota_bytes:
        raise RecordingError(
            _quota_message(settings.interview_server_quota_bytes, server=True), 413
        )


async def user_recording_count(session: AsyncSession, user_id: uuid.UUID) -> int:
    value = await session.scalar(
        select(func.count())
        .select_from(InterviewRecording)
        .where(
            InterviewRecording.user_id == user_id,
            InterviewRecording.status == "ready",
        )
    )
    return int(value or 0)


def _reset_files(rec: InterviewRecording) -> int:
    freed = 0
    for path in (part_path(rec), final_path(rec)):
        with contextlib.suppress(OSError):
            if path.is_file():
                freed += path.stat().st_size
            path.unlink(missing_ok=True)
    return freed


async def _fail_upload(
    session: AsyncSession, rec: InterviewRecording, message: str, status_code: int
) -> RecordingError:
    _reset_files(rec)
    rec.size_bytes = 0
    rec.storage_path = ""
    rec.sha256 = None
    rec.status = "failed"
    await session.commit()
    return RecordingError(message, status_code)


async def create_upload(
    session: AsyncSession,
    user: User,
    interview: InterviewSession,
    *,
    content_type: str | None,
    size_bytes: int,
    duration_ms: int | None,
    width: int | None,
    height: int | None,
) -> InterviewRecording:
    if interview.status == "abandoned":
        raise RecordingError("Não é possível gravar uma entrevista abandonada.", 409)
    mime = normalize_content_type(content_type)
    existing = await session.scalar(
        select(InterviewRecording).where(InterviewRecording.session_id == interview.id)
    )
    if existing is not None and existing.status == "ready":
        raise RecordingError("Esta entrevista já tem um vídeo salvo.", 409)
    await check_quota(
        session,
        user.id,
        size_bytes,
        exclude_id=existing.id if existing is not None else None,
    )
    if existing is not None:
        rec = existing
        _reset_files(rec)
        rec.status = "uploading"
        rec.content_type = mime
        rec.size_bytes = 0
        rec.storage_path = ""
        rec.sha256 = None
        rec.duration_ms = duration_ms
        rec.width = width
        rec.height = height
    else:
        rec = InterviewRecording(
            session_id=interview.id,
            user_id=user.id,
            status="uploading",
            content_type=mime,
            size_bytes=0,
            duration_ms=duration_ms,
            width=width,
            height=height,
        )
        session.add(rec)
        await session.flush()
    directory = session_dir(user.id, interview.id)
    directory.mkdir(parents=True, exist_ok=True)
    part_path(rec).touch()
    await session.commit()
    return rec


async def append_chunk(
    session: AsyncSession, rec: InterviewRecording, offset: int, data: bytes
) -> InterviewRecording:
    if rec.status == "failed":
        raise RecordingError("O envio falhou; inicie a gravação de novo.", 409)
    if rec.status != "uploading":
        raise RecordingError("O envio desta gravação já foi concluído.", 409)
    if offset != rec.size_bytes:
        raise RecordingError(
            f"Parte fora de ordem (esperado {rec.size_bytes}, recebido {offset}).", 409
        )
    if not data:
        raise RecordingError("Parte vazia.", 422)
    if len(data) > settings.interview_chunk_size_bytes:
        raise RecordingError("Parte grande demais.", 413)
    new_size = offset + len(data)
    user_others = await user_usage(session, rec.user_id, exclude_id=rec.id)
    if user_others + new_size > settings.interview_user_quota_bytes:
        raise await _fail_upload(
            session,
            rec,
            _quota_message(settings.interview_user_quota_bytes, server=False),
            413,
        )
    server_others = await server_usage(session, exclude_id=rec.id)
    if server_others + new_size > settings.interview_server_quota_bytes:
        raise await _fail_upload(
            session,
            rec,
            _quota_message(settings.interview_server_quota_bytes, server=True),
            413,
        )
    path = part_path(rec)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() and offset > 0:
        raise RecordingError("Arquivo parcial ausente; reinicie o envio.", 409)
    with path.open("r+b" if path.exists() else "w+b") as handle:
        handle.seek(offset)
        handle.write(data)
    rec.size_bytes = new_size
    await session.commit()
    return rec


async def complete_upload(
    session: AsyncSession, rec: InterviewRecording, expected_bytes: int | None
) -> InterviewRecording:
    if rec.status == "ready":
        return rec
    if rec.status != "uploading":
        raise RecordingError("Nenhum envio em andamento.", 409)
    if rec.size_bytes <= 0:
        raise RecordingError("Nenhum dado foi enviado.", 422)
    if expected_bytes is not None and expected_bytes != rec.size_bytes:
        raise RecordingError("O tamanho enviado não confere com o recebido.", 422)
    source = part_path(rec)
    if not source.is_file():
        raise RecordingError("Arquivo parcial ausente; reinicie o envio.", 409)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    destination = final_path(rec)
    destination.parent.mkdir(parents=True, exist_ok=True)
    source.replace(destination)
    rec.storage_path = str(destination.relative_to(storage_root()))
    rec.sha256 = digest
    rec.status = "ready"
    await session.commit()
    return rec


def parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    """Interpreta um único `Range: bytes=...` e devolve (início, fim) inclusivo."""
    if not header:
        return None
    value = header.strip()
    if not value.lower().startswith("bytes="):
        raise RecordingError("Range inválido.", 416)
    spec = value[6:].split(",", 1)[0].strip()
    if "-" not in spec or size <= 0:
        raise RecordingError("Range inválido.", 416)
    start_text, end_text = spec.split("-", 1)
    try:
        if start_text == "":
            suffix = int(end_text)
            if suffix <= 0:
                raise ValueError
            start = max(0, size - suffix)
            end = size - 1
        else:
            start = int(start_text)
            end = int(end_text) if end_text else size - 1
    except ValueError as exc:
        raise RecordingError("Range inválido.", 416) from exc
    if start < 0 or start >= size:
        raise RecordingError("Range fora do arquivo.", 416)
    end = min(end, size - 1)
    if end < start:
        raise RecordingError("Range inválido.", 416)
    return start, end


def iter_file(
    path: Path, start: int, end: int, chunk_size: int = CHUNK_READ_BYTES
) -> Iterator[bytes]:
    with path.open("rb") as handle:
        handle.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            chunk = handle.read(min(chunk_size, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


async def cleanup(
    session: AsyncSession,
    *,
    now: datetime | None = None,
    stale_hours: int | None = None,
    orphan_hours: int | None = None,
) -> dict[str, int]:
    """Limpeza determinística: envios parados, registros quebrados e arquivos órfãos.

    - `uploading` parado além de `interview_upload_stale_hours` vira `failed` e
      perde os parciais;
    - `ready` cujo arquivo sumiu do disco vira `failed` (não anuncia vídeo que
      não pode ser entregue) e zera o tamanho;
    - qualquer arquivo na raiz de gravações que não pertença a uma gravação
      `ready` nem a um envio `uploading` ativo, e seja mais velho que
      `interview_orphan_file_hours`, é apagado; diretórios vazios saem junto.
    """
    reference = now or utcnow()
    stale_cutoff = reference - timedelta(
        hours=stale_hours if stale_hours is not None else settings.interview_upload_stale_hours
    )
    orphan_cutoff = reference - timedelta(
        hours=orphan_hours if orphan_hours is not None else settings.interview_orphan_file_hours
    )
    stale_uploads = 0
    broken_recordings = 0
    freed_bytes = 0

    stale = list(
        await session.scalars(
            select(InterviewRecording).where(
                InterviewRecording.status == "uploading",
                InterviewRecording.updated_at < stale_cutoff,
            )
        )
    )
    for rec in stale:
        freed_bytes += _reset_files(rec)
        rec.size_bytes = 0
        rec.storage_path = ""
        rec.sha256 = None
        rec.status = "failed"
        stale_uploads += 1

    ready = list(
        await session.scalars(
            select(InterviewRecording).where(InterviewRecording.status == "ready")
        )
    )
    keep: set[Path] = set()
    for rec in ready:
        stored = resolve_stored(rec)
        if stored is None:
            rec.status = "failed"
            rec.size_bytes = 0
            rec.storage_path = ""
            rec.sha256 = None
            broken_recordings += 1
            continue
        keep.add(stored)

    active = list(
        await session.scalars(
            select(InterviewRecording).where(InterviewRecording.status == "uploading")
        )
    )
    for rec in active:
        keep.add(part_path(rec).resolve())
        keep.add(final_path(rec).resolve())

    # Registros failed não têm arquivo válido; garante que nada sobrou.
    failed = list(
        await session.scalars(
            select(InterviewRecording).where(InterviewRecording.status == "failed")
        )
    )
    for rec in failed:
        freed_bytes += _reset_files(rec)

    await session.commit()

    orphan_files = 0
    root = storage_root()
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        resolved = path.resolve()
        if resolved in keep:
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        modified = datetime.fromtimestamp(stat.st_mtime, UTC).replace(tzinfo=None)
        if modified > orphan_cutoff:
            continue
        with contextlib.suppress(OSError):
            path.unlink()
            orphan_files += 1
            freed_bytes += stat.st_size

    directories = sorted(
        (path for path in root.rglob("*") if path.is_dir()),
        key=lambda path: len(path.parts),
        reverse=True,
    )
    for directory in directories:
        with contextlib.suppress(OSError):
            directory.rmdir()

    return {
        "stale_uploads": stale_uploads,
        "orphan_files": orphan_files,
        "broken_recordings": broken_recordings,
        "freed_bytes": freed_bytes,
    }
