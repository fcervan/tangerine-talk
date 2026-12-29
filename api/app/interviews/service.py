"""Motor das entrevistas: progresso, roteiros, fala (TTS) e relatório.

Os estágios 0 e 1 são determinísticos: a fala do entrevistador vem de
`scripts.py` (nada de LLM por turno) e a avaliação compara a resposta do aluno
com as respostas aceitas usando a mesma regra dos exercícios (`scoring.py`).
Os estágios 2–4 (currículo, vaga e aberta) geram o roteiro uma vez com o
provedor de texto do usuário (`generative.py`) e seguem o mesmo fluxo de
turnos e relatório determinístico.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..gamification import service as gamification_service
from ..i18n import base_language, normalize_locale
from ..models import (
    Exercise,
    InterviewSession,
    InterviewTurn,
    Item,
    Lesson,
    Resume,
    Unit,
    User,
    UserExerciseAttempt,
    UserLessonProgress,
)
from ..providers.client import resolve_chain, tts_with_fallback
from ..providers.speech_text import spoken_text_for_tts
from ..tutor.scoring import answers_equivalent, normalize
from . import generative
from .scripts import Script, ScriptStep, script_for, translate

XP_PER_INTERVIEW = 40
INTERVIEW_PASS_SCORE = 60
STAGE1_MIN_ITEMS = 15
ADVANCED_LEVELS = frozenset({"B1", "B2", "C1", "C2"})
STAGE_MODES: dict[int, str] = {0: "vocab", 1: "vocab", 2: "resume", 3: "job", 4: "open"}
MAX_STAGE = 4
MIN_JOB_DESCRIPTION = 30


class InterviewError(ValueError):
    """Erro de regra com mensagem pronta para a UI."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def language_base(language: str | None) -> str:
    if not language:
        return ""
    try:
        return base_language(normalize_locale(language))
    except ValueError:
        return language.split("-", 1)[0].lower()


def _user_level(user: User) -> str:
    level = user.level or (user.settings or {}).get("level") or ""
    return str(level).upper()


@dataclass(slots=True)
class LearnedVocabulary:
    items: list[str]
    completed_lessons: int


async def learned_vocabulary(
    session: AsyncSession, user_id: uuid.UUID, target_language: str
) -> LearnedVocabulary:
    """Itens que o aluno já acertou (ou revisou em carta) no idioma estudado."""
    base = language_base(target_language)
    prefix = f"{base}%"

    rows = await session.execute(
        select(Item.front_text)
        .join(Exercise, Exercise.item_id == Item.id)
        .join(UserExerciseAttempt, UserExerciseAttempt.exercise_id == Exercise.id)
        .join(Lesson, Lesson.id == Item.lesson_id)
        .join(Unit, Unit.id == Lesson.unit_id)
        .where(
            UserExerciseAttempt.user_id == user_id,
            Unit.target_language.like(prefix),
            or_(
                UserExerciseAttempt.is_correct.is_(True),
                UserExerciseAttempt.score >= 60,
            ),
        )
    )
    seen: dict[str, str] = {}
    for (text,) in rows:
        cleaned = (text or "").strip()
        if cleaned and normalize(cleaned) not in seen:
            seen[normalize(cleaned)] = cleaned

    completed = await session.scalar(
        select(func.count(func.distinct(UserLessonProgress.lesson_id)))
        .select_from(UserLessonProgress)
        .join(Lesson, Lesson.id == UserLessonProgress.lesson_id)
        .join(Unit, Unit.id == Lesson.unit_id)
        .where(
            UserLessonProgress.user_id == user_id,
            Unit.target_language.like(prefix),
        )
    )
    return LearnedVocabulary(items=list(seen.values()), completed_lessons=int(completed or 0))


def stage_unlocked(
    stage: int, vocab: LearnedVocabulary, user: User, *, has_resume: bool = False
) -> bool:
    if stage <= 0:
        return True
    if stage == 1:
        return (
            len(vocab.items) >= STAGE1_MIN_ITEMS
            or vocab.completed_lessons >= 1
            or _user_level(user) in ADVANCED_LEVELS
        )
    if stage in (2, 3):
        return has_resume
    if stage == 4:
        return stage_unlocked(1, vocab, user)
    return False


def stage_key(stage: int) -> str:
    return {
        0: "first_words",
        1: "introduction",
        2: "resume_interview",
        3: "job_interview",
        4: "open_interview",
    }.get(stage, f"stage_{stage}")


def question_count(row: InterviewSession) -> int | None:
    """Quantas perguntas o roteiro (fixo ou gerado) tem para a UI de progresso."""
    state = row.script or {}
    if row.mode == "vocab":
        script = script_for(row.stage, language_base(row.target_language))
        return len(script.steps) if script is not None else None
    prompts = state.get("prompts")
    if isinstance(prompts, list) and prompts:
        return len(prompts)
    return None


async def progress_meta(session: AsyncSession, user: User) -> dict[str, Any]:
    target = user.target_language or ""
    vocab = (
        await learned_vocabulary(session, user.id, target) if target else LearnedVocabulary([], 0)
    )
    has_resume = (
        await session.scalar(
            select(Resume.id).where(Resume.user_id == user.id, Resume.is_active.is_(True)).limit(1)
        )
    ) is not None
    stage1_open = stage_unlocked(1, vocab, user)
    stages = [
        {
            "stage": 0,
            "key": stage_key(0),
            "unlocked": True,
            "available": script_for(0, language_base(target)) is not None,
            "requires_cv": False,
        },
        {
            "stage": 1,
            "key": stage_key(1),
            "unlocked": stage1_open,
            "available": script_for(1, language_base(target)) is not None,
            "requires_cv": False,
        },
        {
            "stage": 2,
            "key": stage_key(2),
            "unlocked": has_resume,
            "available": True,
            "requires_cv": True,
        },
        {
            "stage": 3,
            "key": stage_key(3),
            "unlocked": has_resume,
            "available": True,
            "requires_cv": True,
        },
        {
            "stage": 4,
            "key": stage_key(4),
            "unlocked": stage1_open,
            "available": True,
            "requires_cv": False,
        },
    ]
    return {
        "target_language": target,
        "ui_language": user.ui_language,
        "level": _user_level(user) or None,
        "learned_items": len(vocab.items),
        "learned_sample": vocab.items[:12],
        "completed_lessons": vocab.completed_lessons,
        "stages": stages,
        "xp_reward": XP_PER_INTERVIEW,
        "next_stage_hint": (
            None if stage1_open else {"stage": 1, "items_needed": STAGE1_MIN_ITEMS}
        ),
    }


# ── TTS com cache em disco ──────────────────────────────────────────────────


def _tts_cache_dir() -> Path:
    path = Path(settings.interview_storage_dir) / "tts"
    path.mkdir(parents=True, exist_ok=True)
    return path


async def synthesize_line(
    session: AsyncSession, user: User, text: str, language: str
) -> dict[str, Any] | None:
    """Sintetiza uma fala do entrevistador com cache por rota+idioma+texto.

    O cache evita pagar de novo pelas mesmas linhas fixas dos roteiros.
    """
    if not text.strip():
        return None
    chain = await resolve_chain(session, user.id, "tts", language)
    target = chain[0] if chain else None
    provider = target.provider if target else ""
    model = target.model if target else ""
    # A chave usa o texto falado: se a normalização mudar a leitura de um
    # número, o áudio antigo (lido errado) deixa de ser reaproveitado.
    spoken = spoken_text_for_tts(text)
    digest = hashlib.sha256(f"{language}|{provider}|{model}|{spoken}".encode()).hexdigest()[:40]
    cache_path = _tts_cache_dir() / f"{digest}.json"
    if cache_path.exists():
        try:
            loaded = json.loads(cache_path.read_text("utf-8"))
            if isinstance(loaded, dict) and loaded.get("audio_base64"):
                return loaded
        except (OSError, ValueError):
            pass
    try:
        result, _tried = await tts_with_fallback(session, user.id, text, language=language)
    except Exception:  # noqa: BLE001 - provedor fora do ar não derruba o turno
        return None
    if not result.ok or not result.audio_base64:
        return None
    data = {
        "audio_base64": base64.b64encode(result.audio_base64).decode("ascii"),
        "content_type": result.content_type or "audio/mpeg",
        "provider": result.provider,
        "model": result.model,
    }
    with contextlib.suppress(OSError):
        cache_path.write_text(json.dumps(data), "utf-8")
    return data


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_CJK_SENTENCE_SPLIT = re.compile(r"(?<=[。！？])(?=\S)")


def split_sentences(text: str) -> list[str]:
    """Divide uma fala em frases curtas para sintetizar e tocar em streaming.

    Junta fragmentos muito curtos (ex.: "Mr." ou "Hi!") à frase seguinte para
    não gerar blocos de áudio sem sentido; devolve sempre pelo menos um bloco.
    """
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return []
    parts: list[str] = []
    for part in _SENTENCE_SPLIT.split(cleaned):
        parts.extend(piece for piece in _CJK_SENTENCE_SPLIT.split(part) if piece.strip())
    merged: list[str] = []
    for part in parts:
        piece = part.strip()
        if not piece:
            continue
        if merged and len(merged[-1]) < 12:
            joiner = "" if merged[-1][-1] in "。！？" else " "
            merged[-1] = f"{merged[-1]}{joiner}{piece}"
        else:
            merged.append(piece)
    return merged or [cleaned]


# ── Turnos e serialização ──────────────────────────────────────────────────


def _turn_payload(turn: InterviewTurn) -> dict[str, Any]:
    return {
        "id": str(turn.id),
        "seq": turn.seq,
        "role": turn.role,
        "text": turn.text,
        "translation": turn.translation,
        "duration_ms": turn.duration_ms,
    }


def _add_turn(
    session_row: InterviewSession,
    role: str,
    text: str,
    translation: str | None = None,
    *,
    duration_ms: int | None = None,
    meta: dict[str, Any] | None = None,
) -> InterviewTurn:
    seq = (session_row.turn_count or 0) + 1
    session_row.turn_count = seq
    turn = InterviewTurn(
        session_id=session_row.id,
        seq=seq,
        role=role,
        text=text,
        translation=translation,
        duration_ms=duration_ms,
        meta=meta,
    )
    return turn


def _current_step(row: InterviewSession, script: Script) -> ScriptStep:
    state = row.script or {}
    index = int(state.get("step", 0))
    index = max(0, min(index, len(script.steps) - 1))
    return script.steps[index]


async def _script_for_row(row: InterviewSession) -> Script:
    script = script_for(row.stage, language_base(row.target_language))
    if script is None:
        raise InterviewError("Idioma ainda não tem entrevista guiada disponível.", 400)
    return script


async def _start_generative_session(
    session: AsyncSession,
    user: User,
    *,
    stage: int,
    target: str,
    vocab: LearnedVocabulary,
    resume: Resume | None,
    job_description: str | None,
) -> tuple[InterviewSession, InterviewTurn, dict[str, Any] | None]:
    mode = STAGE_MODES[stage]
    job: str | None = None
    if mode == "job":
        cleaned_job = (job_description or "").strip()
        if len(cleaned_job) < MIN_JOB_DESCRIPTION:
            raise InterviewError(
                "Descreva a vaga com pelo menos 30 caracteres para gerar a entrevista.",
                422,
            )
        job = cleaned_job[:8_000]
    try:
        generated = await generative.generate_interview(
            session,
            user,
            mode=mode,
            target_language=target,
            ui_language=user.ui_language or "pt-BR",
            level=_user_level(user) or None,
            resume=resume if mode in ("resume", "job") else None,
            job_description=job,
            learned_sample=vocab.items,
        )
    except generative.GenerativeError as exc:
        raise InterviewError(str(exc), 503) from exc
    prompts = [
        {"text": prompt.text, "translation": prompt.translation} for prompt in generated.prompts
    ]
    state: dict[str, Any] = {
        "mode": mode,
        "step": 0,
        "prompts": prompts,
        "closing": generated.closing.text,
        "closing_translation": generated.closing.translation,
        # Expressões já aprendidas que o relatório vai conferir nas respostas.
        "targets": vocab.items[:5],
    }
    row = InterviewSession(
        user_id=user.id,
        target_language=target,
        ui_language=user.ui_language or "pt-BR",
        stage=stage,
        mode=mode,
        resume_id=resume.id if resume is not None and mode in ("resume", "job") else None,
        job_description=job,
        script_key=stage_key(stage),
        script=state,
        status="active",
        turn_count=0,
    )
    session.add(row)
    await session.flush()
    first = generated.prompts[0]
    turn = _add_turn(row, "interviewer", first.text, first.translation)
    session.add(turn)
    await session.flush()
    audio = await synthesize_line(session, user, first.text, row.target_language)
    row.last_provider = generated.provider or (
        str(audio["provider"]) if audio and audio.get("provider") else None
    )
    row.last_model = generated.model or (str(audio.get("model") or "") or None if audio else None)
    await session.commit()
    return row, turn, audio


async def start_session(
    session: AsyncSession,
    user: User,
    stage: int = 0,
    *,
    job_description: str | None = None,
) -> tuple[InterviewSession, InterviewTurn, dict[str, Any] | None]:
    target = user.target_language or ""
    if not target:
        raise InterviewError("Defina o idioma estudado antes de iniciar a entrevista.", 400)
    if stage < 0 or stage > MAX_STAGE:
        raise InterviewError("Este estágio ainda não está disponível.", 400)
    base = language_base(target)
    vocab = await learned_vocabulary(session, user.id, target)
    resume = await active_resume(session, user.id)
    if stage in (2, 3) and resume is None:
        raise InterviewError(
            "Cadastre seu currículo profissional para desbloquear esta entrevista.", 409
        )
    if not stage_unlocked(stage, vocab, user, has_resume=resume is not None):
        raise InterviewError("Conclua mais lições no idioma para desbloquear esta etapa.", 409)
    if stage >= 2:
        return await _start_generative_session(
            session,
            user,
            stage=stage,
            target=target,
            vocab=vocab,
            resume=resume,
            job_description=job_description,
        )

    script = script_for(stage, base)
    if script is None:
        raise InterviewError("Idioma ainda não tem entrevista guiada disponível.", 400)
    row = InterviewSession(
        user_id=user.id,
        target_language=target,
        ui_language=user.ui_language or "pt-BR",
        stage=stage,
        mode="vocab",
        script_key=script.key,
        script={"step": 0, "retries": 0},
        status="active",
        turn_count=0,
    )
    session.add(row)
    await session.flush()
    first = script.steps[0]
    turn = _add_turn(row, "interviewer", first.say, translate(first.translation, row.ui_language))
    session.add(turn)
    await session.flush()
    audio = await synthesize_line(session, user, first.say, row.target_language)
    if audio and audio.get("provider"):
        row.last_provider = str(audio["provider"])
        row.last_model = str(audio.get("model") or "") or None
    await session.commit()
    return row, turn, audio


def _matches_step(step: ScriptStep, text: str, language: str) -> bool:
    """Aceita a resposta esperada ou uma fala que a contenha (ex.: "adiós, hasta luego")."""
    normalized = normalize(text)
    if step.accept_any:
        return bool(normalized)
    padded = f" {normalized} "
    compact = language_base(language) in {"ja", "zh"}
    for expected in step.accept:
        if answers_equivalent(expected, text, language):
            return True
        needle = normalize(expected)
        if not needle:
            continue
        if (needle in normalized) if compact else (f" {needle} " in padded):
            return True
    return False


@dataclass(slots=True)
class TurnResult:
    turn: InterviewTurn
    audio: dict[str, Any] | None
    transcript: str
    matched: bool
    action: str  # ask | retry | end
    status: str


@dataclass(slots=True)
class PreparedTurn:
    """Turno já processado (texto, estado e relatório) antes do TTS."""

    turn: InterviewTurn
    transcript: str
    matched: bool
    action: str  # ask | retry | end
    status: str
    spoken_text: str


async def prepare_answer(
    session: AsyncSession,
    user: User,
    row: InterviewSession,
    text: str,
    duration_ms: int | None = None,
) -> PreparedTurn:
    if row.status != "active":
        raise InterviewError("Esta entrevista já foi encerrada.", 409)
    cleaned = (text or "").strip()
    if not cleaned:
        raise InterviewError("Nenhuma fala foi reconhecida. Tente de novo.", 422)
    if row.mode != "vocab":
        return await _prepare_generative_answer(session, user, row, cleaned, duration_ms)
    script = await _script_for_row(row)
    step = _current_step(row, script)
    state = dict(row.script or {"step": 0, "retries": 0})
    step_index = int(state.get("step", 0))
    retries = int(state.get("retries", 0))

    matched = _matches_step(step, cleaned, row.target_language)
    candidate_turn = _add_turn(
        row,
        "candidate",
        cleaned,
        duration_ms=duration_ms,
        meta={"step": step_index, "matched": matched},
    )
    session.add(candidate_turn)
    await session.flush()

    if not matched and retries == 0:
        state["retries"] = 1
        row.script = {**state, "step": step_index}
        reply = _add_turn(
            row,
            "interviewer",
            script.repair,
            translate(script.repair_translation, row.ui_language),
            meta={"kind": "repair"},
        )
        session.add(reply)
        await session.flush()
        await session.commit()
        return PreparedTurn(reply, cleaned, False, "retry", row.status, script.repair)

    state["retries"] = 0
    next_index = step_index + 1
    if next_index < len(script.steps):
        state["step"] = next_index
        row.script = state
        next_step = script.steps[next_index]
        reply = _add_turn(
            row,
            "interviewer",
            next_step.say,
            translate(next_step.translation, row.ui_language),
            meta={"kind": "question"},
        )
        session.add(reply)
        await session.flush()
        await session.commit()
        return PreparedTurn(reply, cleaned, matched, "ask", row.status, next_step.say)

    # Última resposta: o entrevistador fecha e o relatório é calculado.
    state["step"] = next_index
    row.script = state
    closing = _add_turn(
        row,
        "interviewer",
        script.closing,
        translate(script.closing_translation, row.ui_language),
        meta={"kind": "closing"},
    )
    session.add(closing)
    await session.flush()
    await _finalize(session, user, row)
    await session.commit()
    return PreparedTurn(closing, cleaned, matched, "end", row.status, script.closing)


async def answer(
    session: AsyncSession,
    user: User,
    row: InterviewSession,
    text: str,
    duration_ms: int | None = None,
) -> TurnResult:
    prepared = await prepare_answer(session, user, row, text, duration_ms)
    audio = await synthesize_line(session, user, prepared.spoken_text, row.target_language)
    return TurnResult(
        prepared.turn,
        audio,
        prepared.transcript,
        prepared.matched,
        prepared.action,
        prepared.status,
    )


async def _prepare_generative_answer(
    session: AsyncSession,
    user: User,
    row: InterviewSession,
    cleaned: str,
    duration_ms: int | None,
) -> PreparedTurn:
    state = dict(row.script or {})
    prompts = state.get("prompts")
    if not isinstance(prompts, list) or not prompts:
        raise InterviewError(
            "O roteiro desta entrevista está incompleto. Encerre e comece de novo.", 409
        )
    step_index = int(state.get("step", 0))
    step_index = max(0, min(step_index, len(prompts) - 1))
    candidate_turn = _add_turn(
        row,
        "candidate",
        cleaned,
        duration_ms=duration_ms,
        meta={"step": step_index, "matched": True},
    )
    session.add(candidate_turn)
    await session.flush()
    next_index = step_index + 1
    if next_index < len(prompts):
        state["step"] = next_index
        row.script = state
        prompt = prompts[next_index] if isinstance(prompts[next_index], dict) else {}
        text = str(prompt.get("text") or "").strip()
        translation_value = prompt.get("translation")
        translation = str(translation_value).strip() if translation_value else None
        reply = _add_turn(
            row,
            "interviewer",
            text,
            translation or None,
            meta={"kind": "question"},
        )
        session.add(reply)
        await session.flush()
        await session.commit()
        return PreparedTurn(reply, cleaned, True, "ask", row.status, text)

    state["step"] = next_index
    row.script = state
    closing_text = str(state.get("closing") or "").strip() or "Thank you!"
    closing_translation = state.get("closing_translation")
    closing = _add_turn(
        row,
        "interviewer",
        closing_text,
        str(closing_translation).strip() if closing_translation else None,
        meta={"kind": "closing"},
    )
    session.add(closing)
    await session.flush()
    await _finalize(session, user, row)
    await session.commit()
    return PreparedTurn(closing, cleaned, True, "end", row.status, closing_text)


def _short_phrase_present(phrase: str, texts: list[str]) -> bool:
    needle = normalize(phrase)
    if not needle:
        return False
    # Compara o começo da frase (até 3 palavras) para ignorar pontuação.
    tokens = needle.split()[:3]
    core = " ".join(tokens)
    return any(core in normalize(text) for text in texts)


def _build_report(
    row: InterviewSession, script: Script, turns: list[InterviewTurn]
) -> dict[str, Any]:
    candidate_turns = [t for t in turns if t.role == "candidate"]
    texts = [t.text for t in candidate_turns]
    prompts = len(script.steps)
    answered = len(candidate_turns)
    matched = sum(1 for t in candidate_turns if t.meta and t.meta.get("matched"))
    # Cada pergunta conta no máximo uma vez (a última tentativa do passo).
    by_step: dict[int, bool] = {}
    for turn in candidate_turns:
        meta = turn.meta or {}
        step = meta.get("step")
        if isinstance(step, int):
            by_step[step] = by_step.get(step, False) or bool(meta.get("matched"))
    matched_prompts = sum(1 for value in by_step.values() if value)
    comprehension = round(40 * matched_prompts / prompts) if prompts else 0

    participation = {0: 0, 1: 10, 2: 20}.get(answered, 30 if answered else 0)

    total_words = sum(len((t.text or "").split()) for t in candidate_turns)
    timed_ms = sum(t.duration_ms or 0 for t in candidate_turns)
    wpm: int | None = None
    fluency = 0
    if timed_ms >= 1500 and total_words:
        minutes = timed_ms / 60000
        wpm = round(total_words / minutes)
        fluency = 15 if wpm >= 30 else round(15 * wpm / 30)

    used: list[str] = []
    for phrase in script.target_phrases:
        if _short_phrase_present(phrase, texts):
            used.append(phrase)
    vocabulary = min(15, 5 * len(used))

    score = max(0, min(100, participation + comprehension + fluency + vocabulary))
    review = [{"text": phrase, "used": phrase in used} for phrase in script.target_phrases]
    return {
        "score": score,
        "pass_score": INTERVIEW_PASS_SCORE,
        "stage": row.stage,
        "script_key": script.key,
        "turns": answered,
        "matched_prompts": matched_prompts,
        "prompts": prompts,
        "matched_answers": matched,
        "words": total_words,
        "wpm": wpm,
        "used_phrases": used,
        "phrases": review,
        "dimensions": [
            {"key": "participation", "score": participation, "max": 30},
            {"key": "comprehension", "score": comprehension, "max": 40},
            {"key": "fluency", "score": fluency, "max": 15, "measured": wpm is not None},
            {"key": "vocabulary", "score": vocabulary, "max": 15},
        ],
    }


def _build_generative_report(row: InterviewSession, turns: list[InterviewTurn]) -> dict[str, Any]:
    """Relatório determinístico para entrevistas generativas (sem LLM extra)."""
    state = row.script or {}
    prompts = state.get("prompts")
    prompt_count = len(prompts) if isinstance(prompts, list) else 0
    candidate_turns = [t for t in turns if t.role == "candidate"]
    texts = [t.text or "" for t in candidate_turns]
    answered = len(candidate_turns)
    total_words = sum(len(text.split()) for text in texts)

    # Compreensão: quanto cada resposta cobre a pergunta (até 12 palavras = 100%).
    words_by_step: dict[int, int] = {}
    for turn in candidate_turns:
        meta = turn.meta or {}
        step = meta.get("step")
        if isinstance(step, int):
            words_by_step[step] = max(words_by_step.get(step, 0), len(turn.text.split()))
    if prompt_count:
        coverage = sum(min(1.0, words_by_step.get(i, 0) / 12) for i in range(prompt_count))
        comprehension = round(40 * coverage / prompt_count)
        participation = round(30 * min(1.0, answered / prompt_count))
        answered_prompts = sum(1 for i in range(prompt_count) if words_by_step.get(i, 0) > 0)
    else:
        comprehension = 0
        participation = 0
        answered_prompts = 0

    timed_ms = sum(t.duration_ms or 0 for t in candidate_turns)
    wpm: int | None = None
    fluency = 0
    if timed_ms >= 1500 and total_words:
        minutes = timed_ms / 60000
        wpm = round(total_words / minutes)
        fluency = 15 if wpm >= 30 else round(15 * wpm / 30)

    tokens = [word for word in normalize(" ".join(texts)).split() if len(word) >= 3]
    unique_tokens = len(set(tokens))
    lexical = round(15 * min(1.0, unique_tokens / (5 * prompt_count))) if prompt_count else 0
    raw_targets = state.get("targets")
    targets = [
        str(value).strip()
        for value in (raw_targets if isinstance(raw_targets, list) else [])
        if str(value).strip()
    ]
    used = [phrase for phrase in targets if _short_phrase_present(phrase, texts)]
    target_score = min(15, 5 * len(used))
    vocabulary = min(15, max(lexical, target_score))

    score = max(0, min(100, participation + comprehension + fluency + vocabulary))
    return {
        "score": score,
        "pass_score": INTERVIEW_PASS_SCORE,
        "stage": row.stage,
        "mode": row.mode,
        "script_key": stage_key(row.stage),
        "generative": True,
        "turns": answered,
        "matched_prompts": answered_prompts,
        "prompts": prompt_count,
        "matched_answers": answered,
        "words": total_words,
        "wpm": wpm,
        "used_phrases": used,
        "phrases": [{"text": phrase, "used": phrase in used} for phrase in targets],
        "dimensions": [
            {"key": "participation", "score": participation, "max": 30},
            {"key": "comprehension", "score": comprehension, "max": 40},
            {"key": "fluency", "score": fluency, "max": 15, "measured": wpm is not None},
            {"key": "vocabulary", "score": vocabulary, "max": 15},
        ],
    }


async def _finalize(
    session: AsyncSession, user: User, row: InterviewSession, *, abandoned: bool = False
) -> None:
    if row.status != "active":
        return
    # Recarrega os turnos do banco (o objeto em memória pode não tê-los).
    turns = list(
        await session.scalars(
            select(InterviewTurn)
            .where(InterviewTurn.session_id == row.id)
            .order_by(InterviewTurn.seq)
        )
    )
    candidate_turns = [t for t in turns if t.role == "candidate"]
    now = datetime.now(UTC).replace(tzinfo=None)
    started = row.started_at
    row.ended_at = now
    if started is not None:
        row.duration_ms = max(0, int((now - started).total_seconds() * 1000))
    if row.mode == "vocab":
        script = await _script_for_row(row)
        report = _build_report(row, script, turns)
        natural_end = int((row.script or {}).get("step", 0)) >= len(script.steps)
    else:
        report = _build_generative_report(row, turns)
        prompts = (row.script or {}).get("prompts")
        total_prompts = len(prompts) if isinstance(prompts, list) else 0
        natural_end = int((row.script or {}).get("step", 0)) >= total_prompts > 0
    if abandoned or not candidate_turns:
        row.status = "abandoned"
        row.report = None
        row.score = None
        return
    row.report = report
    row.score = report["score"]
    row.status = "completed"

    # Só a entrevista que percorreu o roteiro inteiro conta como conclusão.
    # Encerrar no meio guarda o relatório parcial, mas não paga XP nem streak.
    if not natural_end:
        return
    previous = await session.scalar(
        select(func.count(InterviewSession.id)).where(
            InterviewSession.user_id == user.id,
            InterviewSession.id != row.id,
            InterviewSession.stage == row.stage,
            InterviewSession.target_language == row.target_language,
            InterviewSession.xp_awarded > 0,
        )
    )
    total_ms = sum(t.duration_ms or 0 for t in candidate_turns)
    minutes = max(1, round(total_ms / 60000)) if total_ms else 1
    gam = await gamification_service.get_or_create_gamification(session, user.id)
    await gamification_service.update_streak(session, gam)
    await gamification_service.ensure_streak_day(session, user.id, minutes=minutes)
    if row.xp_awarded == 0 and not previous:
        await gamification_service.add_xp(session, gam, XP_PER_INTERVIEW)
        await gamification_service.add_league_xp(session, gam, XP_PER_INTERVIEW)
        await gamification_service.record_conversation(session, user.id)
        row.xp_awarded = XP_PER_INTERVIEW


async def end_session(session: AsyncSession, user: User, row: InterviewSession) -> None:
    if row.status != "active":
        return
    await _finalize(session, user, row, abandoned=False)
    await session.commit()


async def repeat_line(
    session: AsyncSession, user: User, row: InterviewSession
) -> dict[str, Any] | None:
    """Reenvia o áudio da última fala do entrevistador (cacheada)."""
    default_text = ""
    if row.mode == "vocab":
        script = await _script_for_row(row)
        default_text = _current_step(row, script).say
    else:
        state = row.script or {}
        prompts = state.get("prompts")
        if isinstance(prompts, list) and prompts:
            index = max(0, min(int(state.get("step", 0)), len(prompts) - 1))
            prompt = prompts[index] if isinstance(prompts[index], dict) else {}
            default_text = str(prompt.get("text") or "")
        if not default_text:
            default_text = str(state.get("closing") or "")
    last = await session.scalar(
        select(InterviewTurn)
        .where(InterviewTurn.session_id == row.id, InterviewTurn.role == "interviewer")
        .order_by(InterviewTurn.seq.desc())
        .limit(1)
    )
    text = last.text if last is not None else default_text
    return await synthesize_line(session, user, text, row.target_language)


async def active_resume(session: AsyncSession, user_id: uuid.UUID) -> Resume | None:
    return await session.scalar(
        select(Resume)
        .where(Resume.user_id == user_id, Resume.is_active.is_(True))
        .order_by(Resume.updated_at.desc())
        .limit(1)
    )
