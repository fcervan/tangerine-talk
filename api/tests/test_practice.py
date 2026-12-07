"""Telas por habilidade: painel, sessão, baralho e correção de escrita.

Cobre os endpoints que a home e as telas /fala, /escuta, /escrita e /cartas
consomem, com dados reais do seed e sem provedor de IA configurado.
"""

from __future__ import annotations

from datetime import UTC, datetime

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.seed import seed_content
from app.models import Deck, DeckItem, UserDailyStat, UserGamification, UserSRSItem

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
