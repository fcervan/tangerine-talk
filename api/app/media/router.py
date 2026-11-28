"""Leitura da mídia em cache.

`GET /media/images/{hash}` devolve a imagem guardada em disco. O hash é o
mesmo do cache (prompt, tamanho e modelo), então a resposta pode ser cacheada
por muito tempo. As imagens contêm só objetos do conteúdo oficial — nenhum
dado do usuário — e por isso o acesso é público.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from . import cache as media_cache

router = APIRouter(prefix="/media", tags=["media"])


@router.get("/images/{image_hash}")
def media_image(image_hash: str) -> Response:
    """Serve a imagem do cache. 404 quando o hash não existe."""
    normalized = media_cache.safe_hash(image_hash)
    if not normalized:
        raise HTTPException(status_code=404, detail="Mídia não encontrada.")
    cached = media_cache.read(normalized)
    if cached is None:
        raise HTTPException(status_code=404, detail="Mídia não encontrada.")
    return Response(
        content=cached.path.read_bytes(),
        media_type=cached.content_type,
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "ETag": f'"{normalized}"',
        },
    )
