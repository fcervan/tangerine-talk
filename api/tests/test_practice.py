"""Telas por habilidade: painel, sessão, baralho e correção de escrita.

Cobre os endpoints que a home e as telas /fala, /escuta, /escrita e /cartas
consomem, com dados reais do seed e sem provedor de IA configurado.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.seed import seed_content
from app.models import (
    Deck,
    DeckItem,
    UserDailyStat,
    UserGamification,
    UserMission,
    UserSRSItem,
)

from .helpers import login, make_user


async def prepared_user(session: AsyncSession, email: str = "aluno@example.com") -> None:
    user = await make_user(session, email, role="owner")
    user.ui_language = "pt-BR"
    user.target_language = "es"
    user.settings = {"level": "A1"}
    user.onboarding_completed = True
    await session.commit()


async def test_dashboard_entrega_home_completa(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    response = await client.get("/me/dashboard")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["xp"]["goal"] == 50
    assert len(body["xp"]["week"]) == 7
    assert body["unit"] is not None
    assert body["lessons"], "a unidade atual deve listar as lições"
    assert 1 <= len(body["badges"]) <= 11
    assert body["league"]["tier"] == "bronze"
    assert any(entry["me"] for entry in body["league"]["entries"])


async def test_sessao_por_habilidade_filtra_os_exercicios(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    response = await client.get("/me/session", params={"skill": "speaking"})
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["skill"] == "speaking"
    assert body["total"] >= 1
    assert body["target_language"] == "es"
    assert all(
        (exercise.get("skill") or "") == "speaking" for exercise in body["exercises"]
    )


async def test_sessao_avanca_quando_a_habilidade_da_licao_acaba(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Terminar a fala de uma lição não pode devolver o último exercício de novo.

    A lição só fecha depois das quatro habilidades, mas a fila de uma habilidade
    já pode seguir para a próxima lição com exercício ainda não tentado.
    """
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    first = (await client.get("/me/session", params={"skill": "speaking"})).json()
    for exercise in first["exercises"]:
        response = await client.post(
            f"/curriculum/exercises/{exercise['id']}/attempt",
            json={"answer": "", "correct": False, "score": 0, "duration_ms": 0},
        )
        assert response.status_code == 200, response.text

    second_response = await client.get("/me/session", params={"skill": "speaking"})
    assert second_response.status_code == 200, second_response.text
    second = second_response.json()
    assert second["lesson"]["id"] != first["lesson"]["id"]
    assert second["position"] == 1


async def test_sessao_recusa_habilidade_invalida(
    client: AsyncClient, session: AsyncSession
) -> None:
    await prepared_user(session)
    await login(client, "aluno@example.com")

    response = await client.get("/me/session", params={"skill": "dancing"})
    assert response.status_code == 400


async def test_carta_revisada_da_xp_e_cria_srs(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    deck = await session.scalar(
        select(Deck).where(Deck.target_language == "es").limit(1)
    )
    assert deck is not None
    item_id = await session.scalar(
        select(DeckItem.item_id).where(DeckItem.deck_id == deck.id).limit(1)
    )
    assert item_id is not None

    response = await client.post(
        f"/decks/{deck.id}/review",
        json={"item_id": str(item_id), "correct": True, "streak": 1},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["xp_earned"] == 5
    assert body["cards_today"] == 1
    assert body["daily_xp"] == 5

    gam = await session.scalar(select(UserGamification))
    assert gam is not None
    assert gam.xp == 5

    srs = await session.scalar(select(UserSRSItem))
    assert srs is not None
    assert srs.repetitions == 1

    stat = await session.scalar(
        select(UserDailyStat).where(UserDailyStat.day == datetime.now(UTC).date())
    )
    assert stat is not None
    assert stat.cards_reviewed == 1


async def test_correcao_de_texto_tem_fallback_deterministico(
    client: AsyncClient, session: AsyncSession
) -> None:
    await prepared_user(session)
    await login(client, "aluno@example.com")

    response = await client.post(
        "/tutor/correct",
        json={
            "expected": "I went to the beach with my friends.",
            "answer": "I go to the beach with my friends.",
            "task": "Describe your last weekend.",
            "min_words": 5,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    # Sem provedor a resposta vem marcada como falha, mas o score e os
    # ajustes determinísticos continuam disponíveis para a tela.
    assert body["ok"] is False
    assert 0 <= body["score"] <= 100
    assert body["summary"]
    assert any(item["right"] == "went" for item in body["items"])


async def test_missao_de_fala_concede_xp_ao_atingir_a_meta(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    # A home gera as missões do dia; aqui a meta de fala é reduzida para 1
    # acerto para validar a recompensa sem depender de 5 exercícios distintos.
    await client.get("/me/dashboard")
    mission = await session.scalar(select(UserMission).where(UserMission.type == "speaking_ok"))
    assert mission is not None
    mission.target = 1
    await session.commit()

    session_body = (await client.get("/me/session", params={"skill": "speaking"})).json()
    exercise_id = session_body["exercises"][0]["id"]
    response = await client.post(
        f"/curriculum/exercises/{exercise_id}/attempt",
        json={"answer": "Hola", "correct": True, "score": 95, "duration_ms": 1000},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["xp_earned"] == 10
    assert body["missions_updated"] >= 1

    await session.refresh(mission)
    assert mission.progress == 1
    assert mission.completed is True

    gam = await session.scalar(select(UserGamification))
    assert gam is not None
    assert gam.xp == 10 + 20
    assert gam.league_xp_this_week == gam.xp
    assert body["daily_xp"] == gam.xp


async def test_repetir_exercicio_conta_para_estrelas_sem_pagar_xp(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    session_body = (await client.get("/me/session", params={"skill": "speaking"})).json()
    exercise_id = session_body["exercises"][0]["id"]
    payload = {"answer": "Hola", "correct": True, "score": 95, "duration_ms": 1000}

    first = (await client.post(f"/curriculum/exercises/{exercise_id}/attempt", json=payload)).json()
    assert first["replay"] is False
    assert first["xp_earned"] == 10

    second = (
        await client.post(f"/curriculum/exercises/{exercise_id}/attempt", json=payload)
    ).json()
    assert second["replay"] is True
    assert second["xp_earned"] == 0
    assert second["missions_updated"] == 0

    gam = await session.scalar(select(UserGamification))
    assert gam is not None
    assert gam.xp == 10


async def test_missao_de_sequencia_de_cartas_concede_xp_uma_vez(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    deck = await session.scalar(select(Deck).where(Deck.target_language == "es").limit(1))
    assert deck is not None
    item_id = await session.scalar(
        select(DeckItem.item_id).where(DeckItem.deck_id == deck.id).limit(1)
    )
    assert item_id is not None

    for streak in range(1, 12):
        response = await client.post(
            f"/decks/{deck.id}/review",
            json={"item_id": str(item_id), "correct": True, "streak": streak},
        )
        assert response.status_code == 200, response.text

    mission = await session.scalar(select(UserMission).where(UserMission.type == "cards_streak"))
    assert mission is not None
    assert mission.progress == 10
    assert mission.completed is True

    gam = await session.scalar(select(UserGamification))
    assert gam is not None
    # Onze cartas de 5 XP e uma única recompensa de 15 XP pela missão.
    assert gam.xp == 11 * 5 + 15
    assert gam.league_xp_this_week == gam.xp


async def test_bonus_da_licao_tambem_entra_na_liga(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    curriculum = (await client.get("/curriculum?target_language=es")).json()
    lesson_id = curriculum["units"][0]["lessons"][0]["id"]
    detail = (await client.get(f"/curriculum/lessons/{lesson_id}")).json()
    response = None
    for exercise in detail["exercises"]:
        response = await client.post(
            f"/curriculum/exercises/{exercise['id']}/attempt",
            json={"answer": "", "correct": False, "score": 0, "duration_ms": 0},
        )
        assert response.status_code == 200, response.text

    assert response is not None
    assert response.json()["lesson_completed"] is True
    assert response.json()["lesson_xp"] == 10
    gam = await session.scalar(select(UserGamification))
    assert gam is not None
    assert gam.xp == 10
    assert gam.league_xp_this_week == 10


async def test_sessao_marca_trilha_concluida_quando_nao_ha_exercicio_novo(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Sem exercício novo, a sessão não repete o último: sinaliza conclusão."""
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    attempted: set[str] = set()
    for _ in range(50):
        response = await client.get("/me/session", params={"skill": "writing"})
        assert response.status_code == 200, response.text
        body = response.json()
        if body["completed"]:
            break
        assert body["exercises"], "sem conclusão, a sessão precisa ter exercício"
        for exercise in body["exercises"]:
            if exercise["id"] in attempted:
                continue
            attempted.add(exercise["id"])
            saved = await client.post(
                f"/curriculum/exercises/{exercise['id']}/attempt",
                json={"answer": "", "correct": False, "score": 0, "duration_ms": 0},
            )
            assert saved.status_code == 200, saved.text
    else:  # pragma: no cover - laço de segurança
        raise AssertionError("a sessão nunca sinalizou conclusão")

    assert body["completed"] is True
    assert body["exercises"]
    assert body["position"] == body["total"]


@pytest.mark.parametrize(("language", "locale"), [("it", "it-IT"), ("pt", "pt-BR")])
async def test_trilha_de_italiano_e_portugues_tem_as_quatro_habilidades(
    client: AsyncClient, session: AsyncSession, language: str, locale: str
) -> None:
    """Idiomas novos entram no seed com conteúdo para fala, escuta, escrita e testes.

    O seed grava o código base; a trilha acha o conteúdo mesmo com o locale
    completo que o onboarding salva.
    """
    await seed_content(session, target_language=language)
    user = await make_user(session, f"aluno-{language}@example.com", role="owner")
    user.ui_language = "pt-BR"
    user.target_language = locale
    user.settings = {"level": "A1"}
    user.onboarding_completed = True
    await session.commit()
    await login(client, f"aluno-{language}@example.com")

    for skill in ("speaking", "listening", "writing", "testing"):
        body = (await client.get("/me/session", params={"skill": skill})).json()
        assert body["exercises"], (language, skill)
        assert body["unit"]["title"]
