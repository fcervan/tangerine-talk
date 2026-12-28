from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatIn(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)
    task: Literal["chat", "feedback", "correction"] = "chat"
    temperature: float = Field(default=0.4, ge=0.0, le=1.0)
    max_tokens: int = Field(default=400, ge=1, le=2000)


class ChatOut(BaseModel):
    ok: bool
    content: str
    provider: str | None
    model: str | None
    status: str
    message: str
    tried: list[str]


class RoleplayScenarioOut(BaseModel):
    slug: str
    level: str
    title_key: str
    description_key: str


class RoleplayIn(BaseModel):
    """Histórico da conversa do cenário (o system é sempre do servidor)."""

    messages: list[ChatMessage] = Field(min_length=1, max_length=30)
    max_tokens: int = Field(default=300, ge=1, le=800)


class CorrectionIn(BaseModel):
    target_language: str | None = None
    ui_language: str | None = None
    expected: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=2000)
    context: str | None = Field(default=None, max_length=500)
    # Texto aberto (ex.: "conte sobre seu fim de semana") pede correção
    # estruturada em vez de um simples certo/errado.
    task: str | None = Field(default=None, max_length=500)
    min_words: int | None = Field(default=None, ge=1, le=500)


class CorrectionItemOut(BaseModel):
    """Um ajuste apontado pelo tutor: errado → certo e por quê."""

    wrong: str
    right: str
    why: str


class CorrectionOut(BaseModel):
    ok: bool
    correct: bool
    feedback: str
    score: int = 0
    summary: str = ""
    items: list[CorrectionItemOut] = Field(default_factory=list)
    corrected_text: str | None = None
    provider: str | None
    model: str | None
    status: str
    message: str
    tried: list[str]


class TtsIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    # Vazio = usa a voz da rota configurada pelo usuário.
    voice: str | None = Field(default=None, max_length=50)
    # Idioma do texto falado: usado para escolher quem cobre o idioma.
    language: str | None = Field(default=None, max_length=35)
    response_format: Literal["mp3", "opus", "aac", "flac", "wav"] = "mp3"


class TtsOut(BaseModel):
    ok: bool
    audio_base64: str | None
    content_type: str | None
    provider: str | None
    model: str | None
    status: str
    message: str
    tried: list[str]


class SttIn(BaseModel):
    audio_base64: str = Field(min_length=1)
    content_type: str = Field(default="audio/webm")
    language: str | None = None


class SttOut(BaseModel):
    ok: bool
    text: str
    provider: str | None
    model: str | None
    status: str
    message: str
    tried: list[str]


class PronunciationScoreIn(BaseModel):
    """Transcrição do aluno contra a frase esperada."""

    expected: str = Field(min_length=1, max_length=500)
    transcript: str = Field(min_length=1, max_length=1000)
    # Idioma estudado: decide a transcrição IPA (None = sem IPA).
    language: str | None = Field(default=None, max_length=35)
    # Nota mínima para considerar a pronúncia suficiente (vem do `payload`).
    min_score: int = Field(default=60, ge=0, le=100)


class WordScoreOut(BaseModel):
    expected: str | None
    heard: str | None
    status: str
    # 0–100 de semelhança e as sílabas da palavra esperada (dica de pronúncia).
    score: int = 0
    syllables: list[str] = Field(default_factory=list)
    # Fonemas IPA da palavra (dica de pronúncia), quando o idioma é suportado.
    ipa: str | None = None


class PronunciationScoreOut(BaseModel):
    ok: bool
    score: int
    passed: bool
    threshold: int
    # IPA da frase esperada e do que foi ouvido (None sem suporte ao idioma).
    ipa_expected: str | None = None
    ipa_transcript: str | None = None
    words: list[WordScoreOut]


class TextScoreIn(BaseModel):
    """Resposta escrita/digitada contra a resposta esperada."""

    expected: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=1000)
    # Idioma estudado: permite aceitar contrações equivalentes ("What's").
    language: str | None = Field(default=None, max_length=35)


class TextScoreOut(BaseModel):
    ok: bool
    correct: bool
    expected_normalized: str
    answer_normalized: str
