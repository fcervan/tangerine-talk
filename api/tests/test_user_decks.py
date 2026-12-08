"""Baralhos próprios: CRUD, cartas, importação CSV/JSON, SRS e isolamento."""

from __future__ import annotations

import io
import json
import sqlite3
import uuid
import zipfile

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.seed import seed_content
from app.models import Deck, UserCardSRS, UserDeckCard

from .helpers import login, make_user


async def setup(session: AsyncSession) -> None:
    await seed_content(session, target_language="es")
    user = await make_user(session, "aluno@example.com", role="owner")
    user.ui_language = "pt-BR"
    user.target_language = "es-ES"
    user.settings = {"level": "A1"}
    user.onboarding_completed = True
    await session.commit()


async def create_deck(client: AsyncClient, title: str = "Meu baralho") -> dict:
    response = await client.post("/decks", json={"title": title, "level": "A1"})
    assert response.status_code == 201, response.text
    return response.json()


async def test_cria_lista_e_apaga_baralho_proprio(
    client: AsyncClient, session: AsyncSession
) -> None:
    await setup(session)
    await login(client, "aluno@example.com")

    deck = await create_deck(client)
    assert deck["official"] is False
    assert deck["slug"] == "meu-baralho"

    listing = (await client.get("/decks?target_language=es-ES")).json()
    own = [item for item in listing["decks"] if not item["official"]]
    assert [item["id"] for item in own] == [deck["id"]]
    # Os oficiais continuam na lista.
    assert any(item["official"] for item in listing["decks"])

    deleted = await client.delete(f"/decks/{deck['id']}")
    assert deleted.status_code == 204
    assert (await client.get(f"/decks/{deck['id']}")).status_code == 404


async def test_cartas_sao_idempotentes_e_o_srs_pontua(
    client: AsyncClient, session: AsyncSession
) -> None:
    await setup(session)
    await login(client, "aluno@example.com")
    deck = await create_deck(client)

    card = {"front_text": "Hola", "back_text": "Olá", "example": "Hola, Ana."}
    added = await client.post(f"/decks/{deck['id']}/cards", json=card)
    assert added.status_code == 201, added.text
    assert added.json()["cards"][0]["front_text"] == "Hola"

    duplicate = await client.post(f"/decks/{deck['id']}/cards", json=card)
    assert duplicate.status_code == 409

    detail = (await client.get(f"/decks/{deck['id']}")).json()
    card_id = detail["cards"][0]["id"]

    due = (await client.get(f"/decks/{deck['id']}/due")).json()
    assert [item["id"] for item in due] == [card_id]

    review = await client.post(
        f"/decks/{deck['id']}/review",
        json={"card_id": card_id, "correct": True, "streak": 1},
    )
    assert review.status_code == 200, review.text
    body = review.json()
    assert body["card_id"] == card_id
    assert body["item_id"] is None
    assert body["xp_earned"] == 5

    srs = await session.scalar(select(UserCardSRS))
    assert srs is not None
    assert str(srs.card_id) == card_id


async def test_importa_csv_e_json_ignorando_repetidas(
    client: AsyncClient, session: AsyncSession
) -> None:
    await setup(session)
    await login(client, "aluno@example.com")
    deck = await create_deck(client)

    csv_body = "front,back,example\nHola,Olá,\"Hola, Ana\"\nAdiós,Tchau,\n"
    first = await client.post(
        f"/decks/{deck['id']}/import", json={"format": "csv", "content": csv_body}
    )
    assert first.status_code == 200, first.text
    assert first.json()["imported"] == 2
    assert first.json()["skipped"] == 0

    json_body = {
        "cards": [
            {"front": "Hola", "back": "Olá"},
            {"front": "Gracias", "back": "Obrigado", "exemplo": "Gracias, Ana."},
        ]
    }
    second = await client.post(
        f"/decks/{deck['id']}/import",
        json={"format": "json", "content": json.dumps(json_body)},
    )
    assert second.status_code == 200, second.text
    assert second.json()["imported"] == 1
    assert second.json()["skipped"] == 1
    assert second.json()["deck"]["item_count"] == 3

    invalid = await client.post(
        f"/decks/{deck['id']}/import", json={"format": "json", "content": "não é json"}
    )
    assert invalid.status_code == 422


async def test_baralho_proprio_e_isolado_entre_usuarios(
    client: AsyncClient, session: AsyncSession
) -> None:
    await setup(session)
    await login(client, "aluno@example.com")
    deck = await create_deck(client)

    await make_user(session, "outro@example.com")
    await login(client, "outro@example.com")

    assert (await client.get(f"/decks/{deck['id']}")).status_code == 404
    assert (await client.delete(f"/decks/{deck['id']}")).status_code == 404
    listing = (await client.get("/decks?target_language=es-ES")).json()
    assert all(item["id"] != deck["id"] for item in listing["decks"])


async def test_apagar_baralho_remove_cartas_e_srs(
    client: AsyncClient, session: AsyncSession
) -> None:
    await setup(session)
    await login(client, "aluno@example.com")
    deck = await create_deck(client)
    added = await client.post(
        f"/decks/{deck['id']}/cards", json={"front_text": "Hola", "back_text": "Olá"}
    )
    card_id = added.json()["cards"][0]["id"]
    await client.post(
        f"/decks/{deck['id']}/review", json={"card_id": card_id, "correct": True}
    )

    await client.delete(f"/decks/{deck['id']}")
    assert await session.scalar(select(func.count()).select_from(UserDeckCard)) == 0
    assert await session.scalar(select(func.count()).select_from(UserCardSRS)) == 0
    assert (
        await session.scalar(select(Deck).where(Deck.id == uuid.UUID(deck["id"])))
    ) is None


def _apkg(collection: str = "collection.anki2", notes: list[str] | None = None) -> bytes:
    """Monta um .apkg mínimo: zip com uma coleção SQLite e a tabela notes."""
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, flds TEXT)")
    for index, fields in enumerate(notes or ["Hola\x1fOlá", "Adiós\x1fTchau"]):
        connection.execute("INSERT INTO notes (id, flds) VALUES (?, ?)", (index, fields))
    connection.commit()
    if collection == "collection.anki21b":
        payload = b"\x28\xb5\x2f\xfd" + b"comprimido"
    else:
        payload = connection.serialize()
    connection.close()

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(collection, payload)
    return buffer.getvalue()


async def test_importa_apkg_do_anki(client: AsyncClient, session: AsyncSession) -> None:
    await setup(session)
    await login(client, "aluno@example.com")
    deck = await create_deck(client)

    response = await client.post(
        f"/decks/{deck['id']}/import/anki",
        files={"file": ("meu.apkg", _apkg(), "application/octet-stream")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["imported"] == 2
    assert body["deck"]["item_count"] == 2

    again = await client.post(
        f"/decks/{deck['id']}/import/anki",
        files={"file": ("meu.apkg", _apkg(), "application/octet-stream")},
    )
    assert again.json()["imported"] == 0
    assert again.json()["skipped"] == 2


async def test_apkg_comprimido_explica_o_caminho(
    client: AsyncClient, session: AsyncSession
) -> None:
    await setup(session)
    await login(client, "aluno@example.com")
    deck = await create_deck(client)
    response = await client.post(
        f"/decks/{deck['id']}/import/anki",
        files={
            "file": ("novo.apkg", _apkg("collection.anki21b"), "application/octet-stream")
        },
    )
    assert response.status_code == 422
    assert "legacy" in response.json()["detail"]
