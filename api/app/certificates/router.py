"""Certificados de conclusão de nível.

Um certificado é emitido quando **todas** as lições publicadas de um nível
num idioma foram concluídas. O código impresso no documento pode ser
verificado sem login.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.deps import CurrentUser, SessionDep
from ..i18n import base_language, normalize_locale
from ..models import Certificate, Lesson, Unit, User, UserLessonProgress
from ..models.base import utcnow, uuid7
from ..models.constants import LEVELS

router = APIRouter(tags=["certificates"])


class CertificateOut(BaseModel):
    id: uuid.UUID
    language: str
    level: str
    code: str
    issued_at: datetime


class AvailableCertificateOut(BaseModel):
    language: str
    level: str


class CertificateListOut(BaseModel):
    earned: list[CertificateOut]
    available: list[AvailableCertificateOut]


class IssueIn(BaseModel):
    language: str = Field(min_length=2, max_length=35)
    level: str = Field(min_length=1, max_length=2)


class VerifyOut(BaseModel):
    valid: bool
    holder: str | None = None
    language: str | None = None
    level: str | None = None
    issued_at: datetime | None = None


async def _level_progress(
    session: AsyncSession, user_id: uuid.UUID, language: str, level: str
) -> tuple[int, int]:
    """Total de lições do nível e quantas o usuário concluiu."""
    units = list(
        await session.scalars(
            select(Unit).where(
                Unit.level == level,
                Unit.is_published.is_(True),
                Unit.target_language.in_([language, base_language(language)]),
                or_(Unit.owner_user_id.is_(None), Unit.owner_user_id == user_id),
            )
        )
    )
    if not units:
        return 0, 0
    lesson_ids = list(
        await session.scalars(
            select(Lesson.id).where(
                Lesson.unit_id.in_([unit.id for unit in units]),
                Lesson.is_published.is_(True),
            )
        )
    )
    if not lesson_ids:
        return 0, 0
    done = int(
        await session.scalar(
            select(func.count())
            .select_from(UserLessonProgress)
            .where(
                UserLessonProgress.user_id == user_id,
                UserLessonProgress.lesson_id.in_(lesson_ids),
            )
        )
        or 0
    )
    return len(lesson_ids), done


async def _available(
    session: AsyncSession, user_id: uuid.UUID, languages: list[str]
) -> list[AvailableCertificateOut]:
    result: list[AvailableCertificateOut] = []
    for language in dict.fromkeys(languages):
        for level in LEVELS:
            if level == "ZERO":
                continue
            total, done = await _level_progress(session, user_id, language, level)
            if total > 0 and done >= total:
                result.append(AvailableCertificateOut(language=language, level=level))
    return result


def _out(row: Certificate) -> CertificateOut:
    return CertificateOut(
        id=row.id,
        language=row.language,
        level=row.level,
        code=row.code,
        issued_at=row.issued_at,
    )


@router.get("/me/certificates", response_model=CertificateListOut)
async def my_certificates(user: CurrentUser, session: SessionDep) -> CertificateListOut:
    """Certificados emitidos e níveis já concluídos prontos para emitir."""
    earned = list(
        await session.scalars(
            select(Certificate)
            .where(Certificate.user_id == user.id)
            .order_by(Certificate.issued_at.desc())
        )
    )
    languages = list(user.study_languages or [])
    if user.target_language and user.target_language not in languages:
        languages.insert(0, user.target_language)
    return CertificateListOut(
        earned=[_out(row) for row in earned],
        available=await _available(session, user.id, languages),
    )


@router.post("/me/certificates", response_model=CertificateOut, status_code=201)
async def issue_certificate(
    payload: IssueIn, user: CurrentUser, session: SessionDep
) -> CertificateOut:
    """Emite (ou devolve) o certificado de um nível concluído."""
    try:
        language = normalize_locale(payload.language)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    level = payload.level.upper()
    if level not in LEVELS or level == "ZERO":
        raise HTTPException(status_code=422, detail="Nível inválido.")

    studied = list(user.study_languages or []) + [user.target_language or ""]
    if not any(
        item and base_language(item) == base_language(language) for item in studied
    ):
        raise HTTPException(status_code=422, detail="Este idioma não está em estudo.")

    existing = await session.scalar(
        select(Certificate).where(
            Certificate.user_id == user.id,
            Certificate.language == language,
            Certificate.level == level,
        )
    )
    if existing is not None:
        return _out(existing)

    total, done = await _level_progress(session, user.id, language, level)
    if total == 0 or done < total:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Conclua todas as lições do nível para emitir o certificado.",
        )

    certificate = Certificate(
        user_id=user.id,
        language=language,
        level=level,
        code=uuid7().hex[:16].upper(),
        issued_at=utcnow(),
    )
    session.add(certificate)
    await session.commit()
    return _out(certificate)


@router.get("/certificates/verify/{code}", response_model=VerifyOut)
async def verify_certificate(code: str, session: SessionDep) -> VerifyOut:
    """Verificação pública (sem login) pelo código do documento."""
    row = (
        await session.execute(
            select(Certificate, User.name)
            .join(User, User.id == Certificate.user_id)
            .where(Certificate.code == code.strip().upper())
        )
    ).first()
    if row is None:
        return VerifyOut(valid=False)
    certificate, name = row
    return VerifyOut(
        valid=True,
        holder=name,
        language=certificate.language,
        level=certificate.level,
        issued_at=certificate.issued_at,
    )
