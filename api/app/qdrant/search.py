"""Busca híbrida (denso + esparso) no índice do Qdrant.

A consulta usa o alias ativo, então uma reindexação blue/green não derruba a
busca. Filtros por idioma, nível, baralho e dono do conteúdo evitam misturar
trilhas de usuários diferentes.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from qdrant_client import models

from ..i18n import base_language
from .client import get_qdrant_client
from .embed import embed_hybrid
from .sync import active_collection


@dataclass
class SearchHit:
    id: str
    score: float
    payload: dict[str, Any] = field(default_factory=dict)


def _owner_filter(user_id: uuid.UUID | None) -> list[Any]:
    if user_id is None:
        return []
    # Conteúdo oficial não tem dono; o gerado só aparece para quem é dono.
    return [
        models.IsNullCondition(is_null=models.PayloadField(key="owner_user_id")),
        models.FieldCondition(
            key="owner_user_id", match=models.MatchValue(value=str(user_id))
        ),
    ]


async def search_content(
    query: str,
    *,
    target_language: str | None = None,
    level: str | None = None,
    deck_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    limit: int = 8,
) -> list[SearchHit]:
    """Busca híbrida com fusão RRF; devolve lista vazia se o índice não existe."""
    client = get_qdrant_client()
    collection = await active_collection()
    if not await client.collection_exists(collection):
        return []

    dense, sparse = embed_hybrid([query])
    must: list[Any] = []
    if target_language:
        must.append(
            models.FieldCondition(
                key="language",
                match=models.MatchAny(
                    any=[target_language, base_language(target_language)]
                ),
            )
        )
    if level:
        must.append(models.FieldCondition(key="level", match=models.MatchValue(value=level)))
    if deck_id is not None:
        must.append(
            models.FieldCondition(key="deck_id", match=models.MatchValue(value=str(deck_id)))
        )

    query_filter = models.Filter(
        must=must or None, should=_owner_filter(user_id) or None
    )
    result = await client.query_points(
        collection_name=collection,
        prefetch=[
            models.Prefetch(
                query=dense[0].tolist(), using="dense", limit=max(limit * 2, 20)
            ),
            models.Prefetch(
                query=models.SparseVector(
                    indices=list(sparse[0]["indices"]),
                    values=list(sparse[0]["values"]),
                ),
                using="sparse",
                limit=max(limit * 2, 20),
            ),
        ],
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        query_filter=query_filter,
        limit=limit,
        with_payload=True,
    )
    return [
        SearchHit(id=str(point.id), score=float(point.score), payload=point.payload or {})
        for point in result.points
    ]
