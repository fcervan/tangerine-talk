"""Rotas de perfil, membros e convites."""

from __future__ import annotations

import contextlib
import uuid
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.cookies import clear_auth_cookies
from ..auth.deps import CurrentUser, OwnerUser, SessionDep
from ..auth.schemas import (
    DeleteMeIn,
    InferenceCredentialIn,
    InviteCreated,
    InviteIn,
    InviteOut,
    LanguageAddIn,
    MemberOut,
    MeUpdateIn,
    OnboardingIn,
    OnboardingOut,
    PasswordChangeIn,
    ProviderKeyIn,
    UserLanguageOut,
    UserLanguagesOut,
    UserOut,
)
from ..config import settings
from ..generation.schemas import CurriculumOutline
from ..generation.service import create_program, deactivate_user_programs, latest_job
from ..i18n import (
    SUPPORTED_TARGET_LANGUAGES,
    base_language,
    exercise_mode,
    normalize_locale,
)
from ..interviews import recordings as interview_recordings
from ..mail import send_invite
from ..models import (
    AuthSession,
    CurriculumDocument,
    GenerationJob,
    InterviewRecording,
    InterviewSession,
    InterviewTurn,
    Invite,
    LearningProgram,
    ProviderCredential,
    ProviderRoute,
    Resume,
    User,
    UserErrorNote,
    UserExerciseAttempt,
    UserLessonProgress,
    UserNotification,
)
from ..models.base import utcnow
from ..providers.catalog import get_spec
from ..providers.routes import replace_routes, routes_by_role
from ..security.keys import encrypt_secret, mask_secret
from ..security.passwords import hash_password, verify_password
from ..security.tokens import hash_token, new_refresh_token

router = APIRouter(tags=["users"])


@router.get("/me", response_model=UserOut)
async def read_me(user: CurrentUser) -> User:
    return user


@router.patch("/me", response_model=UserOut)
async def update_me(payload: MeUpdateIn, user: CurrentUser, session: SessionDep) -> User:
    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.ui_language is not None:
        user.ui_language = payload.ui_language
    if payload.settings is not None:
        user.settings = dict(payload.settings)
    if payload.target_language is not None:
        try:
            language = normalize_locale(payload.target_language)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        studied = list(user.study_languages or [])
        same_base = any(
            item == language or item.split("-", 1)[0] == language.split("-", 1)[0]
            for item in studied
        )
        if not same_base:
            raise HTTPException(
                status_code=422,
                detail="Escolha um idioma que você estuda no onboarding.",
            )
        user.target_language = language
    await session.commit()
    return user


def _study_codes(user: User) -> list[str]:
    """Idiomas estudados normalizados; legado sem lista usa o idioma ativo."""

    codes: list[str] = []
    for raw in user.study_languages or []:
        try:
            code = normalize_locale(raw)
        except ValueError:
            continue
        if code not in codes:
            codes.append(code)
    if not codes and user.target_language:
        with contextlib.suppress(ValueError):
            codes.append(normalize_locale(user.target_language))
    return codes


async def _languages_overview(session: AsyncSession, user: User) -> UserLanguagesOut:
    """Todos os idiomas suportados, marcando os que estão habilitados."""

    studied = _study_codes(user)
    studied_bases = {base_language(code) for code in studied}
    active_base = base_language(user.target_language) if user.target_language else None

    programs = list(
        await session.scalars(
            select(LearningProgram)
            .where(
                LearningProgram.user_id == user.id,
                LearningProgram.is_active.is_(True),
            )
            .order_by(LearningProgram.created_at.desc())
        )
    )
    by_base: dict[str, LearningProgram] = {}
    for program in programs:
        by_base.setdefault(base_language(program.target_language), program)

    settings = user.settings if isinstance(user.settings, dict) else {}
    default_level = user.level or settings.get("level") or "ZERO"

    return UserLanguagesOut(
        languages=[
            UserLanguageOut(
                code=code,
                enabled=base_language(code) in studied_bases,
                active=active_base is not None
                and base_language(code) == active_base,
                level=by_base[base_language(code)].level
                if base_language(code) in by_base
                else None,
                program_status=by_base[base_language(code)].status
                if base_language(code) in by_base
                else None,
            )
            for code in SUPPORTED_TARGET_LANGUAGES
        ],
        target_language=user.target_language,
        default_level=str(default_level),
    )


@router.get("/me/languages", response_model=UserLanguagesOut)
async def list_my_languages(user: CurrentUser, session: SessionDep) -> UserLanguagesOut:
    """Idiomas suportados + quais o usuário habilitou para a trilha."""

    return await _languages_overview(session, user)


@router.post("/me/languages", response_model=UserLanguagesOut, status_code=status.HTTP_201_CREATED)
async def add_my_language(
    payload: LanguageAddIn, user: CurrentUser, session: SessionDep
) -> UserLanguagesOut:
    """Habilita um idioma novo e enfileira o programa no nível escolhido."""

    language = normalize_locale(payload.language)
    current = _study_codes(user)
    language_base = base_language(language)
    if any(base_language(code) == language_base for code in current):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Este idioma já está nos seus estudos.",
        )

    # Materializa a lista mesmo para legado que só tinha `target_language`.
    user.study_languages = [*current, language]
    if not user.target_language:
        user.target_language = language
    # Idioma adicional sempre nasce no blueprint padrão: o currículo importado
    # é de um idioma só, como no onboarding.
    await create_program(
        session,
        user_id=user.id,
        target_language=language,
        level=payload.level,
        mode="standard",
    )
    await session.commit()
    return await _languages_overview(session, user)


@router.delete("/me/languages/{language}", response_model=UserLanguagesOut)
async def remove_my_language(
    language: str, user: CurrentUser, session: SessionDep
) -> UserLanguagesOut:
    """Desabilita o idioma, para a geração e tira os exercícios da trilha."""

    try:
        target = normalize_locale(language)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    target_base = base_language(target)

    current = _study_codes(user)
    matches = [code for code in current if base_language(code) == target_base]
    if not matches:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Idioma não está nos seus estudos.",
        )
    remaining = [code for code in current if base_language(code) != target_base]
    if not remaining:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Mantenha ao menos um idioma nos seus estudos.",
        )

    user.study_languages = remaining
    if user.target_language and base_language(user.target_language) == target_base:
        user.target_language = remaining[0]
    for code in {*matches, target, target_base}:
        await deactivate_user_programs(session, user.id, code)
    await session.commit()
    return await _languages_overview(session, user)


async def _save_inference_credentials(
    session: AsyncSession, user: User, entries: list[InferenceCredentialIn]
) -> tuple[list[str], dict[str, str]]:
    """Cadastra/atualiza modelo e token de cada provedor. Devolve a cadeia criada.

    O token é cifrado (Fernet) e nunca volta para o cliente. Provedor sem token
    novo mantém a credencial anterior — só o modelo é atualizado.
    """
    chain: list[str] = []
    models: dict[str, str] = {}
    for entry in entries:
        spec = get_spec(entry.provider)
        if spec is None:
            continue
        row = await session.scalar(
            select(ProviderCredential).where(
                ProviderCredential.user_id == user.id,
                ProviderCredential.provider == entry.provider,
            )
        )
        if row is None:
            if spec.needs_key and not entry.api_key:
                # Sem token não há credencial: o provedor fica de fora da cadeia.
                continue
            row = ProviderCredential(
                user_id=user.id,
                provider=entry.provider,
                api_key_encrypted=encrypt_secret(entry.api_key) if entry.api_key else None,
                key_hint=mask_secret(entry.api_key) if entry.api_key else None,
                base_url=spec.default_base_url,
                model=entry.model or spec.default_model,
                is_active=True,
            )
            session.add(row)
        else:
            if entry.api_key:
                row.api_key_encrypted = encrypt_secret(entry.api_key)
                row.key_hint = mask_secret(entry.api_key)
            if entry.model:
                row.model = entry.model
        chain.append(entry.provider)
        models[entry.provider] = entry.model or row.model
    return chain, models


async def _save_provider_keys(
    session: AsyncSession, user: User, entries: list[ProviderKeyIn]
) -> None:
    """Cadastra/atualiza a chave de cada provedor (formato atual do onboarding).

    O token é cifrado (Fernet) e nunca volta para o cliente. Chave vazia mantém
    a que já estava cadastrada.
    """
    for entry in entries:
        spec = get_spec(entry.provider)
        if spec is None:
            continue
        row = await session.scalar(
            select(ProviderCredential).where(
                ProviderCredential.user_id == user.id,
                ProviderCredential.provider == entry.provider,
            )
        )
        if row is None:
            if spec.needs_key and not entry.api_key:
                # Sem token não há credencial: o provedor fica fora das rotas.
                continue
            row = ProviderCredential(
                user_id=user.id,
                provider=entry.provider,
                api_key_encrypted=encrypt_secret(entry.api_key) if entry.api_key else None,
                key_hint=mask_secret(entry.api_key) if entry.api_key else None,
                base_url=entry.base_url or spec.default_base_url,
                model=spec.default_model,
                is_active=True,
            )
            session.add(row)
        else:
            if entry.api_key:
                row.api_key_encrypted = encrypt_secret(entry.api_key)
                row.key_hint = mask_secret(entry.api_key)
            if entry.base_url:
                row.base_url = entry.base_url
    await session.flush()


_LEVEL_FROM_BAND = {"A1_A2": "A1", "B1_B2": "B1", "C1_C2": "C1", "NONE": "ZERO"}
_BAND_FROM_LEVEL = {
    "ZERO": "NONE",
    "A1": "A1_A2",
    "A2": "A1_A2",
    "B1": "B1_B2",
    "B2": "B1_B2",
    "C1": "C1_C2",
    "C2": "C1_C2",
}


def _topics_for_program(
    topics: list[str], document: CurriculumDocument | None
) -> list[str]:
    """No modo currículo, os temas vêm do outline aprovado."""

    if document is None or not document.outline:
        return topics
    try:
        outline = CurriculumOutline.model_validate(document.outline)
    except ValueError:
        return topics
    return [unit.title for unit in outline.units]


@router.post("/me/onboarding", response_model=OnboardingOut)
async def onboarding(
    payload: OnboardingIn, user: CurrentUser, session: SessionDep
) -> OnboardingOut:
    """Define os dois eixos de idioma, nível e meta. Pode ser refeito depois."""

    level = payload.level or _LEVEL_FROM_BAND[payload.level_band or "NONE"]
    mode = payload.program_mode or "standard"

    curriculum_document: CurriculumDocument | None = None
    if mode == "curriculum" and payload.curriculum_document_id is not None:
        curriculum_document = await session.scalar(
            select(CurriculumDocument).where(
                CurriculumDocument.id == payload.curriculum_document_id,
                CurriculumDocument.user_id == user.id,
            )
        )
        if curriculum_document is None:
            raise HTTPException(status_code=404, detail="Currículo não encontrado.")

    user.ui_language = payload.ui_language
    # Sem idioma repetido: cada um vira um programa.
    languages = list(dict.fromkeys(payload.study_languages))
    user.target_language = languages[0]
    user.study_languages = languages
    user.level = level
    user.level_band = _BAND_FROM_LEVEL[level]
    user.program_source = "curriculum" if mode == "curriculum" else "topics"
    user.program_topics = _topics_for_program(payload.program_topics, curriculum_document)

    models: dict[str, str] = {}
    if payload.model_routes is not None:
        # Formato atual: chaves por provedor + rotas por papel.
        await _save_provider_keys(session, user, payload.provider_keys)
        await replace_routes(session, user, payload.model_routes.routes)
        for role, entries in payload.model_routes.routes.items():
            if role == "text":
                for entry in entries:
                    models[entry.provider] = entry.model
    else:
        # Formato antigo: lista de provedores com modelo e token.
        chain, models = await _save_inference_credentials(
            session, user, payload.inference_credentials
        )
        if chain:
            # A ordem do cadastro é a ordem da cadeia: principal primeiro.
            user.inference_provider = chain[0]
            user.inference_fallbacks = chain[1:]
        else:
            user.inference_provider = payload.inference_provider
            user.inference_fallbacks = list(payload.inference_fallbacks)

        # O modelo escolhido no onboarding vale para a credencial do provedor principal.
        if payload.inference_model and user.inference_provider:
            row = await session.scalar(
                select(ProviderCredential).where(
                    ProviderCredential.user_id == user.id,
                    ProviderCredential.provider == user.inference_provider,
                )
            )
            if row is not None:
                row.model = payload.inference_model

    user.settings = {
        **user.settings,
        "level": level,
        "level_band": _BAND_FROM_LEVEL[level],
        "program_mode": mode,
        "daily_goal_minutes": payload.daily_goal_minutes,
        "inference_model": payload.inference_model or "",
        "inference_models": models,
    }
    user.onboarding_completed = True

    # Um programa por idioma: o primeiro usa o currículo importado; os demais
    # ficam na fila com o blueprint do nível (o currículo é de um idioma só).
    # Salvar de novo com a mesma configuração **retoma** o programa existente:
    # o que já foi gerado não é descartado.
    active = {
        program.target_language: program
        for program in await session.scalars(
            select(LearningProgram)
            .where(
                LearningProgram.user_id == user.id,
                LearningProgram.is_active.is_(True),
            )
            .order_by(LearningProgram.created_at)
        )
    }
    programs = []
    for index, language in enumerate(languages):
        program_mode = "curriculum" if index == 0 and mode == "curriculum" else "standard"
        document_id = (
            curriculum_document.id
            if program_mode == "curriculum" and curriculum_document is not None
            else None
        )
        current = active.get(language)
        if (
            current is not None
            and current.level == level
            and current.mode == program_mode
            and current.curriculum_document_id == document_id
        ):
            if current.status in {"failed", "partial"}:
                job = await latest_job(session, current.id)
                if job is not None:
                    job.status = "queued"
                    job.stage = "queued"
                    job.current_label = "Aguardando na fila"
                    job.error = None
                    job.attempts += 1
                    job.finished_at = None
                    job.heartbeat_at = None
                    job.started_at = None
                current.status = "queued"
                current.error = None
            programs.append(current)
            continue
        program, _job = await create_program(
            session,
            user_id=user.id,
            target_language=language,
            level=level,
            mode=program_mode,
            curriculum_document=curriculum_document if program_mode == "curriculum" else None,
        )
        programs.append(program)

    # Idioma removido da seleção: para de gerar e desativa o programa.
    for language in active:
        if language not in languages:
            await deactivate_user_programs(session, user.id, language)

    await session.commit()

    data = UserOut.model_validate(user).model_dump()
    data["exercise_mode"] = exercise_mode(payload.ui_language, languages[0])
    data["program_ids"] = [program.id for program in programs]
    data["active_program_id"] = programs[0].id if programs else None
    return OnboardingOut.model_validate(data)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    payload: PasswordChangeIn, user: CurrentUser, session: SessionDep
) -> Response:
    if not verify_password(user.password_hash, payload.current_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Senha atual incorreta."
        )

    user.password_hash = hash_password(payload.new_password)
    # Trocar a senha encerra todas as sessões — inclusive a atual.
    await session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    await session.commit()

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response)
    return response


@router.get("/me/export")
async def export_me(user: CurrentUser, session: SessionDep) -> JSONResponse:
    sessions = list(
        await session.scalars(
            select(AuthSession)
            .where(AuthSession.user_id == user.id)
            .order_by(AuthSession.created_at)
        )
    )
    credentials = list(
        await session.scalars(
            select(ProviderCredential)
            .where(ProviderCredential.user_id == user.id)
            .order_by(ProviderCredential.created_at)
        )
    )
    progress = list(
        await session.scalars(
            select(UserLessonProgress)
            .where(UserLessonProgress.user_id == user.id)
            .order_by(UserLessonProgress.completed_at)
        )
    )
    routes = await routes_by_role(session, user.id)
    programs = list(
        await session.scalars(
            select(LearningProgram)
            .where(LearningProgram.user_id == user.id)
            .order_by(LearningProgram.created_at)
        )
    )
    documents = list(
        await session.scalars(
            select(CurriculumDocument)
            .where(CurriculumDocument.user_id == user.id)
            .order_by(CurriculumDocument.created_at)
        )
    )
    resumes = list(
        await session.scalars(
            select(Resume).where(Resume.user_id == user.id).order_by(Resume.created_at)
        )
    )
    interviews = list(
        await session.scalars(
            select(InterviewSession)
            .where(InterviewSession.user_id == user.id)
            .order_by(InterviewSession.created_at)
        )
    )
    interview_turns = list(
        await session.scalars(
            select(InterviewTurn)
            .join(InterviewSession, InterviewSession.id == InterviewTurn.session_id)
            .where(InterviewSession.user_id == user.id)
            .order_by(InterviewTurn.session_id, InterviewTurn.seq)
        )
    )
    interview_recordings = list(
        await session.scalars(
            select(InterviewRecording).where(InterviewRecording.user_id == user.id)
        )
    )
    recordings_by_session = {rec.session_id: rec for rec in interview_recordings}
    payload = {
        "exported_at": utcnow().isoformat() + "Z",
        "profile": {
            "id": str(user.id),
            "email": user.email,
            "name": user.name,
            "role": user.role,
            "ui_language": user.ui_language,
            "target_language": user.target_language,
            "study_languages": list(user.study_languages or []),
            "level": user.level,
            "level_band": user.level_band,
            "program_source": user.program_source,
            "program_topics": list(user.program_topics or []),
            "inference_provider": user.inference_provider,
            "inference_fallbacks": list(user.inference_fallbacks or []),
            "onboarding_completed": user.onboarding_completed,
            "settings": user.settings,
            "created_at": user.created_at.isoformat(),
            "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        },
        "auth_sessions": [
            {
                "id": str(row.id),
                "created_at": row.created_at.isoformat(),
                "expires_at": row.expires_at.isoformat(),
                "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
                "ip": row.ip,
                "user_agent": row.user_agent,
            }
            for row in sessions
        ],
        # Metadados apenas: nem a chave cifrada nem a chave em claro saem daqui.
        "provider_credentials": [
            {
                "provider": row.provider,
                "key_hint": row.key_hint,
                "base_url": row.base_url,
                "model": row.model,
                "is_active": row.is_active,
                "created_at": row.created_at.isoformat(),
                "last_tested_at": row.last_tested_at.isoformat() if row.last_tested_at else None,
            }
            for row in credentials
        ],
        "model_routes": {
            role: [
                {"provider": row.provider, "model": row.model, "voice": row.voice}
                for row in rows
            ]
            for role, rows in routes.items()
        },
        "lesson_progress": [
            {
                "lesson_id": str(row.lesson_id),
                "score": row.score,
                "completed_at": row.completed_at.isoformat(),
            }
            for row in progress
        ],
        # Conteúdo personalizado: programas, material importado e outline.
        "programs": [
            {
                "id": str(row.id),
                "target_language": row.target_language,
                "level": row.level,
                "mode": row.mode,
                "status": row.status,
                "is_active": row.is_active,
                "totals": {
                    "units": row.total_units,
                    "lessons": row.total_lessons,
                    "exercises": row.total_exercises,
                },
                "created_at": row.created_at.isoformat(),
            }
            for row in programs
        ],
        "curriculum_documents": [
            {
                "id": str(row.id),
                "source_type": row.source_type,
                "source_url": row.source_url,
                "filename": row.filename,
                "content_hash": row.content_hash,
                "outline": row.outline,
                "extracted_text": row.extracted_text,
                "created_at": row.created_at.isoformat(),
            }
            for row in documents
        ],
        "resumes": [
            {
                "id": str(row.id),
                "title": row.title,
                "language": row.language,
                "source": row.source,
                "profile": row.profile,
                "raw_text": row.raw_text,
                "is_active": row.is_active,
                "created_at": row.created_at.isoformat(),
            }
            for row in resumes
        ],
        "interviews": [
            {
                "id": str(row.id),
                "target_language": row.target_language,
                "stage": row.stage,
                "mode": row.mode,
                "status": row.status,
                "score": row.score,
                "report": row.report,
                "xp_awarded": row.xp_awarded,
                "started_at": row.started_at.isoformat(),
                "ended_at": row.ended_at.isoformat() if row.ended_at else None,
                "turns": [
                    {
                        "seq": turn.seq,
                        "role": turn.role,
                        "text": turn.text,
                        "translation": turn.translation,
                    }
                    for turn in interview_turns
                    if turn.session_id == row.id
                ],
                "recording": (
                    {
                        "status": recordings_by_session[row.id].status,
                        "content_type": recordings_by_session[row.id].content_type,
                        "size_bytes": recordings_by_session[row.id].size_bytes,
                        "duration_ms": recordings_by_session[row.id].duration_ms,
                        "sha256": recordings_by_session[row.id].sha256,
                        "created_at": recordings_by_session[row.id].created_at.isoformat(),
                    }
                    if row.id in recordings_by_session
                    else None
                ),
            }
            for row in interviews
        ],
    }
    return JSONResponse(
        payload,
        headers={"Content-Disposition": 'attachment; filename="tangerine-dados.json"'},
    )


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
async def delete_me(payload: DeleteMeIn, user: CurrentUser, session: SessionDep) -> Response:
    if not verify_password(user.password_hash, payload.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Senha incorreta.")

    if user.role == "owner":
        others = await session.scalar(
            select(func.count()).select_from(User).where(User.id != user.id)
        )
        if others:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Remova os membros da instância antes de excluir a conta do owner.",
            )

    await session.execute(delete(AuthSession).where(AuthSession.user_id == user.id))
    # Os vídeos ficam em disco no volume da API; apaga junto com a conta.
    interview_recordings.remove_user_files(user.id)
    await session.execute(
        delete(InterviewRecording).where(InterviewRecording.user_id == user.id)
    )
    await session.execute(
        delete(InterviewTurn).where(
            InterviewTurn.session_id.in_(
                select(InterviewSession.id).where(InterviewSession.user_id == user.id)
            )
        )
    )
    await session.execute(
        delete(InterviewSession).where(InterviewSession.user_id == user.id)
    )
    await session.execute(delete(Resume).where(Resume.user_id == user.id))
    await session.execute(delete(GenerationJob).where(GenerationJob.user_id == user.id))
    await session.execute(
        delete(UserExerciseAttempt).where(UserExerciseAttempt.user_id == user.id)
    )
    await session.execute(delete(UserErrorNote).where(UserErrorNote.user_id == user.id))
    await session.execute(
        delete(UserNotification).where(UserNotification.user_id == user.id)
    )
    await session.execute(delete(LearningProgram).where(LearningProgram.user_id == user.id))
    await session.execute(
        delete(CurriculumDocument).where(CurriculumDocument.user_id == user.id)
    )
    await session.execute(delete(ProviderRoute).where(ProviderRoute.user_id == user.id))
    await session.execute(delete(ProviderCredential).where(ProviderCredential.user_id == user.id))
    await session.execute(delete(UserLessonProgress).where(UserLessonProgress.user_id == user.id))
    await session.execute(delete(Invite).where(Invite.created_by == user.id))
    await session.execute(
        update(Invite).where(Invite.accepted_by == user.id).values(accepted_by=None)
    )
    await session.delete(user)
    await session.commit()

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response)
    return response


@router.get("/members", response_model=list[MemberOut])
async def list_members(owner: OwnerUser, session: SessionDep) -> list[User]:
    return list(await session.scalars(select(User).order_by(User.created_at)))


@router.post("/invites", response_model=InviteCreated, status_code=status.HTTP_201_CREATED)
async def create_invite(
    payload: InviteIn,
    owner: OwnerUser,
    session: SessionDep,
) -> InviteCreated:
    email = payload.email.lower().strip()

    existing = await session.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Já existe uma conta com este e-mail.",
        )

    raw_token = new_refresh_token()
    invite = Invite(
        email=email,
        role="member",
        token_hash=hash_token(raw_token),
        expires_at=utcnow() + timedelta(days=settings.invite_ttl_days),
        created_by=owner.id,
    )
    session.add(invite)
    await session.commit()

    base = settings.public_base_url.rstrip("/")
    invite_url = f"{base}/convite/{raw_token}"
    sent = await send_invite(email, invite_url, invite.expires_at)
    return InviteCreated(
        invite=InviteOut.model_validate(invite),
        invite_url=invite_url,
        email_sent=sent,
    )


@router.get("/invites", response_model=list[InviteOut])
async def list_invites(owner: OwnerUser, session: SessionDep) -> list[Invite]:
    return list(await session.scalars(select(Invite).order_by(Invite.created_at.desc())))


@router.delete("/invites/{invite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invite(invite_id: uuid.UUID, owner: OwnerUser, session: SessionDep) -> Response:
    invite = await session.get(Invite, invite_id)
    if invite is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Convite não encontrado.")
    await session.delete(invite)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
