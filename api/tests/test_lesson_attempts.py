"""Player por habilidade: nota de pronúncia, comparação de texto e tentativas.

Cobre o que o player faz no navegador: dar nota palavra a palavra na fala,
comparar texto escrito e registrar cada tentativa (progresso por habilidade
e missões diárias).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.seed import seed_content
from app.models import Exercise, UserExerciseAttempt, UserMission
from app.models.gamification import UserGamification

from .helpers import login, make_user


async def prepared_user(session: AsyncSession, email: str = "aluno@example.com") -> None:
    user = await make_user(session, email, role="owner")
    user.ui_language = "pt-BR"
    user.target_language = "es"
    user.settings = {"level": "A1"}
    user.onboarding_completed = True
    await session.commit()


async def first_exercise(session: AsyncSession) -> Exercise:
    exercise = await session.scalar(select(Exercise).limit(1))
    assert exercise is not None
    return exercise


async def ensure_mission(session: AsyncSession, email: str, mission_type: str) -> UserMission:
    """Cria a missão do dia na mão: as missões normais são sorteadas."""
    user_id = await _user_id(session, email)
    mission = UserMission(
        user_id=user_id,
        day=datetime.now(UTC).date(),
        type=mission_type,
        target=3,
        xp_reward=10,
    )
    session.add(mission)
    await session.commit()
    return mission


# ---------------------------------------------------------------- pontuação


async def test_nota_de_pronuncia_por_palavra(
    client: AsyncClient, session: AsyncSession
) -> None:
    await prepared_user(session)
    await login(client, "aluno@example.com")

    response = await client.post(
        "/tutor/score/pronunciation",
        json={"expected": "Me llamo Ana", "transcript": "me llamo ana", "min_score": 60},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["score"] == 100
    assert body["passed"] is True
    assert len(body["words"]) == 3
    assert all(word["status"] == "ok" for word in body["words"])
    # Sem `language` não há IPA, mas a nota continua.
    assert body["ipa_expected"] is None


async def test_nota_de_pronuncia_aponta_a_palavra_que_falhou(
    client: AsyncClient, session: AsyncSession
) -> None:
    await prepared_user(session)
    await login(client, "aluno@example.com")

    response = await client.post(
        "/tutor/score/pronunciation",
        json={"expected": "Me llamo Ana", "transcript": "me llamo mar", "min_score": 80},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["score"] < 80
    assert body["passed"] is False
    assert any(word["status"] != "ok" for word in body["words"])


async def test_nota_de_pronuncia_inclui_ipa_do_idioma(
    client: AsyncClient, session: AsyncSession
) -> None:
    await prepared_user(session)
    await login(client, "aluno@example.com")

    response = await client.post(
        "/tutor/score/pronunciation",
        json={
            "expected": "Buenos días",
            "transcript": "buenos dia",
            "language": "es-ES",
            "min_score": 60,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ipa_expected"]
    assert body["ipa_transcript"]
    wrong = [word for word in body["words"] if word["status"] != "ok" and word["expected"]]
    assert wrong and wrong[0]["ipa"]
    assert wrong[0]["syllables"]


async def test_comparacao_de_texto_ignora_acentos_e_pontuacao(
    client: AsyncClient, session: AsyncSession
) -> None:
    await prepared_user(session)
    await login(client, "aluno@example.com")

    response = await client.post(
        "/tutor/score/text", json={"expected": "mañana", "answer": "Manana!"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["correct"] is True
    assert body["expected_normalized"] == "manana"


async def test_comparacao_de_texto_reprova_resposta_errada(
    client: AsyncClient, session: AsyncSession
) -> None:
    await prepared_user(session)
    await login(client, "aluno@example.com")

    response = await client.post(
        "/tutor/score/text", json={"expected": "perro", "answer": "gato"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["correct"] is False


# ---------------------------------------------------------------- tentativas


async def test_tentativa_registrada_e_missao_avanca(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    exercise = await first_exercise(session)
    mission = await ensure_mission(session, "aluno@example.com", "practice_speaking")
    response = await client.post(
        f"/curriculum/exercises/{exercise.id}/attempt",
        json={"answer": exercise.answer, "skill": "speaking"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["correct"] is True
    assert body["graded_by"] == "deterministic"
    assert body["xp_earned"] == 10
    assert body["missions_updated"] == 1

    attempts = list(await session.scalars(select(UserExerciseAttempt)))
    assert len(attempts) == 1
    assert attempts[0].skill == "speaking"
    assert attempts[0].is_correct is True
    assert attempts[0].score == 100
    assert attempts[0].graded_by == "deterministic"

    # A missão do dia de fala avançou.
    await session.refresh(mission)
    assert mission.progress == 1

    gam = await session.scalar(select(UserGamification))
    assert gam is not None
    assert gam.xp == 10


async def test_tentativa_incorreta_nao_da_xp(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    exercise = await first_exercise(session)
    response = await client.post(
        f"/curriculum/exercises/{exercise.id}/attempt",
        json={"answer": "chute", "correct": False, "score": 20, "skill": "writing"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["xp_earned"] == 0

    gam = await session.scalar(select(UserGamification))
    assert gam is None or gam.xp == 0


async def test_tentativa_de_exercicio_inexistente(
    client: AsyncClient, session: AsyncSession
) -> None:
    await prepared_user(session)
    await login(client, "aluno@example.com")

    response = await client.post(
        f"/curriculum/exercises/{uuid.uuid4()}/attempt", json={"correct": True}
    )
    assert response.status_code == 404


async def test_tentativa_isolada_entre_usuarios(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Conteúdo de outro usuário não existe para quem não é o dono."""
    await prepared_user(session, "dono@example.com")
    await login(client, "dono@example.com")

    from app.models import Lesson, Unit

    unit = Unit(
        target_language="es-ES",
        level="A1",
        slug="unidade-do-dono",
        title="Unidade do dono",
        scope="program:dono",
        owner_user_id=(await _user_id(session, "dono@example.com")),
    )
    session.add(unit)
    await session.flush()
    lesson = Lesson(unit_id=unit.id, slug="licao-do-dono", title="Lição do dono")
    session.add(lesson)
    await session.flush()
    own = Exercise(
        lesson_id=lesson.id,
        type="read_aloud",
        skill="speaking",
        prompt="Leia",
        answer="Hola",
    )
    session.add(own)
    await session.commit()

    await make_user(session, "outro@example.com")
    await login(client, "outro@example.com")

    response = await client.post(
        f"/curriculum/exercises/{own.id}/attempt", json={"correct": True}
    )
    assert response.status_code == 404


async def _user_id(session: AsyncSession, email: str) -> uuid.UUID:
    from app.models import User

    user = await session.scalar(select(User).where(User.email == email))
    assert user is not None
    return user.id


async def test_conclusao_usa_a_media_das_tentativas(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Sem nota do cliente, a conclusão usa o que o aluno realmente acertou."""
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    units = (await client.get("/curriculum")).json()["units"]
    lesson_id = units[0]["lessons"][0]["id"]
    detail = (await client.get(f"/curriculum/lessons/{lesson_id}")).json()
    exercises = detail["exercises"]
    assert exercises

    for exercise in exercises[:2]:
        response = await client.post(
            f"/curriculum/exercises/{exercise['id']}/attempt",
            json={"answer": exercise["answer"], "skill": "speaking"},
        )
        assert response.status_code == 200, response.text

    response = await client.post(f"/curriculum/lessons/{lesson_id}/complete", json={})
    assert response.status_code == 200, response.text

    from app.models import UserLessonProgress

    progress = await session.scalar(
        select(UserLessonProgress).where(UserLessonProgress.lesson_id == uuid.UUID(lesson_id))
    )
    assert progress is not None
    assert progress.score == 100


async def test_total_de_tentativas_por_habilidade(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    exercise = await first_exercise(session)
    for skill in ("speaking", "listening", "writing"):
        response = await client.post(
            f"/curriculum/exercises/{exercise.id}/attempt",
            json={"answer": "x", "correct": True, "score": 70, "skill": skill},
        )
        assert response.status_code == 200, response.text

    total = await session.scalar(select(func.count()).select_from(UserExerciseAttempt))
    assert total == 3


@pytest.mark.parametrize("skill", ["speaking", "listening", "writing"])
async def test_missao_da_habilidade_avanca(
    client: AsyncClient, session: AsyncSession, skill: str
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    exercise = await first_exercise(session)
    mission = await ensure_mission(session, "aluno@example.com", f"practice_{skill}")
    response = await client.post(
        f"/curriculum/exercises/{exercise.id}/attempt",
        json={"answer": "x", "correct": True, "score": 70, "skill": skill},
    )
    assert response.status_code == 200, response.text
    assert response.json()["missions_updated"] == 1

    await session.refresh(mission)
    assert mission.progress == 1


async def test_habilidade_sem_missao_nao_quebra(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Testes não têm missão: a tentativa é registrada mesmo assim."""
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    exercise = await first_exercise(session)
    response = await client.post(
        f"/curriculum/exercises/{exercise.id}/attempt",
        json={"answer": "x", "correct": True, "score": 70, "skill": "testing"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["missions_updated"] == 0
    total = await session.scalar(select(func.count()).select_from(UserExerciseAttempt))
    assert total == 1
