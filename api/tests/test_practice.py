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
    Exercise,
    Lesson,
    Unit,
    User,
    UserDailyStat,
    UserGamification,
    UserMission,
    UserSRSItem,
)

from .helpers import login, make_user


async def prepared_user(session: AsyncSession, email: str = "aluno@example.com") -> User:
    user = await make_user(session, email, role="owner")
    user.ui_language = "pt-BR"
    user.target_language = "es"
    user.settings = {"level": "A1"}
    user.onboarding_completed = True
    await session.commit()
    return user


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
    # Cada lição traz os chips por habilidade (total e feitos).
    assert any(lesson["skills"] for lesson in body["lessons"])
    first_skill = next(
        skill for lesson in body["lessons"] for skill in lesson["skills"]
    )
    assert {"skill", "total", "done"} <= set(first_skill)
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


async def test_sessao_fica_na_licao_quando_a_habilidade_acaba(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Terminar a fala de uma lição não pula para outra lição.

    A trilha manda: a fila continua na lição atual e sinaliza `skill_done`;
    avançar só acontece quando a lição inteira fecha.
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
    assert second["lesson"]["id"] == first["lesson"]["id"]
    assert second["skill_done"] is True
    assert second["completed"] is False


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
    exercise = session_body["exercises"][0]
    response = await client.post(
        f"/curriculum/exercises/{exercise['id']}/attempt",
        json={
            "answer": exercise["answer"],
            "correct": True,
            "score": 95,
            "duration_ms": 1000,
        },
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
    exercise = session_body["exercises"][0]
    exercise_id = exercise["id"]
    payload = {
        "answer": exercise["answer"],
        "correct": True,
        "score": 95,
        "duration_ms": 1000,
    }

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


async def owned_lesson(
    session: AsyncSession, user: User, slug: str, title: str
) -> Lesson:
    """Unidade própria do usuário na frente da trilha (para testar escopo)."""
    unit = Unit(
        target_language="es",
        level="A1",
        slug=slug,
        title=f"Unidade {title}",
        scope=f"program:{slug}",
        owner_user_id=user.id,
        order_index=-1,
    )
    session.add(unit)
    await session.flush()
    lesson = Lesson(unit_id=unit.id, slug=slug, title=title)
    session.add(lesson)
    await session.flush()
    return lesson


async def test_sessao_fica_na_licao_e_sinaliza_habilidade_ausente(
    client: AsyncClient, session: AsyncSession
) -> None:
    """A fila não pula para outra lição quando a habilidade não existe na atual."""
    await seed_content(session, target_language="es")
    user = await prepared_user(session)
    lesson = await owned_lesson(session, user, "escopo-sessao", "Lição só de fala")
    session.add(
        Exercise(
            lesson_id=lesson.id,
            type="read_aloud",
            skill="speaking",
            prompt="Leia",
            answer="Hola",
        )
    )
    await session.commit()
    await login(client, "aluno@example.com")

    speaking = (await client.get("/me/session", params={"skill": "speaking"})).json()
    assert speaking["lesson"]["id"] == str(lesson.id)
    assert speaking["skill_missing"] is False

    listening = (await client.get("/me/session", params={"skill": "listening"})).json()
    assert listening["lesson"]["id"] == str(lesson.id)
    assert listening["skill_missing"] is True
    assert listening["exercises"] == []


async def test_sessao_deduplica_mesma_resposta_na_habilidade(
    client: AsyncClient, session: AsyncSession
) -> None:
    """O mesmo item em vários exercícios da habilidade aparece uma vez na fila."""
    await seed_content(session, target_language="es")
    user = await prepared_user(session)
    lesson = await owned_lesson(session, user, "dedupe-sessao", "Lição repetida")
    for order, answer in enumerate(["Hola", "Hola", "Adiós"]):
        session.add(
            Exercise(
                lesson_id=lesson.id,
                type="read_aloud",
                skill="speaking",
                prompt=answer,
                answer=answer,
                order_index=order,
            )
        )
    await session.commit()
    await login(client, "aluno@example.com")

    body = (await client.get("/me/session", params={"skill": "speaking"})).json()
    assert [exercise["answer"] for exercise in body["exercises"]] == ["Hola", "Adiós"]


async def test_sessao_marca_trilha_concluida_quando_nao_ha_exercicio_novo(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Sem lição pendente, a sessão não repete o último: sinaliza conclusão."""
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    # Conclui a trilha inteira tentando todos os exercícios publicados de es.
    exercise_ids = list(
        await session.scalars(
            select(Exercise.id)
            .join(Lesson, Lesson.id == Exercise.lesson_id)
            .join(Unit, Unit.id == Lesson.unit_id)
            .where(Unit.target_language == "es")
        )
    )
    assert exercise_ids
    for exercise_id in exercise_ids:
        saved = await client.post(
            f"/curriculum/exercises/{exercise_id}/attempt",
            json={"answer": "", "correct": False, "score": 0, "duration_ms": 0},
        )
        assert saved.status_code == 200, saved.text

    body = (await client.get("/me/session", params={"skill": "writing"})).json()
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
