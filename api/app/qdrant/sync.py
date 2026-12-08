"""Sincronização MySQL → Qdrant via outbox (Fase 11).

MySQL é a fonte da verdade; Qdrant é índice derivado e reconstruível. A coleção
ativa é exposta por um **alias** (`content_current`), então uma reindexação
blue/green popula a coleção nova e troca o alias num único passo atômico.
"""

from __future__ import annotations

import contextlib
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from qdrant_client import models
from qdrant_client.models import (
    CreateAlias,
    CreateAliasOperation,
    DeleteAlias,
    DeleteAliasOperation,
    Distance,
    HnswConfigDiff,
    PayloadSchemaType,
    PointStruct,
    SparseVectorParams,
    VectorParams,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_session_factory
from ..models import (
    ContentOutbox,
    Deck,
    DeckItem,
    Item,
    ItemTranslation,
    Lesson,
    OutboxEventType,
    Unit,
)
from ..models.base import utcnow
from .client import get_qdrant_client
from .embed import embed_hybrid

logger = logging.getLogger(__name__)

_MODEL_SLUG = settings.embedding_model.replace("/", "_").replace("-", "_")
COLLECTION_NAME = f"{settings.collection_prefix}{_MODEL_SLUG}"
ALIAS_NAME = f"{settings.collection_prefix}current"
EMBEDDING_DIM = settings.embedding_dim

_DENSE = "dense"
_SPARSE = "sparse"


async def _alias_target() -> str | None:
    client = get_qdrant_client()
    try:
        aliases = await client.get_aliases()
    except Exception:  # noqa: BLE001 - Qdrant fora do ar: cai na coleção fixa
        return None
    for alias in aliases.aliases:
        if alias.alias_name == ALIAS_NAME:
            return str(alias.collection_name)
    return None


async def active_collection() -> str:
    """Coleção usada pela busca: o alvo do alias, ou a coleção fixa."""
    return await _alias_target() or COLLECTION_NAME


async def ensure_collection(collection: str | None = None) -> str:
    """Cria a coleção (denso + esparso) e os índices de payload se faltarem."""
    client = get_qdrant_client()
    name = collection or COLLECTION_NAME
    if not await client.collection_exists(name):
        await client.create_collection(
            collection_name=name,
            vectors_config={
                _DENSE: VectorParams(size=EMBEDDING_DIM, distance=Distance.COSINE)
            },
            sparse_vectors_config={_SPARSE: SparseVectorParams()},
            hnsw_config=HnswConfigDiff(m=16, ef_construct=100),
        )
        for field in (
            "target_language",
            "language",
            "level",
            "item_type",
            "item_id",
            "deck_id",
            "user_id",
            "owner_user_id",
        ):
            await client.create_payload_index(
                name, field_name=field, field_schema=PayloadSchemaType.KEYWORD
            )
    return name


def _vectors(dense: list[float], sparse: dict[str, Any]) -> dict[str, Any]:
    return {
        _DENSE: dense,
        _SPARSE: models.SparseVector(
            indices=list(sparse["indices"]), values=list(sparse["values"])
        ),
    }


def _embedding_text(front: str, example: str | None, glosses: list[str | None]) -> str:
    parts = [front]
    if example:
        parts.append(example)
    parts.extend(gloss for gloss in glosses if gloss)
    return " ".join(parts)


async def _build_item_payload(
    session: AsyncSession, item: Item, target_language: str
) -> dict[str, Any]:
    """Payload do item: texto, glossas, nível e dono do conteúdo."""
    rows = await session.execute(
        select(ItemTranslation.locale, ItemTranslation.gloss).where(
            ItemTranslation.item_id == item.id
        )
    )
    glosses = {locale: gloss for locale, gloss in rows.all()}

    unit = None
    if item.lesson_id:
        lesson = await session.get(Lesson, item.lesson_id)
        if lesson and lesson.unit_id:
            unit = await session.get(Unit, lesson.unit_id)

    return {
        "item_id": str(item.id),
        "target_language": target_language,
        "language": unit.target_language if unit else target_language,
        "level": unit.level if unit else "A1",
        "item_type": item.kind,
        # Conteúdo gerado tem dono; oficial tem `None`. A busca filtra por isso.
        "owner_user_id": str(unit.owner_user_id) if unit and unit.owner_user_id else None,
        "front_text": item.front_text,
        "example": item.example,
        "gloss_pt_br": glosses.get("pt-BR"),
        "gloss_en_us": glosses.get("en-US"),
    }


async def upsert_item(
    session: AsyncSession,
    item: Item,
    target_language: str,
    collection: str | None = None,
) -> None:
    """Upsert de um item no Qdrant (denso + esparso)."""
    name = collection or await ensure_collection()
    client = get_qdrant_client()

    payload = await _build_item_payload(session, item, target_language)
    text = _embedding_text(
        item.front_text,
        item.example,
        [payload.get("gloss_pt_br"), payload.get("gloss_en_us")],
    )
    dense, sparse = embed_hybrid([text])
    point = PointStruct(
        id=str(item.id),
        vector=_vectors(dense[0].tolist(), sparse[0]),
        payload=payload,
    )
    await client.upsert(collection_name=name, points=[point])


async def upsert_deck(
    session: AsyncSession, deck: Deck, collection: str | None = None
) -> None:
    """Upsert de um deck no Qdrant (título, descrição e itens)."""
    name = collection or await ensure_collection()
    items = list(
        await session.scalars(
            select(Item)
            .join(DeckItem, DeckItem.item_id == Item.id)
            .where(DeckItem.deck_id == deck.id)
            .order_by(Item.order_index)
        )
    )
    item_payloads = [
        await _build_item_payload(session, item, deck.target_language) for item in items
    ]
    payload = {
        "deck_id": str(deck.id),
        "target_language": deck.target_language,
        "level": deck.level,
        "title": deck.title,
        "description": deck.description,
        "item_count": len(items),
        "is_official": deck.is_official,
        "user_id": str(deck.user_id) if deck.user_id else None,
        "owner_user_id": str(deck.user_id) if deck.user_id else None,
        "items": item_payloads,
    }
    text = _embedding_text(
        deck.title, deck.description, [item.front_text for item in items]
    )
    dense, sparse = embed_hybrid([text])
    point = PointStruct(
        id=str(deck.id),
        vector=_vectors(dense[0].tolist(), sparse[0]),
        payload=payload,
    )
    await get_qdrant_client().upsert(collection_name=name, points=[point])


async def delete_item(entity_id: uuid.UUID) -> None:
    await get_qdrant_client().delete(
        collection_name=await active_collection(),
        points_selector=models.PointIdsList(points=[str(entity_id)]),
    )


async def delete_deck(entity_id: uuid.UUID) -> None:
    await delete_item(entity_id)


async def sync_outbox(session: AsyncSession, batch_size: int = 100) -> int:
    """Processa eventos pendentes do outbox e aplica no Qdrant.

    Devolve quantos eventos foram processados com sucesso. Erro transitório
    (Qdrant fora, modelo ausente) fica registrado no evento para nova tentativa:
    o evento nunca é descartado, só reprocessado.
    """
    events = list(
        await session.scalars(
            select(ContentOutbox)
            .where(ContentOutbox.processed_at.is_(None))
            .order_by(ContentOutbox.created_at)
            .limit(batch_size)
        )
    )
    if not events:
        return 0

    processed = 0
    for event in events:
        try:
            if event.event_type == OutboxEventType.ITEM_UPSERT:
                item = await session.get(Item, event.entity_id)
                if item:
                    await upsert_item(session, item, event.target_language)
            elif event.event_type == OutboxEventType.ITEM_DELETE:
                await delete_item(event.entity_id)
            elif event.event_type == OutboxEventType.DECK_UPSERT:
                deck = await session.get(Deck, event.entity_id)
                if deck:
                    await upsert_deck(session, deck)
            elif event.event_type == OutboxEventType.DECK_DELETE:
                await delete_deck(event.entity_id)
            event.processed_at = utcnow()
            processed += 1
        except Exception as exc:  # noqa: BLE001 - um evento ruim não para o lote
            # Nunca descarta o evento: o índice pode ser reconstruído, mas o
            # evento é a única pista do que mudou. Fica para a próxima rodada.
            event.attempts += 1
            event.last_error = str(exc)[:500]
            logger.warning("Outbox %s falhou (%s): %s", event.id, event.attempts, exc)
        await session.flush()
    await session.commit()
    return processed


async def reindex_all(session: AsyncSession) -> int:
    """Reindexação completa blue/green.

    Cria uma coleção nova, popula itens e decks nela e só então troca o alias
    ativo. A busca continua respondendo na coleção antiga até a troca.
    """
    client = get_qdrant_client()
    new_collection = f"{COLLECTION_NAME}_{int(datetime.now(UTC).timestamp())}"
    await ensure_collection(new_collection)

    items = list(
        await session.scalars(
            select(Item)
            .join(Lesson, Lesson.id == Item.lesson_id)
            .join(Unit, Unit.id == Lesson.unit_id)
            .where(Unit.is_published.is_(True), Lesson.is_published.is_(True))
            .order_by(Item.order_index)
        )
    )
    for item in items:
        lesson = await session.get(Lesson, item.lesson_id)
        unit = await session.get(Unit, lesson.unit_id) if lesson else None
        await upsert_item(
            session, item, unit.target_language if unit else "es", collection=new_collection
        )

    decks = list(await session.scalars(select(Deck).where(Deck.is_official.is_(True))))
    for deck in decks:
        await upsert_deck(session, deck, collection=new_collection)

    operations: list[Any] = []
    current = await _alias_target()
    if current:
        operations.append(DeleteAliasOperation(delete_alias=DeleteAlias(alias_name=ALIAS_NAME)))
    operations.append(
        CreateAliasOperation(
            create_alias=CreateAlias(
                collection_name=new_collection, alias_name=ALIAS_NAME
            )
        )
    )
    await client.update_collection_aliases(change_aliases_operations=operations)
    logger.info("Alias %s agora aponta para %s.", ALIAS_NAME, new_collection)
    return len(items) + len(decks)


async def outbox_worker_loop(stop: Any) -> None:
    """Laço do worker: drena o outbox em intervalos, sem derrubar a API."""
    import asyncio

    interval = max(5.0, settings.qdrant_sync_interval_seconds)
    logger.info("Worker do Qdrant iniciado (intervalo %.0fs).", interval)
    while not stop.is_set():
        try:
            factory = get_session_factory()
            async with factory() as session:
                processed = await sync_outbox(session)
            if processed:
                logger.info("%d evento(s) sincronizados no Qdrant.", processed)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - o laço não pode morrer
            logger.exception("Erro no worker do Qdrant")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=interval)
    logger.info("Worker do Qdrant encerrado.")


def start_outbox_worker() -> tuple[Any, Any] | None:
    """Cria a tarefa do worker quando o Qdrant está ligado e não é teste."""
    import asyncio

    if not settings.qdrant_enabled or settings.app_env == "test":
        return None
    stop = asyncio.Event()
    task = asyncio.create_task(outbox_worker_loop(stop), name="qdrant-outbox-worker")
    return task, stop


async def stop_outbox_worker(handle: tuple[Any, Any] | None) -> None:
    import asyncio

    if handle is None:
        return
    task, stop = handle
    stop.set()
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await task
