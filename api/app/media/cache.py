"""Cache de imagens em disco.

Cada imagem vira um arquivo `<hash>.<png|jpg>` com um `<hash>.json` de
metadados (tipo do arquivo e data). O hash é determinístico: mesmo prompt,
tamanho e modelo → mesmo arquivo, sem chamar o provedor de novo.

O cache tem limite de tamanho: quando passa do teto, as imagens mais antigas
são apagadas.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ..config import settings

IMAGE_SUFFIXES: tuple[str, ...] = (".png", ".jpg")
META_SUFFIX = ".json"


@dataclass(frozen=True, slots=True)
class CachedImage:
    """Uma imagem guardada em disco."""

    hash: str
    path: Path
    content_type: str
    size: int


def image_hash(prompt: str, size: str, model: str) -> str:
    """Hash determinístico de (prompt, tamanho, modelo)."""
    digest = hashlib.sha256()
    digest.update(prompt.encode("utf-8"))
    digest.update(b"\x00")
    digest.update(size.encode("utf-8"))
    digest.update(b"\x00")
    digest.update(model.encode("utf-8"))
    return digest.hexdigest()[:40]


def images_dir() -> Path:
    """Diretório das imagens (criado sob demanda)."""
    path = Path(settings.media_dir) / "images"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _suffix(content_type: str) -> str:
    """Extensão do arquivo conforme o tipo do conteúdo."""
    return ".jpg" if "jpeg" in content_type.lower() else ".png"


def image_path(image_hash: str, content_type: str = "image/png") -> Path:
    return images_dir() / f"{image_hash}{_suffix(content_type)}"


def meta_path(image_hash: str) -> Path:
    return images_dir() / f"{image_hash}{META_SUFFIX}"


def _content_type(meta_file: Path) -> str:
    if not meta_file.is_file():
        return "image/png"
    try:
        data = json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "image/png"
    value = data.get("content_type")
    return value if isinstance(value, str) and value else "image/png"


def read(image_hash: str) -> CachedImage | None:
    """Lê a imagem do cache. `None` quando ainda não foi gerada."""
    content_type = _content_type(meta_path(image_hash))
    path = image_path(image_hash, content_type)
    if not path.is_file():
        # O provedor pode ter mudado o tipo entre versões: procura o outro.
        for suffix in IMAGE_SUFFIXES:
            candidate = images_dir() / f"{image_hash}{suffix}"
            if candidate.is_file():
                path = candidate
                break
        else:
            return None
    return CachedImage(
        hash=image_hash,
        path=path,
        content_type=content_type,
        size=path.stat().st_size,
    )


def write(image_hash: str, data: bytes, content_type: str = "image/png") -> CachedImage:
    """Guarda a imagem no cache (escrita atômica)."""
    path = image_path(image_hash, content_type)
    temporary = path.with_suffix(".part")
    temporary.write_bytes(data)
    temporary.replace(path)
    meta_path(image_hash).write_text(
        json.dumps(
            {
                "content_type": content_type,
                "created_at": datetime.now(UTC).isoformat(),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return CachedImage(
        hash=image_hash,
        path=path,
        content_type=content_type,
        size=len(data),
    )


def prune(max_mb: int | None = None) -> int:
    """Apaga as imagens mais antigas até o cache caber no limite.

    Devolve quantos arquivos foram removidos.
    """
    limit_mb = max_mb if max_mb is not None else settings.image_cache_max_mb
    limit_bytes = max(0, limit_mb) * 1024 * 1024
    files = sorted(_image_files(), key=lambda item: item.stat().st_mtime)
    total = sum(item.stat().st_size for item in files)
    removed = 0
    while total > limit_bytes and files:
        oldest = files.pop(0)
        try:
            total -= oldest.stat().st_size
            oldest.unlink()
            meta_path(oldest.stem).unlink(missing_ok=True)
            removed += 1
        except OSError:
            continue
    return removed


def usage_bytes() -> int:
    """Espaço usado pelo cache de imagens."""
    total = 0
    for item in _image_files():
        try:
            total += item.stat().st_size
        except OSError:
            continue
    return total


def clear() -> None:
    """Remove todas as imagens do cache (usado nos testes)."""
    for item in _image_files():
        try:
            item.unlink()
            meta_path(item.stem).unlink(missing_ok=True)
        except OSError:
            continue


def _image_files() -> list[Path]:
    """Todos os arquivos de imagem do cache."""
    files: list[Path] = []
    for suffix in IMAGE_SUFFIXES:
        files.extend(images_dir().glob(f"*{suffix}"))
    return files


def safe_hash(value: str) -> str:
    """Normaliza o hash vindo da URL (só hex, tamanho fixo)."""
    cleaned = "".join(char for char in value.lower() if char in "0123456789abcdef")
    return cleaned if len(cleaned) == 40 else ""
