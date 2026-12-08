"""Rotas da busca vetorial: consulta e reindexação.

A busca é para qualquer usuário autenticado (só vê conteúdo oficial e o seu).
A reindexação mexe no índice inteiro, então é exclusiva do `owner`.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from ..auth.deps import CurrentUser, SessionDep
from .search import search_content
from .sync import reindex_all

router = APIRouter(prefix="/search", tags=["search"])


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    target_language: str | None = None
    level: str | None = None
    deck_id: uuid.UUID | None = None
    limit: int = Field(default=8, ge=1, le=20)


class SearchHitOut(BaseModel):
    id: str
    score: float
    front_text: str | None = None
    gloss: str | None = None
    example: str | None = None
    level: str | None = None
    language: str | None = None
    kind: str | None = None
    deck_title: str | None = None


class SearchOut(BaseModel):
    hits: list[SearchHitOut]


class ReindexOut(BaseModel):
    points: int


@router.post("", response_model=SearchOut)
async def search(
    payload: SearchIn, user: CurrentUser, session: SessionDep
) -> SearchOut:
    """Busca híbrida no conteúdo oficial e no do próprio usuário."""
    target = payload.target_language or user.target_language
    hits = await search_content(
        payload.query,
        target_language=target,
        level=payload.level,
        deck_id=payload.deck_id,
        user_id=user.id,
        limit=payload.limit,
    )
    return SearchOut(
        hits=[
            SearchHitOut(
                id=hit.id,
                score=round(hit.score, 4),
                front_text=hit.payload.get("front_text") or hit.payload.get("title"),
                gloss=hit.payload.get("gloss_pt_br"),
                example=hit.payload.get("example"),
                level=hit.payload.get("level"),
                language=hit.payload.get("language"),
                kind=hit.payload.get("item_type"),
                deck_title=hit.payload.get("title") if "deck_id" in hit.payload else None,
            )
            for hit in hits
        ]
    )


@router.post("/reindex", response_model=ReindexOut)
async def reindex(user: CurrentUser, session: SessionDep) -> ReindexOut:
    """Reconstrói o índice numa coleção nova e troca o alias (blue/green)."""
    if user.role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o owner pode reindexar a busca.",
        )
    points = await reindex_all(session)
    return ReindexOut(points=points)
