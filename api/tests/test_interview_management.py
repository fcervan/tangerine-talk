"""Painel de vídeos das entrevistas, cotas detalhadas e limpeza de arquivos."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.content.seed import seed_content
from app.interviews import cleanup as interview_cleanup
from app.interviews import service as interview_service
from app.models import InterviewRecording, User
from app.models.base import utcnow

from .helpers import login, make_user

VIDEO_BYTES = b"WEBM-FAKE-VIDEO-" * 2048  # ~35 KB
USER_MIME = "video/webm;codecs=vp9,opus"


@pytest.fixture(autouse=True)
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "interviews"
    monkeypatch.setattr(settings, "interview_storage_dir", str(root))
    monkeypatch.setattr(settings, "interview_user_quota_bytes", 1024 * 1024)
    monkeypatch.setattr(settings, "interview_server_quota_bytes", 10 * 1024 * 1024)
    monkeypatch.setattr(settings, "interview_chunk_size_bytes", 20_000)

    async def _fake_synthesize(
        session: AsyncSession, user: User, text: str, language: str
    ) -> dict[str, object] | None:
        return None

    monkeypatch.setattr(interview_service, "synthesize_line", _fake_synthesize)
    return root


async def prepared_user(
    session: AsyncSession, email: str = "aluno@example.com", role: str = "member"
) -> User:
    user = await make_user(session, email, role=role)
    user.ui_language = "pt-BR"
    user.target_language = "es"
    user.study_languages = ["es"]
    user.onboarding_completed = True
    await session.commit()
    return user


async def start_interview(client: AsyncClient, stage: int = 0) -> str:
    response = await client.post("/interviews", json={"stage": stage})
    assert response.status_code == 201, response.text
    return str(response.json()["session"]["id"])


async def upload_video(client: AsyncClient, interview_id: str) -> dict[str, object]:
    created = await client.post(
        f"/interviews/{interview_id}/recording",
        json={
            "content_type": USER_MIME,
            "size_bytes": len(VIDEO_BYTES),
            "duration_ms": 60_000,
            "width": 640,
            "height": 480,
        },
    )
    assert created.status_code == 201, created.text
    chunk_size = int(created.json()["chunk_size"])
    offset = 0
    while offset < len(VIDEO_BYTES):
        chunk = VIDEO_BYTES[offset : offset + chunk_size]
        response = await client.put(
            f"/interviews/{interview_id}/recording/chunk?offset={offset}",
            content=chunk,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert response.status_code == 200, response.text
        offset += len(chunk)
    done = await client.post(
        f"/interviews/{interview_id}/recording/complete",
        json={"expected_bytes": len(VIDEO_BYTES)},
    )
    assert done.status_code == 200, done.text
    return done.json()  # type: ignore[return-value]


async def test_painel_lista_gravacoes_com_metadados_e_isolamento(
    client: AsyncClient, session: AsyncSession, storage: Path
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    completed = await start_interview(client)
    await client.post(f"/interviews/{completed}/turn", json={"text": "hola"})
    await upload_video(client, completed)

    # Envio inacabado e falho não aparecem no painel de vídeos.
    uploading = await start_interview(client)
    created = await client.post(
        f"/interviews/{uploading}/recording",
        json={"content_type": "video/webm", "size_bytes": 1_000},
    )
    assert created.status_code == 201
    failed = await start_interview(client)
    too_big = await client.post(
        f"/interviews/{failed}/recording",
        json={"content_type": "text/html", "size_bytes": 1_000},
    )
    assert too_big.status_code == 422

    items = (await client.get("/interviews/recordings")).json()
    assert len(items) == 1
    item = items[0]
    assert item["session_id"] == completed
    assert item["target_language"] == "es"
    assert item["stage"] == 0
    assert item["stage_key"]
    assert item["session_status"] == "active"
    assert item["size_bytes"] == len(VIDEO_BYTES)
    assert item["duration_ms"] == 60_000
    assert item["width"] == 640 and item["height"] == 480
    assert item["content_type"] == "video/webm"

    meta = (await client.get("/interviews/meta")).json()
    assert meta["recording_count"] == 1
    assert meta["storage_used_bytes"] == len(VIDEO_BYTES)
    assert meta["storage_limit_bytes"] == settings.interview_user_quota_bytes
    # Membro comum não vê o uso do servidor; o owner vê.
    assert meta["server_used_bytes"] is None
    assert meta["server_limit_bytes"] is None

    # Outro usuário não vê a gravação de quem já tinha.
    await prepared_user(session, email="outro@example.com")
    await client.post("/auth/logout")
    await login(client, "outro@example.com")
    assert (await client.get("/interviews/recordings")).json() == []
    meta_other = (await client.get("/interviews/meta")).json()
    assert meta_other["recording_count"] == 0
    assert meta_other["storage_used_bytes"] == 0
    assert (await client.get(f"/interviews/{completed}/recording")).status_code == 404

    # Owner vê o total do servidor, incluindo a gravação do outro usuário.
    await prepared_user(session, email="dono@example.com", role="owner")
    await client.post("/auth/logout")
    await login(client, "dono@example.com")
    meta_owner = (await client.get("/interviews/meta")).json()
    assert meta_owner["server_used_bytes"] == len(VIDEO_BYTES)
    assert meta_owner["server_limit_bytes"] == settings.interview_server_quota_bytes


async def test_limpeza_remove_parciais_orfaos_e_registros_quebrados(
    client: AsyncClient,
    session: AsyncSession,
    storage: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await seed_content(session, target_language="es")
    owner = await prepared_user(session, role="owner")
    await login(client, "aluno@example.com")

    # 1) Gravação pronta normal (deve ficar).
    ready_interview = await start_interview(client)
    await upload_video(client, ready_interview)

    # 2) Gravação pronta cujo arquivo sumiu do disco (vira failed).
    broken_interview = await start_interview(client)
    await upload_video(client, broken_interview)
    broken_file = next(storage.glob(f"recordings/{owner.id}/{broken_interview}/*.webm"))
    broken_file.unlink()

    # 3) Envio parado há 48h (vira failed e perde o parcial).
    stale_interview = await start_interview(client)
    stale = await client.post(
        f"/interviews/{stale_interview}/recording",
        json={"content_type": "video/webm", "size_bytes": 500},
    )
    assert stale.status_code == 201
    part = await client.put(
        f"/interviews/{stale_interview}/recording/chunk?offset=0",
        content=b"x" * 500,
    )
    assert part.status_code == 200
    old = utcnow() - timedelta(hours=48)
    await session.execute(
        update(InterviewRecording)
        .where(InterviewRecording.session_id == uuid.UUID(stale_interview))
        .values(updated_at=old)
    )
    await session.commit()

    # 4) Envio ativo recente (deve ficar).
    active_interview = await start_interview(client)
    active = await client.post(
        f"/interviews/{active_interview}/recording",
        json={"content_type": "video/webm", "size_bytes": 300},
    )
    active_rec_id = active.json()["id"]
    chunk = await client.put(
        f"/interviews/{active_interview}/recording/chunk?offset=0",
        content=b"y" * 300,
    )
    assert chunk.status_code == 200
    active_part = next(
        storage.glob(f"recordings/{owner.id}/{active_interview}/**/{active_rec_id}.part")
    )
    assert active_part.is_file()

    # 5) Arquivo órfão antigo e arquivo desconhecido recente.
    orphan_dir = storage / "recordings" / str(owner.id) / "sessao-sumida"
    orphan_dir.mkdir(parents=True, exist_ok=True)
    orphan = orphan_dir / "orfao.webm"
    orphan.write_bytes(b"lixo" * 100)
    old_ts = (datetime.now(UTC) - timedelta(hours=48)).timestamp()
    os.utime(orphan, (old_ts, old_ts))
    fresh = orphan_dir / "em-transito.webm"
    fresh.write_bytes(b"recente")

    # Membro comum não pode disparar a limpeza do servidor.
    await prepared_user(session, email="membro@example.com")
    await client.post("/auth/logout")
    await login(client, "membro@example.com")
    forbidden = await client.post("/interviews/recordings/cleanup")
    assert forbidden.status_code == 403

    await client.post("/auth/logout")
    await login(client, "aluno@example.com")
    response = await client.post("/interviews/recordings/cleanup")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["stale_uploads"] == 1
    assert result["broken_recordings"] == 1
    assert result["orphan_files"] == 1
    assert result["freed_bytes"] > 0

    # A gravação sã continua disponível e listada.
    items = (await client.get("/interviews/recordings")).json()
    assert [item["session_id"] for item in items] == [ready_interview]
    meta = (await client.get("/interviews/meta")).json()
    assert meta["storage_used_bytes"] == len(VIDEO_BYTES) + 300
    assert meta["recording_count"] == 1

    # Envio ativo continua intacto e pode ser concluído.
    assert active_part.is_file()
    done = await client.post(
        f"/interviews/{active_interview}/recording/complete",
        json={"expected_bytes": 300},
    )
    assert done.status_code == 200
    assert done.json()["status"] == "ready"

    # Parcial do envio parado e arquivo órfão antigo sumiram.
    assert not list(storage.glob(f"recordings/{owner.id}/{stale_interview}/*.part"))
    assert not orphan.exists()
    stale_row = await session.scalar(
        select(InterviewRecording).where(
            InterviewRecording.session_id == uuid.UUID(stale_interview)
        )
    )
    assert stale_row is not None
    assert stale_row.status == "failed"
    assert stale_row.size_bytes == 0
    broken_row = await session.scalar(
        select(InterviewRecording).where(
            InterviewRecording.session_id == uuid.UUID(broken_interview)
        )
    )
    assert broken_row is not None
    assert broken_row.status == "failed"
    assert broken_row.size_bytes == 0

    # O arquivo recente desconhecido é preservado (pode ser upload em curso).
    assert fresh.exists()

    # A limpeza deixa de reportar trabalho depois de rodar de novo.
    second = (await client.post("/interviews/recordings/cleanup")).json()
    assert second == {
        "stale_uploads": 0,
        "orphan_files": 0,
        "broken_recordings": 0,
        "freed_bytes": 0,
    }

    # Worker não sobe no ambiente de teste.
    monkeypatch.setattr(settings, "interview_cleanup_worker_enabled", True)
    assert interview_cleanup.start_worker() is None
