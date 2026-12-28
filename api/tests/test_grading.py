"""Correção híbrida: nota no servidor, juiz LLM e cache de veredito.

O cliente não decide mais a nota: o endpoint da tentativa compara a resposta,
chama o juiz semântico quando precisa e guarda o veredito para não repetir a
mesma pergunta ao provedor.
"""

from __future__ import annotations

from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.content.seed import seed_content
from app.grading import service as grading
from app.models import Exercise, ExerciseGradeCache, User, UserExerciseAttempt
from app.providers.client import ChatResult

from .helpers import login, make_user


async def prepared_user(session: AsyncSession, email: str = "aluno@example.com") -> None:
    user = await make_user(session, email, role="owner")
    user.ui_language = "pt-BR"
    user.target_language = "en-US"
    user.settings = {"level": "A1"}
    user.onboarding_completed = True
    await session.commit()


async def first_exercise(session: AsyncSession) -> Exercise:
    exercise = await session.scalar(select(Exercise).limit(1))
    assert exercise is not None
    return exercise


def chat_result(content: str) -> ChatResult:
    return ChatResult(
        ok=True,
        status="ok",
        content=content,
        provider="fake",
        model="fake-model",
        latency_ms=1,
        message="",
    )


async def test_servidor_ignora_correct_do_cliente(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    exercise = await first_exercise(session)

    response = await client.post(
        f"/curriculum/exercises/{exercise.id}/attempt",
        json={"answer": "resposta errada", "correct": True, "score": 100},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["correct"] is False
    assert body["graded_by"] in {"deterministic", "fallback", "llm"}
    assert body["xp_earned"] == 0


async def test_cliente_legado_sem_answer_mantem_correct(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    exercise = await first_exercise(session)

    response = await client.post(
        f"/curriculum/exercises/{exercise.id}/attempt", json={"correct": True}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["correct"] is True
    assert body["graded_by"] == "client_legacy"


async def test_llm_aceita_equivalente_e_cacheia(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await seed_content(session, target_language="en")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    # Exercício de texto com gabarito fechado: a resposta diverge do gabarito,
    # então o juiz semântico decide.
    exercise = await session.scalar(
        select(Exercise).where(Exercise.type.in_(("translate_write", "translation")))
    )
    assert exercise is not None

    calls = {"n": 0}

    async def fake_chat(*_args: Any, **_kwargs: Any) -> tuple[ChatResult, list[str]]:
        calls["n"] += 1
        return (
            chat_result(
                '{"correct": true, "score": 100, "confidence": 0.95, '
                '"feedback": "Mesmo sentido.", "corrected_answer": "ok", "items": []}'
            ),
            ["fake"],
        )

    monkeypatch.setattr(grading, "chat_with_fallback", fake_chat)

    answer = "uma resposta equivalente"
    for _ in range(2):
        response = await client.post(
            f"/curriculum/exercises/{exercise.id}/attempt", json={"answer": answer}
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["correct"] is True
        assert body["graded_by"] == "llm"
        assert body["feedback"] == "Mesmo sentido."

    # A segunda tentativa veio do cache: o provedor foi chamado uma vez só.
    assert calls["n"] == 1
    cached = await session.scalar(
        select(func.count()).select_from(ExerciseGradeCache)
    )
    assert cached == 1
    attempts = list(await session.scalars(select(UserExerciseAttempt)))
    assert all(attempt.grader_model == "fake-model" for attempt in attempts)


async def test_falha_do_llm_cai_na_correcao_local(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await seed_content(session, target_language="en")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    exercise = await session.scalar(
        select(Exercise).where(Exercise.type.in_(("translate_write", "translation")))
    )
    assert exercise is not None

    async def fake_chat(*_args: Any, **_kwargs: Any) -> tuple[ChatResult, list[str]]:
        return (
            ChatResult(
                ok=False,
                status="provider_error",
                content="",
                provider=None,
                model=None,
                latency_ms=None,
                message="sem provedor",
            ),
            [],
        )

    monkeypatch.setattr(grading, "chat_with_fallback", fake_chat)

    response = await client.post(
        f"/curriculum/exercises/{exercise.id}/attempt", json={"answer": "algo"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["graded_by"] == "fallback"
    assert body["degraded"] is True
    # Sem cache quando o veredito não veio do juiz.
    cached = await session.scalar(select(func.count()).select_from(ExerciseGradeCache))
    assert cached == 0


async def test_modo_deterministico_nao_chama_provedor(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await seed_content(session, target_language="en")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    exercise = await session.scalar(select(Exercise).limit(1))
    assert exercise is not None
    monkeypatch.setattr(settings, "grading_mode", "deterministic")

    async def fake_chat(*_args: Any, **_kwargs: Any) -> tuple[ChatResult, list[str]]:
        raise AssertionError("o provedor não deveria ser chamado")

    monkeypatch.setattr(grading, "chat_with_fallback", fake_chat)
    response = await client.post(
        f"/curriculum/exercises/{exercise.id}/attempt", json={"answer": "algo"}
    )
    assert response.status_code == 200, response.text


async def test_cache_nao_vaza_entre_usuarios(
    session: AsyncSession,
) -> None:
    """A chave do cache inclui o usuário: outro aluno não lê o veredito."""
    await seed_content(session, target_language="en")
    await prepared_user(session, "um@example.com")
    await prepared_user(session, "dois@example.com")
    one = await session.scalar(select(User).where(User.email == "um@example.com"))
    two = await session.scalar(select(User).where(User.email == "dois@example.com"))
    assert one is not None and two is not None
    exercise = await session.scalar(select(Exercise).limit(1))
    assert exercise is not None

    result = grading.GradeResult(
        correct=True,
        score=100,
        expected="x",
        graded_by="llm",
        provider="fake",
        model="fake-model",
    )
    await grading._save_cache(session, one.id, exercise, "hash", result)
    await session.commit()

    row = await session.scalar(select(ExerciseGradeCache))
    assert row is not None
    assert row.user_id == one.id
    # O cache do usuário 1 não é encontrado para o usuário 2.
    assert await grading._lookup_cache(session, two.id, exercise.id, "hash") is None
    assert await grading._lookup_cache(session, one.id, exercise.id, "hash") is not None
