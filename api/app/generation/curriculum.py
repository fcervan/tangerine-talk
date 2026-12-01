"""Importação de currículo: arquivo, texto colado ou URL.

A extração é local e determinística. O outline pode vir de um LLM (quando o
usuário já configurou a rota de texto), mas sempre há um outline heurístico de
reserva — a importação nunca falha por causa do provedor.

Segurança da URL (SSRF): só http/https, resolução de DNS conferida, IP
privado/loopback/link-local/metadata bloqueado, até 3 redirecionamentos, 10 s de
timeout e 5 MB. Sem cookies, sem autenticação e sem executar JavaScript.
"""

from __future__ import annotations

import asyncio
import io
import ipaddress
import json
import re
import socket
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Literal
from urllib.parse import urlparse

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from ..providers.client import chat_with_fallback
from .blueprints import EXERCISES_PER_LESSON, LESSONS_PER_UNIT
from .prompts import curriculum_outline_prompt
from .schemas import CurriculumOutline, UnitDraft

MAX_BYTES = 5 * 1024 * 1024
MAX_URL_REDIRECTS = 3
URL_TIMEOUT_SECONDS = 10.0
MAX_EXTRACTED_CHARS = 200_000
UNITS_IN_OUTLINE = 5
ALLOWED_CONTENT_TYPES = ("text/html", "text/plain", "application/pdf")

# Destinos que nunca podem ser buscados, mesmo se a resolução mudar.
BLOCKED_HOSTS = frozenset(
    {
        "localhost",
        "metadata.google.internal",
        "metadata",
    }
)
BLOCKED_HOST_SUFFIXES = (".localhost", ".internal", ".local")

_BLOCK_TAGS = frozenset(
    {
        "p", "div", "section", "article", "header", "footer", "li", "tr", "br",
        "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "table",
    }
)
_SKIP_TAGS = frozenset({"script", "style", "noscript", "svg", "iframe", "template"})
_HEADING_TAGS = {"h1": 1, "h2": 2, "h3": 3}

_HEADING_RE = re.compile(
    r"^\s*(?:#{1,3}\s+|(?:unidade|módulo|modulo|capítulo|capitulo|lição|licao|"
    r"unit|chapter|lesson|parte|section)\s+\d+[\).:\-–—\s])",
    re.IGNORECASE,
)
_SPACES_RE = re.compile(r"[ \t]+")
_MANY_NEWLINES_RE = re.compile(r"\n{3,}")


class CurriculumError(ValueError):
    """Entrada inválida ou inacessível, com mensagem pronta para a UI."""


@dataclass
class ExtractedDocument:
    text: str
    title: str | None = None
    content_type: str | None = None
    size_bytes: int | None = None
    source_url: str | None = None
    warnings: list[str] = field(default_factory=list)


class _TextExtractor(HTMLParser):
    """Extrai texto legível e títulos sem dependências externas."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title: str | None = None
        self.headings: list[str] = []
        self._skip_depth = 0
        self._in_title = False
        self._current_heading: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if tag == "title":
            self._in_title = True
            return
        if tag in _HEADING_TAGS:
            self._current_heading = []
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1
            return
        if tag == "title":
            self._in_title = False
            return
        if tag in _HEADING_TAGS and self._current_heading is not None:
            heading = _SPACES_RE.sub(" ", "".join(self._current_heading)).strip()
            if heading:
                self.headings.append(heading)
            self._current_heading = None
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        if self._in_title:
            self.title = _SPACES_RE.sub(" ", data).strip() or self.title
            return
        if self._current_heading is not None:
            self._current_heading.append(data)
        self.parts.append(data)

    @property
    def text(self) -> str:
        raw = "".join(self.parts).replace("\r\n", "\n").replace("\r", "\n")
        lines = [_SPACES_RE.sub(" ", line).strip() for line in raw.split("\n")]
        return _MANY_NEWLINES_RE.sub("\n\n", "\n".join(lines)).strip()


def _truncate(text: str, warnings: list[str]) -> str:
    if len(text) <= MAX_EXTRACTED_CHARS:
        return text
    warnings.append(
        f"O material tem {len(text)} caracteres; usamos os primeiros "
        f"{MAX_EXTRACTED_CHARS}."
    )
    return text[:MAX_EXTRACTED_CHARS]


def _clean_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return _MANY_NEWLINES_RE.sub("\n\n", normalized).strip()


def extract_pasted(text: str) -> ExtractedDocument:
    cleaned = _clean_text(text)
    if len(cleaned) < 40:
        raise CurriculumError(
            "O texto é curto demais para montar um programa (mínimo 40 caracteres)."
        )
    warnings: list[str] = []
    return ExtractedDocument(text=_truncate(cleaned, warnings), warnings=warnings)


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8", "utf-16", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _pdf_text(data: bytes, warnings: list[str]) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - dependência obrigatória
        raise CurriculumError("Leitura de PDF não está disponível no servidor.") from exc

    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "") for page in reader.pages]
    except Exception as exc:  # noqa: BLE001 - PDF inválido vem de várias formas
        raise CurriculumError("Não consegui ler este PDF. Tente outro arquivo.") from exc

    text = _clean_text("\n\n".join(pages))
    if not text:
        warnings.append(
            "O PDF parece ser digitalizado (imagem). Envie o texto colado ou um "
            "arquivo pesquisável."
        )
    return text


def _docx_text(data: bytes) -> str:
    try:
        import docx
    except ImportError as exc:  # pragma: no cover - dependência obrigatória
        raise CurriculumError("Leitura de DOCX não está disponível no servidor.") from exc

    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise CurriculumError("Não consegui ler este DOCX. Tente outro arquivo.") from exc

    paragraphs = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            paragraphs.append(" | ".join(cell.text for cell in row.cells))
    return _clean_text("\n".join(paragraphs))


def extract_file(filename: str, content_type: str | None, data: bytes) -> ExtractedDocument:
    if len(data) > MAX_BYTES:
        raise CurriculumError("Arquivo maior que 5 MB. Envie um material menor.")
    if not data:
        raise CurriculumError("Arquivo vazio.")

    name = (filename or "").lower()
    warning_list: list[str] = []
    if name.endswith(".pdf") or content_type == "application/pdf":
        text = _pdf_text(data, warning_list)
    elif name.endswith(".docx") or content_type in {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }:
        text = _docx_text(data)
    elif name.endswith((".txt", ".md", ".markdown")) or (content_type or "").startswith("text/"):
        text = _clean_text(_decode_text(data))
    else:
        raise CurriculumError("Formato não aceito. Envie PDF, DOCX, TXT ou MD.")

    if len(text) < 40:
        warning_list.append("O arquivo tem pouco texto extraído.")
    return ExtractedDocument(
        text=_truncate(text, warning_list),
        title=filename,
        content_type=content_type,
        size_bytes=len(data),
        warnings=warning_list,
    )


def _is_blocked_ip(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def validate_public_url(url: str) -> str:
    """Valida esquema/host e resolve o DNS, recusando destinos internos."""

    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise CurriculumError("Use uma URL http:// ou https://.")
    if not parsed.hostname:
        raise CurriculumError("URL sem endereço.")
    host = parsed.hostname.lower().rstrip(".")
    if host in BLOCKED_HOSTS or host.endswith(BLOCKED_HOST_SUFFIXES):
        raise CurriculumError("Este endereço não pode ser acessado.")
    if host.replace(".", "").isdigit():
        # IP literal: valida direto, sem DNS.
        if _is_blocked_ip(host):
            raise CurriculumError("Este endereço não pode ser acessado.")
        return url

    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise CurriculumError("Não consegui resolver o endereço informado.") from exc

    addresses = {str(info[4][0]) for info in infos}
    if not addresses or any(_is_blocked_ip(address) for address in addresses):
        raise CurriculumError("Este endereço não pode ser acessado.")
    return url


async def extract_url(url: str) -> ExtractedDocument:
    """Busca e extrai o conteúdo principal, seguindo redirecionamentos com limites."""

    current = validate_public_url(url)
    warnings: list[str] = []
    async with httpx.AsyncClient(timeout=URL_TIMEOUT_SECONDS, follow_redirects=False) as client:
        for _ in range(MAX_URL_REDIRECTS + 1):
            validate_public_url(current)
            try:
                async with client.stream("GET", current) as response:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location")
                        if not location:
                            raise CurriculumError("O site redirecionou sem informar o destino.")
                        current = str(response.url.join(location))
                        continue
                    if response.status_code != 200:
                        raise CurriculumError(
                            "Não foi possível ler esta URL "
                            f"(HTTP {response.status_code}). Cole o texto ou envie o arquivo."
                        )

                    content_type = (
                        (response.headers.get("content-type") or "").split(";")[0].strip()
                    )
                    if content_type and not any(
                        content_type.startswith(allowed) for allowed in ALLOWED_CONTENT_TYPES
                    ):
                        raise CurriculumError(
                            "O endereço não devolveu texto, HTML ou PDF legível."
                        )

                    declared = response.headers.get("content-length")
                    if declared and declared.isdigit() and int(declared) > MAX_BYTES:
                        raise CurriculumError("A página é maior que 5 MB.")

                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_bytes():
                        total += len(chunk)
                        if total > MAX_BYTES:
                            raise CurriculumError("A página é maior que 5 MB.")
                        chunks.append(chunk)
                    body = b"".join(chunks)
                    break
            except httpx.HTTPError as exc:
                raise CurriculumError(
                    "Não foi possível acessar a URL. Cole o texto ou envie o arquivo."
                ) from exc
        else:
            raise CurriculumError("Redirecionamentos demais ao abrir a URL.")

    if content_type == "application/pdf" or current.lower().endswith(".pdf"):
        text = _pdf_text(body, warnings)
        title = urlparse(current).path.rsplit("/", 1)[-1] or current
    else:
        parser = _TextExtractor()
        try:
            parser.feed(_decode_text(body))
        except Exception:  # noqa: BLE001 - HTML malformado ainda pode ter texto
            warnings.append("O HTML tinha problemas; extraí o texto possível.")
        text = _clean_text(parser.text)
        if content_type == "text/plain":
            text = _clean_text(_decode_text(body))
        title = parser.title or urlparse(current).hostname or current

    if len(text) < 40:
        warnings.append(
            "Pouco texto extraído. O site pode exigir login ou bloquear leitura automática."
        )
    return ExtractedDocument(
        text=_truncate(text, warnings),
        title=title,
        content_type=content_type or None,
        size_bytes=len(body),
        source_url=current,
        warnings=warnings,
    )


def _section_titles(text: str) -> list[str]:
    titles: list[str] = []
    for line in text.splitlines():
        candidate = line.strip()
        if not candidate or len(candidate) > 120:
            continue
        if _HEADING_RE.match(candidate):
            titles.append(re.sub(r"^#{1,3}\s+", "", candidate).strip())
    return titles


def _slug(index: int) -> str:
    return f"curriculum-{index + 1}"


def _title_from_filename(filename: str) -> str:
    """Nome de arquivo vira título legível: sem extensão nem separadores."""

    stem = filename.rsplit("/", 1)[-1]
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", stem)
    words = [word for word in re.split(r"[-_.\s]+", stem) if word]
    if not words:
        return ""
    titled = " ".join(word[:1].upper() + word[1:] for word in words)
    return titled[:120]


def heuristic_outline(
    document: ExtractedDocument,
    *,
    target_language: str,
    level: str,
    filename: str | None = None,
) -> CurriculumOutline:
    """Outline de reserva: 5 unidades formadas por títulos ou blocos do texto."""

    text = document.text
    headings = _section_titles(text)
    warnings = list(document.warnings)
    units: list[UnitDraft] = []

    if len(headings) >= UNITS_IN_OUTLINE:
        # Junta títulos excedentes na última unidade.
        for index in range(UNITS_IN_OUTLINE):
            title = headings[index]
            if index == UNITS_IN_OUTLINE - 1 and len(headings) > UNITS_IN_OUTLINE:
                title = f"{title} (+{len(headings) - UNITS_IN_OUTLINE} seções)"
            units.append(
                UnitDraft(
                    slug=_slug(index),
                    title=title,
                    goal=f"Estudar {title.lower()} no nível {level}.",
                    source_ref=title,
                )
            )
    else:
        # Sem títulos suficientes: divide o texto em blocos equilibrados.
        paragraphs = [chunk.strip() for chunk in re.split(r"\n\s*\n", text) if chunk.strip()]
        chunks = max(len(paragraphs), 1)
        for index in range(UNITS_IN_OUTLINE):
            start = index * chunks // UNITS_IN_OUTLINE
            end = (index + 1) * chunks // UNITS_IN_OUTLINE
            excerpt = " ".join(paragraphs[start:end])
            if not excerpt:
                start_char = index * len(text) // UNITS_IN_OUTLINE
                end_char = (index + 1) * len(text) // UNITS_IN_OUTLINE
                excerpt = text[start_char:end_char]
            title = headings[index] if index < len(headings) else f"Parte {index + 1}"
            units.append(
                UnitDraft(
                    slug=_slug(index),
                    title=title,
                    goal=f"Trabalhar o conteúdo de {title.lower()} no nível {level}.",
                    source_ref=excerpt[:200] if excerpt else title,
                )
            )
        warnings.append(
            "O material não tem títulos claros; dividimos o conteúdo em cinco partes."
        )

    if document.title and document.title != filename:
        title = document.title
    elif filename:
        title = _title_from_filename(filename)
    else:
        title = ""
    title = title or f"Currículo de {target_language}"
    return CurriculumOutline(
        title=title[:255],
        language=target_language,
        summary=f"Programa baseado no material enviado pelo usuário ({len(text)} caracteres).",
        themes=[unit.title for unit in units],
        units=units,
        warnings=warnings,
    )


def _parse_outline(raw: str) -> CurriculumOutline:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    data = json.loads(cleaned)
    return CurriculumOutline.model_validate(data)


async def build_outline(
    session: AsyncSession,
    user_id: object,
    document: ExtractedDocument,
    *,
    target_language: str,
    level: str,
    ui_language: str,
    filename: str | None = None,
) -> tuple[CurriculumOutline, Literal["llm", "heuristic"]]:
    """Tenta o LLM; se não houver provedor ou a resposta falhar, usa a heurística."""

    fallback = heuristic_outline(
        document, target_language=target_language, level=level, filename=filename
    )
    prompt = curriculum_outline_prompt(
        target_language=target_language,
        ui_language=ui_language,
        level=level,
        extracted_text=document.text,
        source_type=filename or document.source_url or "text",
    )
    result, _ = await chat_with_fallback(
        session,
        user_id,  # type: ignore[arg-type]
        "text",
        prompt.as_messages(),
        temperature=0.2,
        max_tokens=1200,
    )
    if not result.ok:
        fallback.warnings.append(
            "Outline gerado sem IA (nenhum provedor disponível). Você pode editar "
            "antes de confirmar."
        )
        return fallback, "heuristic"

    try:
        outline = _parse_outline(result.content)
    except (ValueError, json.JSONDecodeError):
        fallback.warnings.append(
            "A IA não devolveu um outline válido; usamos a divisão automática."
        )
        return fallback, "heuristic"

    if not outline.units:
        fallback.warnings.append("A IA não propôs unidades; usamos a divisão automática.")
        return fallback, "heuristic"
    outline.warnings = list(dict.fromkeys([*outline.warnings, *document.warnings]))
    return outline, "llm"


def program_totals(outline: CurriculumOutline | None, level: str) -> tuple[int, int, int]:
    """Unidades, lições e exercícios planejados (mínimo de 5 unidades)."""

    units = len(outline.units) if outline and outline.units else UNITS_IN_OUTLINE
    units = max(UNITS_IN_OUTLINE, units)
    lessons = units * LESSONS_PER_UNIT
    return units, lessons, lessons * EXERCISES_PER_LESSON


async def validate_url(url: str) -> str:
    """Wrapper assíncrono para validar sem bloquear o loop com DNS."""

    return await asyncio.to_thread(validate_public_url, url)
