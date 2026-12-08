"""Grounding do tutor no conteúdo da trilha (Qdrant).

Antes de responder, o tutor busca itens de vocabulário e regras relacionados à
pergunta e injeta um bloco curto de contexto. É **opcional por desenho**: sem
Qdrant, sem modelo de embedding ou com timeout, devolve `None` e a conversa
segue exatamente como antes.
"""

from __future__ import annotations

import asyncio
import logging

from ..config import settings
from ..models import User
from ..qdrant.search import search_content

logger = logging.getLogger(__name__)

_MAX_CHARS = 1200


async def grounding_context(user: User, query: str, limit: int = 5) -> str | None:
    """Trecho de contexto da trilha para a pergunta, ou `None`."""
    if not settings.qdrant_enabled or not settings.qdrant_grounding_enabled:
        return None
    query = query.strip()
    if not query:
        return None

    try:
        hits = await asyncio.wait_for(
            search_content(
                query,
                target_language=user.target_language,
                user_id=user.id,
                limit=limit,
            ),
            timeout=min(settings.qdrant_timeout, 3.0),
        )
    except Exception as exc:  # noqa: BLE001 - grounding nunca derruba o tutor
        logger.debug("Grounding indisponível: %s", exc)
        return None

    lines: list[str] = []
    for hit in hits:
        payload = hit.payload
        front = payload.get("front_text") or payload.get("title")
        if not front:
            continue
        gloss = payload.get("gloss_pt_br") or payload.get("gloss_en_us")
        example = payload.get("example")
        detail = f"- {front}"
        if gloss:
            detail += f" ({gloss})"
        if example:
            detail += f" · exemplo: {example}"
        lines.append(detail)

    if not lines:
        return None
    text = "\n".join(lines)[:_MAX_CHARS]
    return (
        "Contexto da trilha do aluno (use apenas se ajudar na resposta; "
        "não invente além dele):\n" + text
    )
