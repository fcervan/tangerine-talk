"""Esquemas HTTP de currículo profissional e entrevistas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class Experience(BaseModel):
    company: str = ""
    role: str = ""
    period: str = ""
    highlights: list[str] = Field(default_factory=list)


class Education(BaseModel):
    institution: str = ""
    degree: str = ""
    period: str = ""


class ResumeProfile(BaseModel):
    headline: str = ""
    summary: str = ""
    skills: list[str] = Field(default_factory=list)
    experiences: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)


class ResumeOut(BaseModel):
    id: str
    title: str
    language: str | None
    source: str
    original_filename: str | None
    size_bytes: int | None
    raw_text: str
    profile: ResumeProfile
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ResumeUpdateIn(BaseModel):
    title: str | None = Field(default=None, max_length=160)
    language: str | None = Field(default=None, max_length=35)
    profile: ResumeProfile | None = None
    raw_text: str | None = Field(default=None, max_length=20_000)


class InterviewCreateIn(BaseModel):
    stage: int = Field(default=0, ge=0, le=4)
    job_description: str | None = Field(default=None, max_length=8000)


class InterviewTurnIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    duration_ms: int | None = Field(default=None, ge=0, le=600_000)


class InterviewTurnOut(BaseModel):
    id: str
    seq: int
    role: Literal["interviewer", "candidate"]
    text: str
    translation: str | None = None
    duration_ms: int | None = None


class InterviewAudioOut(BaseModel):
    audio_base64: str | None = None
    content_type: str | None = None


class InterviewRecordingOut(BaseModel):
    id: str
    session_id: str
    status: str
    content_type: str
    size_bytes: int
    duration_ms: int | None
    width: int | None
    height: int | None
    created_at: datetime
    updated_at: datetime


class InterviewRecordingCreatedOut(InterviewRecordingOut):
    chunk_size: int
    uploaded_bytes: int


class InterviewRecordingItemOut(BaseModel):
    """Gravação pronta para o painel de vídeos, com o contexto da entrevista."""

    id: str
    session_id: str
    target_language: str
    stage: int
    stage_key: str
    session_status: str
    score: int | None
    content_type: str
    size_bytes: int
    duration_ms: int | None
    width: int | None
    height: int | None
    created_at: datetime
    started_at: datetime
    ended_at: datetime | None


class InterviewCleanupOut(BaseModel):
    stale_uploads: int = 0
    orphan_files: int = 0
    broken_recordings: int = 0
    freed_bytes: int = 0


class InterviewRecordingCreateIn(BaseModel):
    content_type: str = "video/webm"
    size_bytes: int = Field(ge=1, le=2 * 1024**3)
    duration_ms: int | None = Field(default=None, ge=0)
    width: int | None = Field(default=None, ge=1, le=10_000)
    height: int | None = Field(default=None, ge=1, le=10_000)


class InterviewRecordingCompleteIn(BaseModel):
    expected_bytes: int | None = Field(default=None, ge=1)


class InterviewOut(BaseModel):
    id: str
    target_language: str
    ui_language: str
    stage: int
    stage_key: str
    mode: str
    status: str
    score: int | None
    report: dict[str, Any] | None
    xp_awarded: int
    turns: list[InterviewTurnOut]
    question_count: int | None = None
    recording: InterviewRecordingOut | None = None
    started_at: datetime
    ended_at: datetime | None
    duration_ms: int | None


class InterviewSummaryOut(BaseModel):
    id: str
    target_language: str
    stage: int
    stage_key: str
    status: str
    score: int | None
    turns: int
    has_recording: bool = False
    recording_size_bytes: int | None = None
    started_at: datetime
    ended_at: datetime | None
    duration_ms: int | None
    xp_awarded: int


class InterviewTurnResultOut(BaseModel):
    ok: bool
    transcript: str
    matched: bool
    action: Literal["ask", "retry", "end"]
    reply: InterviewTurnOut
    audio: InterviewAudioOut
    tts_ok: bool
    session: InterviewOut


class InterviewStartOut(BaseModel):
    session: InterviewOut
    reply: InterviewTurnOut
    audio: InterviewAudioOut
    tts_ok: bool


class InterviewMetaOut(BaseModel):
    target_language: str
    ui_language: str
    level: str | None
    learned_items: int
    learned_sample: list[str]
    completed_lessons: int
    stages: list[dict[str, Any]]
    xp_reward: int
    next_stage_hint: dict[str, Any] | None
    active_resume_id: str | None
    storage_used_bytes: int = 0
    storage_limit_bytes: int = 0
    recording_count: int = 0
    # Só o owner vê o uso total do servidor (cota compartilhada de 10 GB).
    server_used_bytes: int | None = None
    server_limit_bytes: int | None = None
