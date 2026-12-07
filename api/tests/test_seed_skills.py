"""Conteúdo oficial coerente com as 4 habilidades do player.

Cobre o que a Etapa 6 fechou:

- o seed grava o `skill` de cada exercício oficial (nada de `NULL`);
- `translation` é **escrita** (o aluno produz a tradução), não teste;
- o seed marca os tipos com instrução localizada (`payload.instruction_key`);
- a API entrega `item_id` para o front cruzar com a glosa do item;
- a tentativa sem `skill` no corpo deduz a habilidade pelo tipo.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.seed import seed_content
from app.models import Exercise, UserExerciseAttempt, UserMission
from app.models.constants import EXERCISE_TYPE_TO_SKILL, SKILL_EXERCISE_TYPES

from .helpers import login, make_user


async def prepared_user(session: AsyncSession, email: str = "aluno@example.com") -> None:
    user = await make_user(session, email, role="owner")
    user.ui_language = "pt-BR"
    user.target_language = "es"
    user.settings = {"level": "A1"}
    user.onboarding_completed = True
    await session.commit()


async def _user_id(session: AsyncSession, email: str) -> uuid.UUID:
    from app.models import User

    user = await session.scalar(select(User).where(User.email == email))
    assert user is not None
    return user.id


# ------------------------------------------------------------------ constantes


def test_translation_e_escrita_e_nao_faz_parte_do_gerador() -> None:
    """`translation` é legado do seed: escrita no player, fora do gerador."""
    assert EXERCISE_TYPE_TO_SKILL["translation"] == "writing"
    gerador = {tipo for tipos in SKILL_EXERCISE_TYPES.values() for tipo in tipos}
    assert "translation" not in gerador
    # O gerador tem o tipo moderno para escrita.
    assert "translate_write" in SKILL_EXERCISE_TYPES["writing"]


def test_todo_tipo_conhecido_tem_habilidade() -> None:
    """Nenhum tipo aceito pelo banco fica sem habilidade no player."""
    from app.models.constants import EXERCISE_TYPES

    for tipo in EXERCISE_TYPES:
        assert tipo in EXERCISE_TYPE_TO_SKILL, tipo


# ----------------------------------------------------------------------- seed


async def test_seed_grava_a_habilidade_de_cada_exercicio(session: AsyncSession) -> None:
    await seed_content(session, target_language="es")

    rows = list(await session.scalars(select(Exercise)))
    assert rows
    assert all(row.skill is not None for row in rows), "exercício oficial sem skill"

    por_tipo: dict[str, set[str]] = {}
    for row in rows:
        por_tipo.setdefault(row.type, set()).add(row.skill or "")
    assert por_tipo["translation"] == {"writing"}
    assert por_tipo["flashcard"] == {"testing"}
    assert por_tipo["multiple_choice"] == {"testing"}
    assert por_tipo["image_naming"] == {"testing"}


async def test_seed_marca_a_instrucao_localizada(session: AsyncSession) -> None:
    """Os tipos com enunciado no idioma da interface levam `instruction_key`."""
    await seed_content(session, target_language="es")

    rows = list(await session.scalars(select(Exercise)))
    com_chave = {
        row.type for row in rows if (row.payload or {}).get("instruction_key")
    }
    assert com_chave == {
        "flashcard",
        "multiple_choice",
        "translation",
        "translate_write",
        "listen_choose",
    }

    for row in rows:
        if row.type in {"flashcard", "multiple_choice", "translation"}:
            assert (row.payload or {}).get("instruction_key") == row.type


async def test_seed_e_idempotente_e_mantem_a_habilidade(session: AsyncSession) -> None:
    """Rodar de novo não duplica nada e continua gravando o `skill`."""
    await seed_content(session, target_language="es")
    antes = await session.scalar(select(func.count()).select_from(Exercise))

    await seed_content(session, target_language="es")
    depois = await session.scalar(select(func.count()).select_from(Exercise))
    assert antes == depois

    rows = list(await session.scalars(select(Exercise)))
    assert all(row.skill is not None for row in rows)


# ------------------------------------------------------------------------- api


async def test_api_devolve_a_habilidade_e_o_item_do_exercicio(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    units = (await client.get("/curriculum")).json()["units"]
    lesson_id = units[0]["lessons"][0]["id"]
    detail = (await client.get(f"/curriculum/lessons/{lesson_id}")).json()

    exercises = detail["exercises"]
    assert exercises
    for exercise in exercises:
        assert exercise["skill"] in {"speaking", "listening", "writing", "testing"}
        assert exercise["item_id"]

    # A lição entrega os itens com a glosa no idioma da interface: é dela que
    # o front tira o termo de origem da instrução.
    glosses = {item["id"]: item["gloss"] for item in detail["items"]}
    for exercise in exercises:
        assert glosses[exercise["item_id"]]


async def test_tentativa_sem_skill_deduz_a_habilidade_pelo_tipo(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Conteúdo antigo (sem `skill` gravado) ainda alimenta a missão certa."""
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    exercise = await session.scalar(
        select(Exercise).where(Exercise.type == "translation", Exercise.skill.is_not(None))
    )
    assert exercise is not None
    # Simula conteúdo antigo: sem `skill` gravado.
    exercise.skill = None
    await session.commit()

    user_id = await _user_id(session, "aluno@example.com")
    mission = UserMission(
        user_id=user_id,
        day=datetime.now(UTC).date(),
        type="practice_writing",
        target=3,
        xp_reward=10,
    )
    session.add(mission)
    await session.commit()

    response = await client.post(
        f"/curriculum/exercises/{exercise.id}/attempt",
        json={"answer": "Hasta luego", "correct": True, "score": 100},
    )
    assert response.status_code == 200, response.text
    assert response.json()["missions_updated"] == 1

    await session.refresh(mission)
    assert mission.progress == 1

    attempt = await session.scalar(
        select(UserExerciseAttempt).where(UserExerciseAttempt.exercise_id == exercise.id)
    )
    assert attempt is not None
    assert attempt.skill == "writing"
