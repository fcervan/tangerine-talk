"""Streaming SSE dos turnos das entrevistas: texto primeiro, áudio por frases."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.seed import seed_content
from app.interviews import service as interview_service
from app.models import User

from .helpers import login, make_user


def _audio_event(text: str) -> dict[str, object]:
    return {
        "audio_base64": base64.b64encode(f"audio:{text}".encode()).decode("ascii"),
        "content_type": "audio/mpeg",
        "provider": "kokoro",
        "model": "kokoro-v1",
    }


@pytest.fixture(autouse=True)
def record_tts(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []

    async def _fake_synthesize(
        session: AsyncSession, user: User, text: str, language: str
    ) -> dict[str, object]:
        seen.append(text)
        return _audio_event(text)

    monkeypatch.setattr(interview_service, "synthesize_line", _fake_synthesize)
    return seen


async def prepared_user(session: AsyncSession) -> User:
    user = await make_user(session, "aluno@example.com")
    user.ui_language = "pt-BR"
    user.target_language = "es"
    user.study_languages = ["es"]
    user.onboarding_completed = True
    await session.commit()
    return user


async def read_sse(response: Any) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    buffer = ""
    async for chunk in response.aiter_text():
        buffer += chunk
        while "\n\n" in buffer:
            frame, buffer = buffer.split("\n\n", 1)
            name = "message"
            data_lines: list[str] = []
            for line in frame.split("\n"):
                if line.startswith("event:"):
                    name = line[len("event:") :].strip()
                elif line.startswith("data:"):
                    data_lines.append(line[len("data:") :].lstrip())
            if data_lines:
                events.append((name, json.loads("\n".join(data_lines))))
    return events


def test_split_sentences_respeita_pontuacao_e_fragmentos_curtos() -> None:
    assert interview_service.split_sentences("") == []
    assert interview_service.split_sentences("  Olá!  ") == ["Olá!"]
    # Fragmento curto cola na frase seguinte; frase longa seguinte fica separada.
    chunks = interview_service.split_sentences(
        "Hi! How are you doing today? I am glad to see you here. Bye!"
    )
    assert chunks == [
        "Hi! How are you doing today?",
        "I am glad to see you here.",
        "Bye!",
    ]
    assert interview_service.split_sentences("こんにちは。お元気ですか？") == [
        "こんにちは。お元気ですか？"
    ]
    assert interview_service.split_sentences("你好。今天过得怎么样？") == ["你好。今天过得怎么样？"]


async def test_turno_stream_emite_texto_audio_e_finaliza_com_xp(
    client: AsyncClient, session: AsyncSession, record_tts: list[str]
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    started = await client.post("/interviews", json={"stage": 0})
    interview_id = started.json()["session"]["id"]
    record_tts.clear()

    async with client.stream(
        "POST",
        f"/interviews/{interview_id}/turn/stream",
        json={"text": "hola", "duration_ms": 2000},
    ) as response:
        assert response.status_code == 200, await response.aread()
        assert response.headers["content-type"].startswith("text/event-stream")
        events = await read_sse(response)

    names = [name for name, _ in events]
    assert names[0] == "turn"
    assert names[-1] == "done"
    turn = events[0][1]
    assert turn["action"] == "ask"
    assert turn["matched"] is True
    assert turn["reply"]["text"] == "¿Cómo estás?"
    assert turn["session"]["status"] == "active"
    assert [t["role"] for t in turn["session"]["turns"]] == [
        "interviewer",
        "candidate",
        "interviewer",
    ]
    audio_events = [data for name, data in events if name == "audio"]
    assert audio_events, events
    assert audio_events[0]["index"] == 0
    assert audio_events[0]["total"] >= 1
    assert base64.b64decode(audio_events[0]["audio_base64"]).startswith(b"audio:")
    assert events[-1][1] == {"tts_ok": True, "chunks": len(audio_events)}
    # O texto salvo no turno é o mesmo que foi sintetizado (sem duplicar chamadas).
    assert record_tts == ["¿Cómo estás?"]

    # Último turno: o relatório fica pronto antes do áudio, mas o stream entrega
    # o texto primeiro e o áudio da despedida em seguida.
    for text in ["Estoy bien, gracias.", "Me llamo Ana."]:
        response = await client.post(
            f"/interviews/{interview_id}/turn", json={"text": text, "duration_ms": 2000}
        )
        assert response.status_code == 200

    async with client.stream(
        "POST",
        f"/interviews/{interview_id}/turn/stream",
        json={"text": "adiós, hasta luego", "duration_ms": 2000},
    ) as response:
        assert response.status_code == 200
        events = await read_sse(response)

    turn = events[0][1]
    assert turn["action"] == "end"
    assert turn["session"]["status"] == "completed"
    assert turn["session"]["score"] is not None
    assert turn["session"]["xp_awarded"] == interview_service.XP_PER_INTERVIEW
    assert any(name == "audio" for name, _ in events)

    # Turno em entrevista encerrada devolve erro HTTP (não abre stream).
    closed = await client.post(f"/interviews/{interview_id}/turn/stream", json={"text": "hola"})
    assert closed.status_code == 409


async def test_turno_stream_sem_tts_termina_com_done_sem_audio(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    interview_id = (await client.post("/interviews", json={"stage": 0})).json()["session"]["id"]

    async def _no_audio(
        session: AsyncSession, user: User, text: str, language: str
    ) -> dict[str, object] | None:
        return None

    monkeypatch.setattr(interview_service, "synthesize_line", _no_audio)
    async with client.stream(
        "POST",
        f"/interviews/{interview_id}/turn/stream",
        json={"text": "hola"},
    ) as response:
        assert response.status_code == 200
        events = await read_sse(response)
    assert [name for name, _ in events] == ["turn", "done"]
    assert events[-1][1] == {"tts_ok": False, "chunks": 1}
