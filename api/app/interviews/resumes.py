"""Currículo profissional (CV): extração de texto e estruturação do perfil.

A extração reaproveita os mesmos leitores de PDF/DOCX/TXT/MD da importação de
material de estudo. A estruturação usa o provedor de texto do usuário quando
existe; sem provedor, um extrator heurístico garante que o CV ainda seja salvo.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from ..generation.curriculum import CurriculumError, extract_file
from ..models import Resume, User
from ..providers.client import chat_with_fallback
from .schemas import ResumeProfile

MAX_TEXT_CHARS = 20_000

_SYSTEM = (
    "Você estrutura currículos profissionais em JSON. Responda apenas com um "
    "objeto JSON válido, sem comentários, com as chaves: headline (cargo-alvo "
    "ou título profissional, string), summary (resumo em 2 frases, string), "
    "skills (lista de strings), experiences (lista de objetos com company, "
    "role, period, highlights como lista de strings), education (lista de "
    "objetos com institution, degree, period), languages (lista de strings), "
    "projects (lista de strings), certifications (lista de strings). Não "
    "invente nada que não esteja no texto; campos ausentes ficam vazios."
)

_HEADINGS: dict[str, tuple[str, ...]] = {
    "skills": (
        "skills",
        "habilidades",
        "competências",
        "competencias",
        "habilidades e competências",
        "technical skills",
    ),
    "languages": ("languages", "idiomas", "línguas", "linguas"),
    "certifications": (
        "certifications",
        "certificações",
        "certificacoes",
        "cursos",
        "certificates",
    ),
    "projects": ("projects", "projetos"),
    "experience": (
        "experience",
        "experiência",
        "experiencia",
        "experiência profissional",
        "experiencia profissional",
        "professional experience",
    ),
    "education": (
        "education",
        "formação",
        "formacao",
        "formação acadêmica",
        "formacao academica",
        "education",
    ),
}


class ResumeError(ValueError):
    """Entrada de CV inválida, com mensagem pronta para a UI."""


def extract_upload_text(filename: str, content_type: str | None, data: bytes) -> str:
    try:
        doc = extract_file(filename, content_type, data)
    except CurriculumError as exc:
        raise ResumeError(str(exc)) from exc
    return doc.text


def extract_text_input(text: str) -> str:
    cleaned = (text or "").strip()
    if len(cleaned) < 40:
        raise ResumeError("O texto do currículo é curto demais (mínimo 40 caracteres).")
    if len(cleaned) > MAX_TEXT_CHARS:
        cleaned = cleaned[:MAX_TEXT_CHARS]
    return cleaned


def _strip_markdown(line: str) -> str:
    line = re.sub(r"^[#>*\-\u2022\u2023\u25cf\u25aa\u00b7]+\s*", "", line.strip())
    return line.strip()


def heuristic_profile(text: str) -> dict[str, Any]:
    """Extrator de reserva: título, resumo e seções por palavra-chave."""
    lines = [line.strip() for line in text.replace("\r", "\n").split("\n")]
    non_empty = [line for line in lines if line]
    headline = non_empty[0][:160] if non_empty else ""
    summary = " ".join(non_empty[:3])[:600]

    section: str | None = None
    buckets: dict[str, list[str]] = {key: [] for key in _HEADINGS}
    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            continue
        lowered = stripped.lower().rstrip(":")
        heading_match = next(
            (
                key
                for key, names in _HEADINGS.items()
                if lowered in names
                or (
                    len(lowered) <= 30
                    and any(lowered.startswith(n) for n in names)
                    and ":" in stripped
                )
            ),
            None,
        )
        if heading_match:
            section = heading_match
            continue
        if section:
            item = _strip_markdown(stripped)
            if item:
                buckets[section].append(item)

    def simple_list(key: str, limit: int = 12) -> list[str]:
        values: list[str] = []
        for item in buckets[key]:
            for part in re.split(r"[,;•|]", item):
                part = part.strip()
                if 1 < len(part) <= 80 and part not in values:
                    values.append(part)
            if len(values) >= limit:
                break
        return values[:limit]

    experiences: list[dict[str, Any]] = []
    for item in buckets["experience"][:6]:
        experiences.append(
            {"company": "", "role": item[:120], "period": "", "highlights": [item[:300]]}
        )
    education = [
        {"institution": item[:120], "degree": "", "period": ""} for item in buckets["education"][:4]
    ]
    return ResumeProfile.model_validate(
        {
            "headline": headline,
            "summary": summary,
            "skills": simple_list("skills", 20),
            "experiences": experiences,
            "education": education,
            "languages": simple_list("languages", 8),
            "projects": buckets["projects"][:6],
            "certifications": simple_list("certifications", 10),
        }
    ).model_dump()


def _parse_json_object(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start : end + 1])
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


async def build_profile(session: AsyncSession, user: User, text: str) -> dict[str, Any]:
    """Estrutura o CV com o LLM do usuário; qualquer falha cai na heurística."""
    messages = [
        {"role": "system", "content": _SYSTEM},
        {"role": "user", "content": text[:12_000]},
    ]
    try:
        result, _tried = await chat_with_fallback(
            session, user.id, "chat", messages, temperature=0.1, max_tokens=1600
        )
    except Exception:  # noqa: BLE001 - provedor fora do ar não impede salvar o CV
        result = None
    if result is not None and result.ok and result.content:
        data = _parse_json_object(result.content)
        if data is not None:
            try:
                return ResumeProfile.model_validate(data).model_dump()
            except Exception:  # noqa: BLE001 - JSON fora do esquema cai na heurística
                pass
    return heuristic_profile(text)


async def deactivate_others(session: AsyncSession, user_id: uuid.UUID, keep_id: Any = None) -> None:
    stmt = update(Resume).where(Resume.user_id == user_id)
    if keep_id is not None:
        stmt = stmt.where(Resume.id != keep_id)
    await session.execute(stmt.values(is_active=False))


def resume_to_dict(row: Resume) -> dict[str, Any]:
    profile = ResumeProfile.model_validate(row.profile or {}).model_dump()
    return {
        "id": str(row.id),
        "title": row.title,
        "language": row.language,
        "source": row.source,
        "original_filename": row.original_filename,
        "size_bytes": row.size_bytes,
        "raw_text": row.raw_text,
        "profile": profile,
        "is_active": row.is_active,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }
