"""Busca híbrida, worker do outbox, reindexação blue/green e grounding.

Roda com um Qdrant em memória e um embedder determinístico: nenhum modelo
pesado nem serviço externo é necessário.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

import numpy as np
import pytest
from httpx import AsyncClient
from qdrant_client import AsyncQdrantClient, models
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.qdrant.client as client_module
from app.config import settings
from app.content.seed import seed_content
from app.models import ContentOutbox, Item, OutboxEventType, User
from app.qdrant.search import search_content
from app.qdrant.sync import (
    ALIAS_NAME,
    COLLECTION_NAME,
    active_collection,
    reindex_all,
    sync_outbox,
)
from app.tutor.grounding import grounding_context

from .helpers import login, make_user

DIM = settings.embedding_dim


def _embed(texts: list[str], model_name: str | None = None) -> tuple[np.ndarray, list[dict]]:
    """Embedder de teste: saco de palavras hasheado, denso + esparso."""
    dense = np.zeros((len(texts), DIM), dtype=np.float32)
    sparse: list[dict] = []
    for row, text in enumerate(texts):
        counts: dict[int, float] = {}
        for word in text.lower().split():
            index = sum(map(ord, word)) % DIM
            dense[row, index] += 1.0
            counts[index] = counts.get(index, 0.0) + 1.0
        norm = float(np.linalg.norm(dense[row])) or 1.0
        dense[row] /= norm
        indices = sorted(counts)
        sparse.append({"indices": indices, "values": [counts[i] for i in indices]})
    return dense, sparse


@pytest.fixture
async def memory_qdrant(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncQdrantClient]:
    client = AsyncQdrantClient(location=":memory:")
    monkeypatch.setattr(client_module, "_client", client)
    monkeypatch.setattr("app.qdrant.sync.embed_hybrid", _embed)
    monkeypatch.setattr("app.qdrant.search.embed_hybrid", _embed)
    yield client
    await client.close()


async def prepared_user(session: AsyncSession) -> User:
    user = await make_user(session, "aluno@example.com", role="owner")
    user.ui_language = "pt-BR"
    user.target_language = "es"
    user.settings = {"level": "A1"}
    user.onboarding_completed = True
    await session.commit()
    return user


async def test_worker_sincroniza_outbox_e_busca_hibrida(
    session: AsyncSession, memory_qdrant: AsyncQdrantClient
) -> None:
    await seed_content(session, target_language="es")
    user = await prepared_user(session)
    item = await session.scalar(select(Item).where(Item.front_text == "Hola"))
    assert item is not None
    session.add(
        ContentOutbox(
            event_type=OutboxEventType.ITEM_UPSERT,
            entity_id=item.id,
            target_language="es",
            payload={},
        )
    )
    await session.commit()

    assert await sync_outbox(session) == 1
    hits = await search_content("hola", target_language="es", user_id=user.id)
    assert hits
    assert hits[0].payload["item_id"] == str(item.id)
    assert hits[0].payload["front_text"] == "Hola"


async def test_reindexacao_blue_green_troca_o_alias(
    session: AsyncSession, memory_qdrant: AsyncQdrantClient
) -> None:
    await seed_content(session, target_language="es")
    user = await prepared_user(session)

    points = await reindex_all(session)
    assert points > 0
    active = await active_collection()
    assert active != COLLECTION_NAME
    aliases = await memory_qdrant.get_aliases()
    assert any(alias.alias_name == ALIAS_NAME for alias in aliases.aliases)

    hits = await search_content("hola", target_language="es", user_id=user.id)
    assert hits


async def test_busca_nao_vaza_conteudo_de_outro_usuario(
    session: AsyncSession, memory_qdrant: AsyncQdrantClient
) -> None:
    await seed_content(session, target_language="es")
    user = await prepared_user(session)
    other = await make_user(session, "outro@example.com")
    await session.commit()

    await reindex_all(session)
    name = await active_collection()
    dense, sparse = _embed(["segredo"])
    await memory_qdrant.upsert(
        collection_name=name,
        points=[
            models.PointStruct(
                id=str(uuid.uuid4()),
                vector={
                    "dense": dense[0].tolist(),
                    "sparse": models.SparseVector(
                        indices=sparse[0]["indices"], values=sparse[0]["values"]
                    ),
                },
                payload={
                    "front_text": "segredo-do-outro",
                    "language": "es",
                    "owner_user_id": str(other.id),
                },
            )
        ],
    )

    mine = await search_content("segredo", target_language="es", user_id=user.id, limit=20)
    assert all(hit.payload.get("front_text") != "segredo-do-outro" for hit in mine)
    theirs = await search_content(
        "segredo", target_language="es", user_id=other.id, limit=20
    )
    assert any(hit.payload.get("front_text") == "segredo-do-outro" for hit in theirs)


async def test_grounding_devolve_contexto_e_degrada_em_silencio(
    session: AsyncSession, memory_qdrant: AsyncQdrantClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_content(session, target_language="es")
    user = await prepared_user(session)
    await reindex_all(session)
    monkeypatch.setattr(settings, "qdrant_enabled", True)

    context = await grounding_context(user, "hola")
    assert context is not None
    assert "Hola" in context

    monkeypatch.setattr(settings, "qdrant_grounding_enabled", False)
    assert await grounding_context(user, "hola") is None


async def test_rotas_de_busca_e_reindexacao(
    client: AsyncClient, session: AsyncSession, memory_qdrant: AsyncQdrantClient
) -> None:
    await seed_content(session, target_language="es")
    await prepared_user(session)
    await login(client, "aluno@example.com")

    reindex = await client.post("/search/reindex")
    assert reindex.status_code == 200, reindex.text
    assert reindex.json()["points"] > 0

    found = await client.post("/search", json={"query": "hola", "limit": 5})
    assert found.status_code == 200, found.text
    assert found.json()["hits"]
