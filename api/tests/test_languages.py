"""Idiomas estudados: página de idiomas e trilha filtrada pelos habilitados."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.seed import seed_content
from app.i18n import SUPPORTED_TARGET_LANGUAGES
from app.models import LearningProgram, User

from .helpers import login, make_user


async def prepared_user(
    session: AsyncSession,
    *,
    email: str = "aluno@example.com",
    study: list[str] | None = None,
    target: str = "es-ES",
    level: str = "A1",
) -> User:
    user = await make_user(session, email, role="owner")
    user.ui_language = "pt-BR"
    user.target_language = target
    user.study_languages = list(study or [])
    user.level = level
    user.settings = {"level": level}
    user.onboarding_completed = True
    await session.commit()
    return user


def onboarding_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ui_language": "pt-BR",
        "study_languages": ["en-US", "zh-CN"],
        "level": "A1",
        "program_mode": "standard",
        "daily_goal_minutes": 15,
        "inference_provider": "groq",
        "inference_fallbacks": ["ollama_cloud", "openrouter"],
    }
    payload.update(overrides)
    return payload


async def test_trilha_mostra_apenas_os_idiomas_estudados(
    client: AsyncClient, session: AsyncSession
) -> None:
    for language in ("es", "en", "zh"):
        await seed_content(session, target_language=language)
    await prepared_user(session, study=["en-US", "zh-CN"], target="en-US")
    await login(client, "aluno@example.com")

    languages = await client.get("/curriculum/languages")
    assert languages.status_code == 200, languages.text
    assert languages.json() == {"languages": ["en-US", "zh-CN"]}

    allowed = await client.get("/curriculum", params={"target_language": "en-US"})
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["units"]

    chinese = await client.get("/curriculum", params={"target_language": "zh-CN"})
    assert chinese.status_code == 200, chinese.text
    assert chinese.json()["units"]

    blocked = await client.get("/curriculum", params={"target_language": "es-ES"})
    assert blocked.status_code == 403

    blocked_decks = await client.get("/decks", params={"target_language": "es-ES"})
    assert blocked_decks.status_code == 403

    allowed_decks = await client.get("/decks", params={"target_language": "zh-CN"})
    assert allowed_decks.status_code == 200, allowed_decks.text


async def test_onboarding_limita_a_trilha_aos_idiomas_escolhidos(
    client: AsyncClient, session: AsyncSession
) -> None:
    for language in ("es", "en", "zh"):
        await seed_content(session, target_language=language)
    await make_user(session, "novo@example.com")
    await login(client, "novo@example.com")

    response = await client.post("/me/onboarding", json=onboarding_payload())
    assert response.status_code == 200, response.text

    languages = (await client.get("/curriculum/languages")).json()
    assert languages == {"languages": ["en-US", "zh-CN"]}
    assert (
        await client.get("/curriculum", params={"target_language": "es-ES"})
    ).status_code == 403


async def test_me_languages_lista_suportados_e_habilitados(
    client: AsyncClient, session: AsyncSession
) -> None:
    await prepared_user(session, study=["en-US"], target="en-US", level="B1")
    await login(client, "aluno@example.com")

    response = await client.get("/me/languages")
    assert response.status_code == 200, response.text
    data = response.json()
    assert [item["code"] for item in data["languages"]] == list(
        SUPPORTED_TARGET_LANGUAGES
    )
    assert [item["code"] for item in data["languages"] if item["enabled"]] == ["en-US"]
    assert [item["code"] for item in data["languages"] if item["active"]] == ["en-US"]
    assert data["default_level"] == "B1"


async def test_habilitar_idioma_cria_programa_no_nivel_escolhido(
    client: AsyncClient, session: AsyncSession
) -> None:
    user = await prepared_user(session, study=["en-US"], target="en-US", level="A1")
    user_id = user.id
    await login(client, "aluno@example.com")

    response = await client.post(
        "/me/languages", json={"language": "fr-FR", "level": "B2"}
    )
    assert response.status_code == 201, response.text
    data = response.json()
    french = next(item for item in data["languages"] if item["code"] == "fr-FR")
    assert french["enabled"] is True
    assert french["active"] is False
    assert french["level"] == "B2"
    assert french["program_status"] == "queued"

    session.expire_all()
    refreshed = await session.get(User, user_id)
    assert refreshed is not None
    assert list(refreshed.study_languages) == ["en-US", "fr-FR"]

    program = await session.scalar(
        select(LearningProgram).where(
            LearningProgram.user_id == user_id,
            LearningProgram.target_language == "fr-FR",
            LearningProgram.is_active.is_(True),
        )
    )
    assert program is not None
    assert program.level == "B2"
    assert program.mode == "standard"

    duplicate = await client.post(
        "/me/languages", json={"language": "fr-FR", "level": "A1"}
    )
    assert duplicate.status_code == 409
    unsupported = await client.post(
        "/me/languages", json={"language": "de-DE", "level": "A1"}
    )
    assert unsupported.status_code == 422
    invalid_level = await client.post(
        "/me/languages", json={"language": "ja-JP", "level": "Z9"}
    )
    assert invalid_level.status_code == 422


async def test_desabilitar_idioma_desativa_programa_e_troca_o_ativo(
    client: AsyncClient, session: AsyncSession
) -> None:
    user = await prepared_user(session, study=["en-US"], target="en-US")
    user_id = user.id
    await login(client, "aluno@example.com")

    await client.post("/me/languages", json={"language": "fr-FR", "level": "A1"})
    removed = await client.delete("/me/languages/en-US")
    assert removed.status_code == 200, removed.text
    data = removed.json()
    assert data["target_language"] == "fr-FR"
    enabled = [item["code"] for item in data["languages"] if item["enabled"]]
    assert enabled == ["fr-FR"]
    active = [item["code"] for item in data["languages"] if item["active"]]
    assert active == ["fr-FR"]

    session.expire_all()
    refreshed = await session.get(User, user_id)
    assert refreshed is not None
    assert list(refreshed.study_languages) == ["fr-FR"]
    assert refreshed.target_language == "fr-FR"

    last = await client.delete("/me/languages/fr-FR")
    assert last.status_code == 409
    missing = await client.delete("/me/languages/ja-JP")
    assert missing.status_code == 404


async def test_desabilitar_cancela_programas_do_idioma_removido(
    client: AsyncClient, session: AsyncSession
) -> None:
    user = await prepared_user(session, study=["en-US"], target="en-US")
    user_id = user.id
    await login(client, "aluno@example.com")

    created = await client.post(
        "/me/languages", json={"language": "fr-FR", "level": "A1"}
    )
    assert created.status_code == 201, created.text

    removed = await client.delete("/me/languages/fr-FR")
    assert removed.status_code == 200, removed.text
    session.expire_all()
    programs = list(
        await session.scalars(
            select(LearningProgram).where(
                LearningProgram.user_id == user_id,
                LearningProgram.target_language == "fr-FR",
            )
        )
    )
    assert programs
    assert all(program.is_active is False for program in programs)
    assert all(program.status == "cancelled" for program in programs)
