"""Entrevistas generativas: currículo (2), vaga (3) e aberta (4)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.content.seed import seed_content
from app.interviews import generative
from app.interviews import service as interview_service
from app.models import Resume, User
from app.providers.client import ChatResult

from .helpers import login, make_user

PROMPTS = [
    "Hello! Tell me a little about yourself.",
    "What was your biggest achievement in your last role?",
    "How do you approach a difficult problem at work?",
    "Where do you see yourself in three years?",
    "Thank you! See you next time.",
]


def generated_json(prompts: list[str] | None = None, *, with_translation: bool = True) -> str:
    values = prompts or PROMPTS
    payload: dict[str, Any] = {
        "opening": {
            "text": values[0],
            "translation": "Olá! Fale um pouco sobre você." if with_translation else "",
        },
        "questions": [
            {"text": value, "translation": "Pergunta traduzida." if with_translation else ""}
            for value in values[1:-1]
        ],
        "closing": {
            "text": values[-1],
            "translation": "Obrigado! Até a próxima." if with_translation else "",
        },
    }
    return json.dumps(payload)


@pytest.fixture(autouse=True)
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "interviews"
    monkeypatch.setattr(settings, "interview_storage_dir", str(root))
    monkeypatch.setattr(settings, "interview_user_quota_bytes", 1024 * 1024)
    monkeypatch.setattr(settings, "interview_server_quota_bytes", 10 * 1024 * 1024)

    async def _fake_synthesize(
        session: AsyncSession, user: User, text: str, language: str
    ) -> dict[str, object] | None:
        return None

    monkeypatch.setattr(interview_service, "synthesize_line", _fake_synthesize)
    return root


async def prepared_user(
    session: AsyncSession,
    email: str = "aluno@example.com",
    *,
    level: str | None = None,
) -> User:
    user = await make_user(session, email)
    user.ui_language = "pt-BR"
    user.target_language = "en-US"
    user.study_languages = ["en"]
    user.level = level
    user.onboarding_completed = True
    await session.commit()
    return user


async def add_resume(session: AsyncSession, user: User) -> Resume:
    row = Resume(
        user_id=user.id,
        title="CV principal",
        language="en",
        source="text",
        raw_text="Ana Souza\nData analyst\nSkills: Python, SQL, Power BI",
        profile={
            "headline": "Data Analyst",
            "summary": "Analista de dados com 4 anos de experiência.",
            "skills": ["Python", "SQL", "Power BI"],
            "experiences": [
                {
                    "company": "Acme",
                    "role": "Data Analyst",
                    "period": "2021-2024",
                    "highlights": ["Dashboards", "ETL"],
                }
            ],
        },
        is_active=True,
    )
    session.add(row)
    await session.commit()
    return row


def fake_chat(
    monkeypatch: pytest.MonkeyPatch,
    content: str = "",
    *,
    ok: bool = True,
) -> list[list[dict[str, str]]]:
    calls: list[list[dict[str, str]]] = []

    async def _fake(
        session: AsyncSession,
        user_id: uuid.UUID,
        task: str,
        messages: list[dict[str, str]],
        **kwargs: object,
    ) -> tuple[ChatResult, list[str]]:
        calls.append(messages)
        if ok:
            return (
                ChatResult(True, "ok", content, "groq", "llama-3.3", 120, "OK"),
                ["groq"],
            )
        return (
            ChatResult(False, "provider_error", "", None, None, None, "Sem chave configurada."),
            [],
        )

    monkeypatch.setattr(generative, "chat_with_fallback", _fake)
    return calls


async def test_entrevista_por_curriculo_fluxo_relatorio_e_xp(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_content(session, target_language="en")
    user = await prepared_user(session)
    await add_resume(session, user)
    calls = fake_chat(monkeypatch, generated_json())
    await login(client, "aluno@example.com")

    meta = (await client.get("/interviews/meta")).json()
    stages = {stage["stage"]: stage for stage in meta["stages"]}
    assert stages[2]["unlocked"] is True and stages[2]["requires_cv"] is True
    assert stages[3]["unlocked"] is True and stages[3]["requires_cv"] is True
    assert stages[4]["unlocked"] is False
    assert meta["active_resume_id"] is not None

    started = await client.post("/interviews", json={"stage": 2})
    assert started.status_code == 201, started.text
    body = started.json()
    interview_id = body["session"]["id"]
    assert body["session"]["mode"] == "resume"
    assert body["session"]["question_count"] == len(PROMPTS) - 1
    assert body["reply"]["text"] == PROMPTS[0]
    assert body["reply"]["translation"] == "Olá! Fale um pouco sobre você."
    # O prompt levou o currículo e o idioma estudado, uma única vez.
    assert len(calls) == 1
    prompt_text = calls[0][1]["content"]
    assert "Data Analyst" in prompt_text
    assert "Python" in prompt_text
    assert "inglês" in calls[0][0]["content"]

    answers = [
        "I am a data analyst with four years of experience building dashboards and ETL pipelines.",
        "My biggest achievement was reducing the reporting time by half using SQL and Power BI.",
        "I split the problem into small parts, validate assumptions and talk to stakeholders.",
        "In three years I want to lead analytics projects and mentor junior analysts.",
    ]
    for index, text in enumerate(answers):
        response = await client.post(
            f"/interviews/{interview_id}/turn",
            json={"text": text, "duration_ms": 7000},
        )
        assert response.status_code == 200, response.text
        result = response.json()
        expected_action = "end" if index == len(answers) - 1 else "ask"
        assert result["action"] == expected_action, result
        expected_reply = PROMPTS[index + 1]
        assert result["reply"]["text"] == expected_reply

    session_out = result["session"]
    assert session_out["status"] == "completed"
    assert session_out["score"] is not None and session_out["score"] >= 60
    assert session_out["xp_awarded"] == interview_service.XP_PER_INTERVIEW
    report = session_out["report"]
    assert report["generative"] is True
    assert report["mode"] == "resume"
    assert report["prompts"] == len(PROMPTS) - 1
    assert report["dimensions"][0]["key"] == "participation"
    assert session_out["duration_ms"] is not None
    # Sem chamada nova ao LLM durante os turnos: só a geração inicial.
    assert len(calls) == 1

    # Repetir a etapa gera outra entrevista, mas não paga XP de novo.
    repeated = await client.post("/interviews", json={"stage": 2})
    assert repeated.status_code == 201
    second_id = repeated.json()["session"]["id"]
    assert len(calls) == 2
    for index in range(len(answers)):
        response = await client.post(
            f"/interviews/{second_id}/turn",
            json={"text": answers[index], "duration_ms": 7000},
        )
    assert response.json()["session"]["xp_awarded"] == 0
    assert response.json()["session"]["status"] == "completed"


async def test_entrevista_para_vaga_exige_cv_e_descricao(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_content(session, target_language="en")
    user = await prepared_user(session)
    fake_chat(monkeypatch, generated_json())
    await login(client, "aluno@example.com")

    no_cv = await client.post("/interviews", json={"stage": 3, "job_description": "x" * 50})
    assert no_cv.status_code == 409
    assert "currículo" in no_cv.json()["detail"].lower()

    await add_resume(session, user)
    missing_job = await client.post("/interviews", json={"stage": 3})
    assert missing_job.status_code == 422
    short_job = await client.post("/interviews", json={"stage": 3, "job_description": "curta"})
    assert short_job.status_code == 422

    calls = fake_chat(monkeypatch, generated_json())
    job = "Buscamos analista de dados com Python, SQL e experiência em Power BI e comunicação."
    started = await client.post("/interviews", json={"stage": 3, "job_description": job})
    assert started.status_code == 201, started.text
    mode = started.json()["session"]["mode"]
    assert mode == "job"
    assert job in calls[0][1]["content"]
    assert "Power BI" in calls[0][1]["content"]

    # Encerrar no meio guarda relatório parcial sem XP.
    interview_id = started.json()["session"]["id"]
    first = await client.post(
        f"/interviews/{interview_id}/turn",
        json={"text": "I have worked with Python and SQL for four years.", "duration_ms": 4000},
    )
    assert first.status_code == 200
    ended = await client.post(f"/interviews/{interview_id}/end")
    assert ended.status_code == 200
    ended_body = ended.json()
    assert ended_body["status"] == "completed"
    assert ended_body["score"] is not None
    assert ended_body["xp_awarded"] == 0
    assert ended_body["report"]["generative"] is True

    # Ouvir de novo devolve a última fala do entrevistador (sem áudio TTS aqui).
    repeated = await client.post(f"/interviews/{interview_id}/repeat")
    assert repeated.status_code == 200


async def test_entrevista_aberta_por_nivel_e_erros_do_provedor(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_content(session, target_language="en")
    user = await prepared_user(session)
    await add_resume(session, user)
    fake_chat(monkeypatch, generated_json())
    await login(client, "aluno@example.com")

    # Nível básico: etapa 4 fica bloqueada até a etapa 1 abrir.
    locked = await client.post("/interviews", json={"stage": 4})
    assert locked.status_code == 409

    # Sem provedor configurado a geração falha com 503 e não cria sessão.
    monkeypatch.setattr(interview_service, "_user_level", lambda _user: "B1")
    fake_chat(monkeypatch, ok=False)
    no_provider = await client.post("/interviews", json={"stage": 4})
    assert no_provider.status_code == 503
    assert (
        "provedor" in no_provider.json()["detail"].lower()
        or "gerar" in no_provider.json()["detail"].lower()
    )

    # Resposta fora do JSON esperado também vira 503 claro.
    fake_chat(monkeypatch, "isto não é json")
    invalid = await client.post("/interviews", json={"stage": 4})
    assert invalid.status_code == 503
    assert "inválida" in invalid.json()["detail"].lower()

    # JSON válido gera a entrevista aberta (sem CV no contexto).
    calls = fake_chat(monkeypatch, generated_json())
    started = await client.post("/interviews", json={"stage": 4})
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["session"]["mode"] == "open"
    assert "Ana Souza" not in calls[0][1]["content"]
    interview_id = body["session"]["id"]
    # Encerrar sem responder marca abandoned e não gera relatório.
    ended = await client.post(f"/interviews/{interview_id}/end")
    assert ended.json()["status"] == "abandoned"
    assert ended.json()["report"] is None
    assert ended.json()["recording"] is None
