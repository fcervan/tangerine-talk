"""Esquemas de entrada e saída do domínio de identidade."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)

from ..i18n import normalize_locale, validate_target_language
from ..providers.catalog import ProviderSlug
from ..providers.schemas import ModelRoutesIn

Password = Annotated[str, Field(min_length=12, max_length=128)]
Locale = Annotated[
    str,
    Field(min_length=2, max_length=35),
    AfterValidator(normalize_locale),
]
TargetLocale = Annotated[
    str,
    Field(min_length=2, max_length=35),
    AfterValidator(validate_target_language),
]
Level = Literal["ZERO", "A1", "A2", "B1", "B2", "C1", "C2"]
LevelBand = Literal["A1_A2", "B1_B2", "C1_C2", "NONE"]
ProgramSource = Literal["curriculum", "topics"]
ProgramMode = Literal["standard", "curriculum"]
ExerciseMode = Literal["monolingual", "bilingual"]
# Provedores que podem ser escolhidos no onboarding (a ordem de fallback é do catálogo).
InferenceProvider = Literal[
    "anthropic",
    "groq",
    "nvidia",
    "ollama_cloud",
    "ollama",
    "openai",
    "openrouter",
]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    name: str
    role: Literal["owner", "member"]
    ui_language: str
    target_language: str | None = None
    study_languages: list[str] = Field(default_factory=list)
    level: str | None = None
    level_band: str | None = None
    program_source: str | None = None
    program_topics: list[str] = Field(default_factory=list)
    inference_provider: str | None = None
    inference_fallbacks: list[str] = Field(default_factory=list)
    onboarding_completed: bool = False
    settings: dict[str, object] = Field(default_factory=dict)
    created_at: datetime


class MemberOut(UserOut):
    last_login_at: datetime | None = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RegisterIn(BaseModel):
    token: str = Field(min_length=16, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    password: Password


class RegisterPublicIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    password: Password


class InvitePreview(BaseModel):
    email: str
    role: str
    expires_at: datetime


class MeUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    # Só a interface muda por aqui. O idioma alvo é definido no onboarding.
    ui_language: Locale | None = None
    settings: dict[str, object] | None = None
    # Troca do idioma ativo quando estuda mais de um (precisa estar em
    # `study_languages`).
    target_language: str | None = Field(default=None, max_length=35)


class InferenceCredentialIn(BaseModel):
    """Modelo e token de um provedor de inferência informado no onboarding."""

    provider: InferenceProvider
    model: str | None = Field(default=None, max_length=120)
    api_key: str | None = Field(default=None, max_length=512)

    @field_validator("model")
    @classmethod
    def clean_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("api_key")
    @classmethod
    def clean_api_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @model_validator(mode="after")
    def check_fields(self) -> InferenceCredentialIn:
        if not self.model and not self.api_key:
            raise ValueError("Informe o modelo ou o token do provedor.")
        return self


class ProviderKeyIn(BaseModel):
    """Chave (e URL opcional) de um provedor, enviada no onboarding."""

    provider: ProviderSlug
    api_key: str | None = Field(default=None, max_length=512)
    base_url: str | None = Field(default=None, max_length=255)

    @field_validator("api_key")
    @classmethod
    def clean_api_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("base_url")
    @classmethod
    def clean_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip().rstrip("/")
        return stripped or None


class OnboardingIn(BaseModel):
    ui_language: Locale
    study_languages: list[TargetLocale] = Field(min_length=1)
    # Onboarding v3: nível unitário e origem do programa.
    level: Level | None = None
    program_mode: ProgramMode | None = None
    curriculum_document_id: uuid.UUID | None = None
    # Legado do onboarding v2 (aceito para não invalidar clientes antigos).
    level_band: LevelBand | None = None
    program_source: ProgramSource | None = None
    program_topics: list[str] = Field(default_factory=list)
    daily_goal_minutes: int = Field(default=15, ge=5, le=180)
    # Provedores de inferência com modelo e token (a ordem do cadastro é a cadeia).
    inference_credentials: list[InferenceCredentialIn] = Field(default_factory=list)
    # Formato atual: chaves por provedor e rotas por papel.
    provider_keys: list[ProviderKeyIn] = Field(default_factory=list)
    model_routes: ModelRoutesIn | None = None
    # Provedor principal e fallbacks. Opcional: derivados das credenciais acima.
    inference_provider: InferenceProvider | None = None
    inference_fallbacks: list[InferenceProvider] = Field(default_factory=list)
    # Nome do modelo no provedor principal. Livre por enquanto; vazio usa o padrão.
    inference_model: str | None = Field(default=None, max_length=120)

    @field_validator("inference_model")
    @classmethod
    def clean_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("inference_fallbacks")
    @classmethod
    def clean_fallbacks(cls, value: list[str]) -> list[str]:
        """Sem duplicatas e sem repetir o provedor principal."""
        seen: set[str] = set()
        ordered: list[str] = []
        for item in value:
            if item not in seen:
                seen.add(item)
                ordered.append(item)
        return ordered

    @model_validator(mode="after")
    def check_program(self) -> OnboardingIn:
        if self.level is None and self.level_band is None:
            raise ValueError("Informe o nível: ZERO, A1, A2, B1, B2, C1 ou C2.")
        if self.program_mode is None:
            self.program_mode = (
                "curriculum" if self.program_source == "curriculum" else "standard"
            )
        if self.program_mode == "curriculum" and self.curriculum_document_id is None:
            raise ValueError("Envie ou cole um currículo antes de escolher essa opção.")
        return self

    @model_validator(mode="after")
    def check_inference(self) -> OnboardingIn:
        if self.inference_provider is not None:
            self.inference_fallbacks = [
                item for item in self.inference_fallbacks if item != self.inference_provider
            ]
        # Um provedor aparece uma vez só: o primeiro cadastro vence.
        seen: set[str] = set()
        unique: list[InferenceCredentialIn] = []
        for entry in self.inference_credentials:
            if entry.provider in seen:
                continue
            seen.add(entry.provider)
            unique.append(entry)
        self.inference_credentials = unique

        seen_keys: set[str] = set()
        unique_keys: list[ProviderKeyIn] = []
        for key_entry in self.provider_keys:
            if key_entry.provider in seen_keys:
                continue
            seen_keys.add(key_entry.provider)
            unique_keys.append(key_entry)
        self.provider_keys = unique_keys

        if self.model_routes is not None and not self.model_routes.routes.get("text"):
            raise ValueError(
                "Escolha ao menos um provedor para gerar e corrigir exercícios."
            )
        return self


class OnboardingOut(UserOut):
    exercise_mode: ExerciseMode
    # Programas criados no onboarding (um por idioma estudado, primeiro ativo).
    program_ids: list[uuid.UUID] = Field(default_factory=list)
    active_program_id: uuid.UUID | None = None


class UserLanguageOut(BaseModel):
    """Idioma suportado e a situação dele para o usuário."""

    code: str
    enabled: bool
    active: bool = False
    level: str | None = None
    program_status: str | None = None


class UserLanguagesOut(BaseModel):
    languages: list[UserLanguageOut]
    target_language: str | None = None
    default_level: str | None = None


class LanguageAddIn(BaseModel):
    """Habilitar um idioma na trilha: o nível do programa é escolhido aqui."""

    language: TargetLocale
    level: Level


class PasswordChangeIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: Password


class DeleteMeIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class InviteIn(BaseModel):
    email: EmailStr


class InviteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    role: str
    expires_at: datetime
    accepted_at: datetime | None
    created_at: datetime


class InviteCreated(BaseModel):
    invite: InviteOut
    invite_url: str
    email_sent: bool
