"""Certificados de nível e troca do idioma ativo."""

from __future__ import annotations

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.seed import seed_content

from .helpers import login, make_user


async def prepared_user(
    session: AsyncSession, languages: list[str] | None = None
) -> None:
    user = await make_user(session, "aluno@example.com", role="owner")
    user.ui_language = "pt-BR"
    user.target_language = "es"
    user.study_languages = languages or ["es"]
    user.settings = {"level": "A1"}
    user.onboarding_completed = True
    await session.commit()


async def complete_level(client: AsyncClient, level: str = "A1") -> None:
    curriculum = (await client.get("/curriculum", params={"target_language": "es"})).json()
    for unit in curriculum["units"]:
        if unit["level"] != level:
            continue
        for lesson in unit["lessons"]:
            response = await client.post(
                f"/curriculum/lessons/{lesson['id']}/complete", json={"score": 90}
            )
            assert response.status_code == 200, response.text


async def test_emite_verifica_e_nao_duplica_certificado(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    await complete_level(client)

    listing = (await client.get("/me/certificates")).json()
    assert {"language": "es", "level": "A1"} in listing["available"]
    assert listing["earned"] == []

    issued = await client.post("/me/certificates", json={"language": "es", "level": "A1"})
    assert issued.status_code == 201, issued.text
    certificate = issued.json()
    assert certificate["code"]
    again = await client.post("/me/certificates", json={"language": "es", "level": "A1"})
    assert again.json()["code"] == certificate["code"]

    verified = await client.get(f"/certificates/verify/{certificate['code']}")
    assert verified.status_code == 200
    assert verified.json()["valid"] is True
    assert verified.json()["holder"] == "Pessoa Teste"
    assert verified.json()["level"] == "A1"

    unknown = await client.get("/certificates/verify/NAOEXISTE")
    assert unknown.json() == {
        "valid": False,
        "holder": None,
        "language": None,
        "level": None,
        "issued_at": None,
    }


async def test_sem_conclusao_nao_emite(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")
    response = await client.post("/me/certificates", json={"language": "es", "level": "A1"})
    assert response.status_code == 409


async def test_troca_o_idioma_ativo_entre_os_estudados(
    client: AsyncClient, session: AsyncSession
) -> None:
    await prepared_user(session, languages=["es-ES", "ja-JP"])
    await login(client, "aluno@example.com")

    dashboard = (await client.get("/me/dashboard")).json()
    assert dashboard["study_languages"] == ["es-ES", "ja-JP"]

    changed = await client.patch("/me", json={"target_language": "ja-JP"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["target_language"] == "ja-JP"

    refused = await client.patch("/me", json={"target_language": "fr-FR"})
    assert refused.status_code == 422
