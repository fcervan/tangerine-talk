"""Tutor de IA: chat, correção, TTS e STT (Fase 4).

A chave nunca sai do servidor: a cadeia BYOK é resolvida e chamada aqui.
Em caso de falha de todos os provedores, devolvemos status/aviso para a UI.
"""

from __future__ import annotations

import asyncio
import base64
import difflib
import json
from typing import Any

from fastapi import APIRouter, HTTPException, UploadFile

from ..auth.deps import CurrentUser, SessionDep
from ..gamification import service as gamification_service
from ..i18n import DEFAULT_LOCALE, normalize_locale
from ..models import User
from ..providers.client import (
    chat_with_fallback,
    stt_with_fallback,
    tts_with_fallback,
)
from .grounding import grounding_context
from .phonemes import ipa
from .roleplay import BY_SLUG, SCENARIOS, system_prompt
from .schemas import (
    ChatIn,
    ChatOut,
    CorrectionIn,
    CorrectionItemOut,
    CorrectionOut,
    PronunciationScoreIn,
    PronunciationScoreOut,
    RoleplayIn,
    RoleplayScenarioOut,
    SttIn,
    SttOut,
    TextScoreIn,
    TextScoreOut,
    TtsIn,
    TtsOut,
    WordScoreOut,
)
from .scoring import answers_equivalent, normalize, normalize_words, score_words

router = APIRouter(tags=["tutor"])


def _locale(user: User) -> str:
    try:
        return normalize_locale(user.ui_language)
    except ValueError:
        return DEFAULT_LOCALE


@router.post("/tutor/chat", response_model=ChatOut)
async def tutor_chat(payload: ChatIn, user: CurrentUser, session: SessionDep) -> ChatOut:
    messages = [m.model_dump() for m in payload.messages]
    # Grounding opcional: sem Qdrant, `grounding_context` devolve None.
    last_user = next(
        (
            str(message.get("content") or "")
            for message in reversed(messages)
            if message.get("role") == "user"
        ),
        "",
    )
    context = await grounding_context(user, last_user)
    if context:
        messages.insert(0, {"role": "system", "content": context})
    result, tried = await chat_with_fallback(
        session,
        user.id,
        payload.task,
        messages,
        temperature=payload.temperature,
        max_tokens=payload.max_tokens,
    )
    if result.ok:
        await gamification_service.record_conversation(session, user.id)
    return ChatOut(
        ok=result.ok,
        content=result.content,
        provider=result.provider,
        model=result.model,
        status=result.status,
        message=result.message,
        tried=tried,
    )


@router.get("/roleplay/scenarios", response_model=list[RoleplayScenarioOut])
async def roleplay_scenarios(user: CurrentUser) -> list[RoleplayScenarioOut]:
    """Catálogo de cenários; os textos são chaves do dicionário do front."""
    return [
        RoleplayScenarioOut(
            slug=scenario.slug,
            level=scenario.level,
            title_key=scenario.title_key,
            description_key=scenario.description_key,
        )
        for scenario in SCENARIOS
    ]


@router.post("/roleplay/{slug}", response_model=ChatOut)
async def roleplay(
    slug: str, payload: RoleplayIn, user: CurrentUser, session: SessionDep
) -> ChatOut:
    """Responde dentro do cenário, mantendo a persona do servidor."""
    scenario = BY_SLUG.get(slug)
    if scenario is None:
        raise HTTPException(status_code=404, detail="Cenário não encontrado.")

    target = user.target_language or ""
    messages: list[dict[str, str]] = [
        {
            "role": "system",
            "content": system_prompt(scenario, target, user.ui_language),
        }
    ]
    last_user = next(
        (
            message.content
            for message in reversed(payload.messages)
            if message.role == "user"
        ),
        "",
    )
    context = await grounding_context(user, last_user)
    if context:
        messages.append({"role": "system", "content": context})
    # O cliente não manda system: a persona acima é a única.
    messages.extend(
        message.model_dump()
        for message in payload.messages
        if message.role != "system"
    )

    result, tried = await chat_with_fallback(
        session,
        user.id,
        "chat",
        messages,
        temperature=0.7,
        max_tokens=payload.max_tokens,
    )
    if result.ok:
        await gamification_service.record_conversation(session, user.id)
    return ChatOut(
        ok=result.ok,
        content=result.content,
        provider=result.provider,
        model=result.model,
        status=result.status,
        message=result.message,
        tried=tried,
    )


def _deterministic_correction(payload: CorrectionIn, ui: str) -> dict[str, Any]:
    """Correção offline: score por semelhança e ajustes palavra a palavra.

    Não substitui o tutor, mas garante que a tela de escrita funcione sem
    provedor e com o mesmo formato de resposta.
    """
    portuguese = ui.lower().startswith("pt")
    expected_words = normalize_words(payload.expected)
    answer_words = normalize_words(payload.answer)
    if expected_words:
        matcher = difflib.SequenceMatcher(None, expected_words, answer_words, autojunk=False)
        score = int(round(100 * matcher.ratio()))
        items: list[CorrectionItemOut] = []
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                continue
            if tag == "insert":
                continue
            right = " ".join(expected_words[i1:i2])
            wrong = " ".join(answer_words[j1:j2]) or right
            if right and wrong and right != wrong:
                items.append(
                    CorrectionItemOut(
                        wrong=wrong,
                        right=right,
                        why=(
                            "Na referência, esta parte aparece assim."
                            if portuguese
                            else "In the reference, this part reads like this."
                        ),
                    )
                )
            if len(items) >= 4:
                break
    else:
        score = 70
        items = []

    if payload.min_words and len(answer_words) < payload.min_words:
        score = min(score, 55)
        items.insert(
            0,
            CorrectionItemOut(
                wrong=str(len(answer_words)),
                right=str(payload.min_words),
                why=(
                    f"O texto tem {len(answer_words)} palavras; a tarefa pede {payload.min_words}."
                    if portuguese
                    else (
                        f"The text has {len(answer_words)} words; "
                        f"the task asks for {payload.min_words}."
                    )
                ),
            ),
        )

    score = max(0, min(100, score))
    summary = (
        "Correção automática: revise os pontos destacados."
        if portuguese
        else "Automatic correction: review the highlighted points."
    )
    return {
        "score": score,
        "correct": score >= 60,
        "summary": summary,
        "items": items[:4],
        "corrected_text": None,
    }


@router.post("/tutor/correct", response_model=CorrectionOut)
async def tutor_correct(
    payload: CorrectionIn, user: CurrentUser, session: SessionDep
) -> CorrectionOut:
    ui = payload.ui_language or user.ui_language
    try:
        ui = normalize_locale(ui)
    except ValueError:
        ui = DEFAULT_LOCALE
    target = payload.target_language or user.target_language or ""
    structured = payload.task is not None
    if structured:
        system = (
            "Você é um tutor de idiomas. Corrija o texto escrito pelo aluno. "
            f"Responda no idioma da interface: {ui}. Idioma estudado: {target}. "
            "Responda APENAS em JSON válido no formato "
            '{"score": 0-100, "summary": "frase curta", '
            '"items": [{"wrong": "...", "right": "...", "why": "..."}], '
            '"corrected_text": "..."}. '
            "Aponte no máximo 4 ajustes e explique cada um em uma frase. "
            "O score é a qualidade geral do texto (não é certo/errado binário)."
        )
        user_msg = (
            f"Tarefa: {payload.task}\n"
            f"Resposta do aluno: {payload.answer}\n"
            f"Texto de referência: {payload.expected}\n"
        )
    else:
        system = (
            "Você é um tutor de idiomas. Compare a resposta do aluno com a resposta "
            "esperada e diga se está correta (aceite variações equivalentes). "
            f"Responda no idioma da interface: {ui}. Idioma estudado: {target}. "
            "Responda APENAS em JSON válido no formato "
            '{"correct": true|false, "feedback": "frase curta"}.'
        )
        user_msg = (
            f"Resposta esperada: {payload.expected}\nResposta do aluno: {payload.answer}\n"
            + (f"Contexto: {payload.context}\n" if payload.context else "")
        )
    context = await grounding_context(user, f"{payload.answer} {payload.expected}")
    if context:
        system = f"{system}\n\n{context}"
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_msg},
    ]
    result, tried = await chat_with_fallback(
        session, user.id, "correction", messages, temperature=0.2, max_tokens=400
    )
    if not result.ok:
        # Sem provedor: a correção determinística ainda entrega score e ajustes.
        fallback = _deterministic_correction(payload, ui)
        return CorrectionOut(
            ok=False,
            correct=fallback["correct"],
            feedback=result.message,
            score=fallback["score"],
            summary=fallback["summary"],
            items=fallback["items"],
            corrected_text=fallback["corrected_text"],
            provider=result.provider,
            model=result.model,
            status=result.status,
            message=result.message,
            tried=tried,
        )

    parsed: dict[str, Any] = {}
    try:
        loaded = json.loads(result.content)
        parsed = loaded if isinstance(loaded, dict) else {}
    except (json.JSONDecodeError, TypeError):
        parsed = {}

    if structured:
        try:
            score = int(parsed.get("score", 0))
        except (TypeError, ValueError):
            score = 0
        items = [
            CorrectionItemOut(
                wrong=str(item.get("wrong", "")),
                right=str(item.get("right", "")),
                why=str(item.get("why", "")),
            )
            for item in parsed.get("items", [])
            if isinstance(item, dict) and item.get("wrong") and item.get("right")
        ][:4]
        return CorrectionOut(
            ok=True,
            correct=score >= 60,
            feedback=str(parsed.get("summary") or result.content),
            score=max(0, min(100, score)),
            summary=str(parsed.get("summary") or ""),
            items=items,
            corrected_text=parsed.get("corrected_text") or None,
            provider=result.provider,
            model=result.model,
            status=result.status,
            message=result.message,
            tried=tried,
        )

    correct = False
    feedback = result.content
    try:
        parsed_json = json.loads(result.content)
        correct = bool(parsed_json.get("correct"))
        feedback = str(parsed_json.get("feedback") or result.content)
    except (json.JSONDecodeError, AttributeError, TypeError):
        # modelo não seguiu o formato; tenta inferir
        lowered = result.content.lower()
        correct = "correta" in lowered or "correct" in lowered or "certo" in lowered
    return CorrectionOut(
        ok=True,
        correct=correct,
        feedback=feedback,
        score=100 if correct else 40,
        summary=feedback,
        provider=result.provider,
        model=result.model,
        status=result.status,
        message=result.message,
        tried=tried,
    )


@router.post("/tutor/tts", response_model=TtsOut)
async def tutor_tts(payload: TtsIn, user: CurrentUser, session: SessionDep) -> TtsOut:
    result, tried = await tts_with_fallback(
        session,
        user.id,
        payload.text,
        voice=payload.voice,
        language=payload.language,
        response_format=payload.response_format,
    )
    audio_b64 = base64.b64encode(result.audio_base64).decode() if result.audio_base64 else None
    return TtsOut(
        ok=result.ok,
        audio_base64=audio_b64,
        content_type=result.content_type,
        provider=result.provider,
        model=result.model,
        status=result.status,
        message=result.message,
        tried=tried,
    )


@router.post("/tutor/stt", response_model=SttOut)
async def tutor_stt(payload: SttIn, user: CurrentUser, session: SessionDep) -> SttOut:
    try:
        audio_bytes = base64.b64decode(payload.audio_base64)
    except Exception:
        return SttOut(
            ok=False,
            text="",
            provider=None,
            model=None,
            status="provider_error",
            message="Áudio inválido (base64).",
            tried=[],
        )
    result, tried = await stt_with_fallback(
        session, user.id, audio_bytes, content_type=payload.content_type, language=payload.language
    )
    return SttOut(
        ok=result.ok,
        text=result.text,
        provider=result.provider,
        model=result.model,
        status=result.status,
        message=result.message,
        tried=tried,
    )


@router.post("/tutor/stt/upload", response_model=SttOut)
async def tutor_stt_upload(
    file: UploadFile,
    user: CurrentUser,
    session: SessionDep,
    language: str | None = None,
) -> SttOut:
    audio_bytes = await file.read()
    result, tried = await stt_with_fallback(
        session,
        user.id,
        audio_bytes,
        content_type=file.content_type or "audio/webm",
        language=language,
    )
    return SttOut(
        ok=result.ok,
        text=result.text,
        provider=result.provider,
        model=result.model,
        status=result.status,
        message=result.message,
        tried=tried,
    )


@router.post("/tutor/score/pronunciation", response_model=PronunciationScoreOut)
async def score_pronunciation(
    payload: PronunciationScoreIn, user: CurrentUser
) -> PronunciationScoreOut:
    """Nota a pronúncia palavra a palavra, sem chamar o modelo.

    A transcrição vem do STT; aqui ela é alinhada com a frase esperada para
    o aluno ver quais palavras acertou.
    """
    result = score_words(payload.expected, payload.transcript)
    # IPA é CPU-bound (espeak) e o backend não é thread-safe: roda em thread,
    # uma consulta por vez, e pode faltar sem quebrar a correção.
    expected_ipa = await asyncio.to_thread(ipa, payload.expected, payload.language)
    transcript_ipa = await asyncio.to_thread(ipa, payload.transcript, payload.language)
    words: list[WordScoreOut] = []
    for word in result.words:
        word_ipa = None
        if word.expected and word.status != "ok" and len(words) < 8:
            word_ipa = await asyncio.to_thread(ipa, word.expected, payload.language)
        words.append(
            WordScoreOut(
                expected=word.expected,
                heard=word.heard,
                status=word.status,
                score=word.score,
                syllables=list(word.syllables),
                ipa=word_ipa,
            )
        )
    return PronunciationScoreOut(
        ok=True,
        score=result.score,
        passed=result.score >= payload.min_score,
        threshold=payload.min_score,
        ipa_expected=expected_ipa,
        ipa_transcript=transcript_ipa,
        words=words,
    )


@router.post("/tutor/score/text", response_model=TextScoreOut)
async def score_text(payload: TextScoreIn, user: CurrentUser) -> TextScoreOut:
    """Compara texto ignorando acentos, pontuação, caixa e contrações."""
    correct = answers_equivalent(payload.expected, payload.answer, payload.language or "")
    return TextScoreOut(
        ok=True,
        correct=correct,
        expected_normalized=normalize(payload.expected),
        answer_normalized=normalize(payload.answer),
    )
