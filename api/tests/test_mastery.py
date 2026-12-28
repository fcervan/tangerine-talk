"""Maestria por lição: estrelas por desempenho e revisão sem farm de XP."""

from __future__ import annotations

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.mastery import stars_for
from app.content.seed import seed_content

from .helpers import login, make_user


async def prepared_user(session: AsyncSession) -> None:
    user = await make_user(session, "aluno@example.com", role="owner")
    user.ui_language = "pt-BR"
    user.target_language = "es"
    user.settings = {"level": "A1"}
    user.onboarding_completed = True
    await session.commit()


def test_estrelas_exigem_conclusao_e_sobem_com_o_acerto() -> None:
    assert stars_for(100, completed=False) == 0
    assert stars_for(None, completed=True) == 1
    assert stars_for(59, completed=True) == 1
    assert stars_for(60, completed=True) == 2
    assert stars_for(89, completed=True) == 2
    assert stars_for(90, completed=True) == 3


async def test_curriculo_e_home_mostram_estrelas_da_licao(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    body = (await client.get("/me/session", params={"skill": "speaking"})).json()
    lesson_id = body["lesson"]["id"]
    for exercise in body["exercises"]:
        response = await client.post(
            f"/curriculum/exercises/{exercise['id']}/attempt",
            json={
                "answer": exercise["answer"],
                "correct": True,
                "score": 95,
                "duration_ms": 800,
            },
        )
        assert response.status_code == 200, response.text

    # A lição só "conclui" quando todas as habilidades foram tentadas; aqui
    # fechamos pela rota de conclusão para testar a agregação das estrelas.
    done = await client.post(
        f"/curriculum/lessons/{lesson_id}/complete", json={"score": 100}
    )
    assert done.status_code == 200, done.text

    curriculum = (await client.get("/curriculum", params={"target_language": "es"})).json()
    lesson = next(
        item
        for unit in curriculum["units"]
        for item in unit["lessons"]
        if item["id"] == lesson_id
    )
    assert lesson["status"] == "completed"
    # Acertou os exercícios de fala; o acerto é sobre o total da lição.
    assert lesson["accuracy"] is not None and lesson["accuracy"] > 0
    assert lesson["stars"] >= 1

    dashboard = (await client.get("/me/dashboard")).json()
    home_lesson = next(item for item in dashboard["lessons"] if item["id"] == lesson_id)
    assert home_lesson["stars"] == lesson["stars"]


async def test_revisao_repete_a_licao_concluida_sem_pagar_xp(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    body = (await client.get("/me/session", params={"skill": "speaking"})).json()
    lesson_id = body["lesson"]["id"]
    for exercise in body["exercises"]:
        await client.post(
            f"/curriculum/exercises/{exercise['id']}/attempt",
            json={"answer": "Hola", "correct": True, "score": 95, "duration_ms": 800},
        )
    done = await client.post(
        f"/curriculum/lessons/{lesson_id}/complete", json={"score": 100}
    )
    assert done.status_code == 200, done.text

    replay = (
        await client.get("/me/session", params={"skill": "speaking", "replay": lesson_id})
    ).json()
    assert replay["replay"] is True
    assert replay["lesson"]["id"] == lesson_id
    assert replay["position"] == 1
    # A lição revisada aparece na lista de revisão com as estrelas atuais.
    reviewed = next(item for item in replay["review_lessons"] if item["id"] == lesson_id)
    assert reviewed["stars"] >= 1

    exercise_id = replay["exercises"][0]["id"]
    attempt = (
        await client.post(
            f"/curriculum/exercises/{exercise_id}/attempt",
            json={"answer": "Hola", "correct": False, "score": 0, "duration_ms": 800},
        )
    ).json()
    assert attempt["replay"] is True
    assert attempt["xp_earned"] == 0


async def test_revisao_de_licao_trancada_e_recusada(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    curriculum = (await client.get("/curriculum", params={"target_language": "es"})).json()
    locked = next(
        item
        for unit in curriculum["units"]
        for item in unit["lessons"]
        if item["status"] == "locked"
    )
    response = await client.get(
        "/me/session", params={"skill": "speaking", "replay": locked["id"]}
    )
    assert response.status_code == 404
