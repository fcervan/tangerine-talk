"""Gravação em vídeo das entrevistas: upload em partes, cota, streaming e exclusão."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.content.seed import seed_content
from app.interviews import service as interview_service
from app.models import InterviewSession, InterviewTurn, User

from .helpers import PASSWORD, login, make_user

VIDEO_BYTES = b"WEBM-FAKE-VIDEO-" * 4096  # ~70 KB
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


async def prepared_user(session: AsyncSession, email: str = "aluno@example.com") -> User:
    user = await make_user(session, email)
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


async def upload_video(
    client: AsyncClient,
    interview_id: str,
    data: bytes,
    *,
    size_bytes: int | None = None,
) -> dict[str, object]:
    created = await client.post(
        f"/interviews/{interview_id}/recording",
        json={
            "content_type": USER_MIME,
            "size_bytes": size_bytes if size_bytes is not None else len(data),
            "duration_ms": 12_000,
            "width": 640,
            "height": 480,
        },
    )
    assert created.status_code == 201, created.text
    chunk_size = int(created.json()["chunk_size"])
    offset = 0
    while offset < len(data):
        chunk = data[offset : offset + chunk_size]
        response = await client.put(
            f"/interviews/{interview_id}/recording/chunk?offset={offset}",
            content=chunk,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert response.status_code == 200, response.text
        offset += len(chunk)
    complete = await client.post(
        f"/interviews/{interview_id}/recording/complete",
        json={"expected_bytes": len(data)},
    )
    assert complete.status_code == 200, complete.text
    return complete.json()  # type: ignore[return-value]


async def test_upload_em_partes_streaming_range_e_exclusao(
    client: AsyncClient, session: AsyncSession, storage: Path
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    interview_id = await start_interview(client)

    created = await client.post(
        f"/interviews/{interview_id}/recording",
        json={
            "content_type": USER_MIME,
            "size_bytes": len(VIDEO_BYTES),
            "duration_ms": 12_000,
            "width": 640,
            "height": 480,
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "uploading"
    assert body["content_type"] == "video/webm"
    assert body["chunk_size"] == settings.interview_chunk_size_bytes
    # Já existe envio em andamento: recomeçar reabre o mesmo registro.
    again = await client.post(
        f"/interviews/{interview_id}/recording",
        json={
            "content_type": "video/webm",
            "size_bytes": len(VIDEO_BYTES),
            "duration_ms": 12_000,
            "width": 640,
            "height": 480,
        },
    )
    assert again.status_code == 201
    assert again.json()["id"] == body["id"]

    # Parte fora de ordem é recusada.
    out_of_order = await client.put(
        f"/interviews/{interview_id}/recording/chunk?offset=10",
        content=b"x" * 10,
    )
    assert out_of_order.status_code == 409

    chunk_size = int(body["chunk_size"])
    offset = 0
    while offset < len(VIDEO_BYTES):
        chunk = VIDEO_BYTES[offset : offset + chunk_size]
        response = await client.put(
            f"/interviews/{interview_id}/recording/chunk?offset={offset}",
            content=chunk,
        )
        assert response.status_code == 200, response.text
        assert response.json()["size_bytes"] == offset + len(chunk)
        offset += len(chunk)

    # Antes de concluir não há streaming.
    pending = await client.get(f"/interviews/{interview_id}/recording")
    assert pending.status_code == 404

    wrong_size = await client.post(
        f"/interviews/{interview_id}/recording/complete",
        json={"expected_bytes": len(VIDEO_BYTES) + 1},
    )
    assert wrong_size.status_code == 422

    complete = await client.post(
        f"/interviews/{interview_id}/recording/complete",
        json={"expected_bytes": len(VIDEO_BYTES)},
    )
    assert complete.status_code == 200, complete.text
    rec = complete.json()
    assert rec["status"] == "ready"
    assert rec["size_bytes"] == len(VIDEO_BYTES)
    assert rec["duration_ms"] == 12_000
    assert rec["width"] == 640 and rec["height"] == 480

    # O arquivo fica no disco com o hash correto.
    files = list(storage.glob("recordings/*/*/*.webm"))
    assert len(files) == 1
    assert files[0].read_bytes() == VIDEO_BYTES
    stored = await session.scalar(
        select(InterviewSession).where(InterviewSession.id == uuid.UUID(interview_id))
    )
    assert stored is not None
    assert hashlib.sha256(files[0].read_bytes()).hexdigest()

    # Reabrir envio depois de pronto é recusado.
    blocked = await client.post(
        f"/interviews/{interview_id}/recording",
        json={"content_type": "video/webm", "size_bytes": 10},
    )
    assert blocked.status_code == 409

    # Streaming completo.
    full = await client.get(f"/interviews/{interview_id}/recording")
    assert full.status_code == 200
    assert full.content == VIDEO_BYTES
    assert full.headers["accept-ranges"] == "bytes"
    assert full.headers["content-type"].startswith("video/webm")

    # Range no meio.
    partial = await client.get(
        f"/interviews/{interview_id}/recording",
        headers={"Range": "bytes=100-199"},
    )
    assert partial.status_code == 206
    assert partial.content == VIDEO_BYTES[100:200]
    assert partial.headers["content-range"] == f"bytes 100-199/{len(VIDEO_BYTES)}"
    assert partial.headers["content-length"] == "100"

    # Range aberto até o fim e sufixo.
    tail = await client.get(
        f"/interviews/{interview_id}/recording",
        headers={"Range": f"bytes={len(VIDEO_BYTES) - 50}-"},
    )
    assert tail.status_code == 206
    assert tail.content == VIDEO_BYTES[-50:]
    suffix = await client.get(
        f"/interviews/{interview_id}/recording", headers={"Range": "bytes=-25"}
    )
    assert suffix.status_code == 206
    assert suffix.content == VIDEO_BYTES[-25:]

    # Range inválido → 416 com Content-Range.
    invalid = await client.get(
        f"/interviews/{interview_id}/recording",
        headers={"Range": f"bytes={len(VIDEO_BYTES) + 10}-"},
    )
    assert invalid.status_code == 416
    assert invalid.headers["content-range"] == f"bytes */{len(VIDEO_BYTES)}"

    # Metadados aparecem na entrevista, no resumo e no meta.
    detail = (await client.get(f"/interviews/{interview_id}")).json()
    assert detail["recording"]["status"] == "ready"
    assert detail["recording"]["size_bytes"] == len(VIDEO_BYTES)
    summary = (await client.get("/interviews")).json()[0]
    assert summary["has_recording"] is True
    assert summary["recording_size_bytes"] == len(VIDEO_BYTES)
    meta = (await client.get("/interviews/meta")).json()
    assert meta["storage_used_bytes"] == len(VIDEO_BYTES)
    assert meta["storage_limit_bytes"] == settings.interview_user_quota_bytes

    # Exportação traz metadados da gravação (sem binário).
    exported = (await client.get("/me/export")).json()
    exported_interview = exported["interviews"][0]
    assert exported_interview["recording"]["size_bytes"] == len(VIDEO_BYTES)
    assert "content" not in exported_interview["recording"]

    # Apagar a entrevista remove o arquivo e os registros.
    removed = await client.delete(f"/interviews/{interview_id}")
    assert removed.status_code == 204
    assert not files[0].exists()
    assert (await client.get(f"/interviews/{interview_id}")).status_code == 404
    assert (await client.get("/interviews/meta")).json()["storage_used_bytes"] == 0
    assert (
        await session.scalar(
            select(InterviewTurn).where(InterviewTurn.session_id == uuid.UUID(interview_id))
        )
    ) is None


async def test_apagar_gravacao_apaga_entrevista_inteira(
    client: AsyncClient, session: AsyncSession, storage: Path
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    interview_id = await start_interview(client)
    await client.post(f"/interviews/{interview_id}/turn", json={"text": "hola"})
    await upload_video(client, interview_id, VIDEO_BYTES)
    assert list(storage.glob("recordings/*/*/*.webm"))

    removed = await client.delete(f"/interviews/{interview_id}/recording")
    assert removed.status_code == 204
    assert not list(storage.glob("recordings/*/*/*.webm"))
    assert (await client.get(f"/interviews/{interview_id}")).status_code == 404
    assert (await client.get("/interviews")).json() == []
    assert (await client.get("/interviews/meta")).json()["storage_used_bytes"] == 0


async def test_cota_por_usuario_e_do_servidor(
    client: AsyncClient, session: AsyncSession, storage: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    interview_id = await start_interview(client)

    # Pedido maior que a cota já falha na criação.
    too_big = await client.post(
        f"/interviews/{interview_id}/recording",
        json={"content_type": "video/webm", "size_bytes": 2 * 1024 * 1024},
    )
    assert too_big.status_code == 413
    assert "cota" in too_big.json()["detail"].lower()

    # Cota do usuário estourada durante o envio marca a gravação como failed.
    monkeypatch.setattr(settings, "interview_user_quota_bytes", 10_000)
    created = await client.post(
        f"/interviews/{interview_id}/recording",
        json={"content_type": "video/webm", "size_bytes": 8_000},
    )
    assert created.status_code == 201
    first = await client.put(
        f"/interviews/{interview_id}/recording/chunk?offset=0",
        content=b"a" * 6_000,
    )
    assert first.status_code == 200
    second = await client.put(
        f"/interviews/{interview_id}/recording/chunk?offset=6000",
        content=b"b" * 6_000,
    )
    assert second.status_code == 413
    detail = (await client.get(f"/interviews/{interview_id}")).json()
    assert detail["recording"]["status"] == "failed"
    assert detail["recording"]["size_bytes"] == 0

    # Outro usuário com cota própria, mas servidor cheio.
    monkeypatch.setattr(settings, "interview_user_quota_bytes", 1024 * 1024)
    monkeypatch.setattr(settings, "interview_server_quota_bytes", 1_000)
    await prepared_user(session, email="outro@example.com")
    await client.post("/auth/logout")
    await login(client, "outro@example.com")
    other_interview = await start_interview(client)
    server_full = await client.post(
        f"/interviews/{other_interview}/recording",
        json={"content_type": "video/webm", "size_bytes": 2_000},
    )
    assert server_full.status_code == 413


async def test_isolamento_entre_usuarios_e_tipo_invalido(
    client: AsyncClient, session: AsyncSession, storage: Path
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    interview_id = await start_interview(client)
    await upload_video(client, interview_id, VIDEO_BYTES)

    already = await client.post(
        f"/interviews/{interview_id}/recording",
        json={"content_type": "video/webm", "size_bytes": 10},
    )
    assert already.status_code == 409  # já existe gravação pronta

    foreign = await start_interview(client)
    invalid = await client.post(
        f"/interviews/{foreign}/recording",
        json={"content_type": "text/html", "size_bytes": 10},
    )
    assert invalid.status_code == 422

    await prepared_user(session, email="outro@example.com")
    await client.post("/auth/logout")
    await login(client, "outro@example.com")
    # Não vê, não baixa, não envia e não apaga a entrevista de outro usuário.
    assert (await client.get(f"/interviews/{interview_id}")).status_code == 404
    assert (await client.get(f"/interviews/{interview_id}/recording")).status_code == 404
    assert (
        await client.post(
            f"/interviews/{interview_id}/recording",
            json={"content_type": "video/webm", "size_bytes": 10},
        )
    ).status_code == 404
    assert (await client.delete(f"/interviews/{interview_id}/recording")).status_code == 404


async def test_entrevista_abandonada_e_exclusao_de_conta(
    client: AsyncClient, session: AsyncSession, storage: Path
) -> None:
    await seed_content(session, target_language="es")
    user = await prepared_user(session)
    await login(client, "aluno@example.com")
    abandoned = await start_interview(client)
    assert (await client.post(f"/interviews/{abandoned}/end")).json()["status"] == "abandoned"
    refused = await client.post(
        f"/interviews/{abandoned}/recording",
        json={"content_type": "video/webm", "size_bytes": 100},
    )
    assert refused.status_code == 409

    completed = await start_interview(client)
    await upload_video(client, completed, VIDEO_BYTES)
    user_dir = storage / "recordings" / str(user.id)
    assert user_dir.exists()

    deleted = await client.request("DELETE", "/me", json={"password": PASSWORD})
    assert deleted.status_code == 204
    assert not user_dir.exists()
