"""Catálogo estático de provedores e roteamento por tarefa.

Capacidades e ordem de fallback são decisão do produto: nunca vêm do cliente.
O catálogo é a única lista de slugs aceitos pela API.

A partir da Fase A, o produto separa **credencial** (chave por provedor) de
**rota** (provedor + modelo + voz por papel). O catálogo descreve o que cada
provedor sabe fazer; a escolha de quem atende cada papel fica em
`provider_routes`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from ..i18n import SUPPORTED_TARGET_LANGUAGES

ProviderSlug = Literal[
    "anthropic",
    "azure",
    "groq",
    "nvidia",
    "ollama_cloud",
    "ollama",
    "openai",
    "openrouter",
    "kokoro",
]
Capability = Literal[
    "chat",
    "stream",
    "structured",
    "vision",
    "embeddings",
    "tts",
    "stt",
    "image",
]
TaskName = Literal["text", "chat", "feedback", "correction", "embedding", "tts", "stt", "image"]
EngineKind = Literal["http", "local_tts"]
ApiStyle = Literal["openai", "anthropic"]

@dataclass(frozen=True, slots=True)
class VoiceSpec:
    """Voz disponível para TTS. `language="multi"` serve qualquer idioma."""

    id: str
    label: str
    language: str
    gender: Literal["female", "male", "neutral"] = "neutral"


@dataclass(frozen=True, slots=True)
class ProviderSpec:
    slug: str
    label: str
    default_base_url: str
    default_model: str
    capabilities: frozenset[Capability]
    needs_key: bool
    cloud: bool
    fallback_order: int
    key_url: str
    kind: EngineKind = "http"
    api_style: ApiStyle = "openai"
    tts_languages: frozenset[str] | None = None
    stt_languages: frozenset[str] | None = None
    voices: tuple[VoiceSpec, ...] = ()
    # Modelo sugerido por papel: o mesmo provedor usa modelos diferentes
    # para texto e para imagem, por exemplo.
    role_models: dict[str, str] = field(default_factory=dict)

    def model_for(self, role: str) -> str:
        """Modelo padrão do provedor para um papel."""
        return self.role_models.get(role, self.default_model)


_SUPPORTED_LANGUAGES = frozenset(SUPPORTED_TARGET_LANGUAGES)

_OPENAI_VOICES: tuple[VoiceSpec, ...] = (
    VoiceSpec("alloy", "Alloy", "multi", "neutral"),
    VoiceSpec("ash", "Ash", "multi", "male"),
    VoiceSpec("ballad", "Ballad", "multi", "male"),
    VoiceSpec("coral", "Coral", "multi", "female"),
    VoiceSpec("echo", "Echo", "multi", "male"),
    VoiceSpec("fable", "Fable", "multi", "neutral"),
    VoiceSpec("nova", "Nova", "multi", "female"),
    VoiceSpec("onyx", "Onyx", "multi", "male"),
    VoiceSpec("sage", "Sage", "multi", "female"),
    VoiceSpec("shimmer", "Shimmer", "multi", "female"),
    VoiceSpec("verse", "Verse", "multi", "male"),
)

# Vozes do motor local (Kokoro v1.0). Cada voz é de um idioma só; a ordem
# começa pela de melhor qualidade disponível para aquele idioma.
_KOKORO_VOICES: tuple[VoiceSpec, ...] = (
    # Inglês americano
    VoiceSpec("af_heart", "Heart", "en-US", "female"),
    VoiceSpec("af_bella", "Bella", "en-US", "female"),
    VoiceSpec("af_nicole", "Nicole", "en-US", "female"),
    VoiceSpec("af_sarah", "Sarah", "en-US", "female"),
    VoiceSpec("am_michael", "Michael", "en-US", "male"),
    VoiceSpec("am_fenrir", "Fenrir", "en-US", "male"),
    VoiceSpec("am_puck", "Puck", "en-US", "male"),
    # Espanhol
    VoiceSpec("ef_dora", "Dora", "es-ES", "female"),
    VoiceSpec("em_alex", "Alex", "es-ES", "male"),
    VoiceSpec("em_santa", "Santa", "es-ES", "male"),
    # Francês
    VoiceSpec("ff_siwis", "Siwis", "fr-FR", "female"),
    # Italiano
    VoiceSpec("if_sara", "Sara", "it-IT", "female"),
    VoiceSpec("im_nicola", "Nicola", "it-IT", "male"),
    # Japonês
    VoiceSpec("jf_alpha", "Alpha", "ja-JP", "female"),
    VoiceSpec("jf_gongitsune", "Gongitsune", "ja-JP", "female"),
    VoiceSpec("jf_nezumi", "Nezumi", "ja-JP", "female"),
    VoiceSpec("jf_tebukuro", "Tebukuro", "ja-JP", "female"),
    VoiceSpec("jm_kumo", "Kumo", "ja-JP", "male"),
    # Português brasileiro
    VoiceSpec("pf_dora", "Dora", "pt-BR", "female"),
    VoiceSpec("pm_alex", "Alex", "pt-BR", "male"),
    VoiceSpec("pm_santa", "Santa", "pt-BR", "male"),
    # Chinês mandarim
    VoiceSpec("zf_xiaoxiao", "Xiaoxiao", "zh-CN", "female"),
    VoiceSpec("zf_xiaoyi", "Xiaoyi", "zh-CN", "female"),
    VoiceSpec("zf_xiaobei", "Xiaobei", "zh-CN", "female"),
    VoiceSpec("zf_xiaoni", "Xiaoni", "zh-CN", "female"),
    VoiceSpec("zm_yunxi", "Yunxi", "zh-CN", "male"),
    VoiceSpec("zm_yunjian", "Yunjian", "zh-CN", "male"),
    VoiceSpec("zm_yunxia", "Yunxia", "zh-CN", "male"),
    VoiceSpec("zm_yunyang", "Yunyang", "zh-CN", "male"),
)


PROVIDERS: dict[str, ProviderSpec] = {
    "azure": ProviderSpec(
        slug="azure",
        label="Azure Speech",
        # Endpoint REST de TTS da região; a chave é do recurso Speech.
        default_base_url="https://eastus.api.cognitive.microsoft.com",
        default_model="azure-speech",
        capabilities=frozenset({"tts", "stt"}),
        needs_key=True,
        cloud=True,
        fallback_order=7,
        key_url="https://portal.azure.com/#create/Microsoft.CognitiveServicesSpeechServices",
        tts_languages=_SUPPORTED_LANGUAGES,
        stt_languages=_SUPPORTED_LANGUAGES,
        role_models={"tts": "azure-speech", "stt": "azure-speech"},
    ),
    "anthropic": ProviderSpec(
        slug="anthropic",
        label="Anthropic",
        default_base_url="https://api.anthropic.com",
        default_model="claude-sonnet-4-5",
        capabilities=frozenset({"chat", "stream", "vision"}),
        needs_key=True,
        cloud=True,
        fallback_order=4,
        key_url="https://console.anthropic.com/settings/keys",
        api_style="anthropic",
    ),
    "groq": ProviderSpec(
        slug="groq",
        label="Groq",
        default_base_url="https://api.groq.com/openai/v1",
        default_model="llama-3.3-70b-versatile",
        capabilities=frozenset({"chat", "stream", "structured", "stt"}),
        needs_key=True,
        cloud=True,
        fallback_order=0,
        key_url="https://console.groq.com/keys",
        stt_languages=_SUPPORTED_LANGUAGES,
    ),
    "nvidia": ProviderSpec(
        slug="nvidia",
        label="Nvidia",
        default_base_url="https://integrate.api.nvidia.com/v1",
        default_model="meta/llama-3.3-70b-instruct",
        capabilities=frozenset(
            {"chat", "stream", "structured", "vision", "embeddings"}
        ),
        needs_key=True,
        cloud=True,
        fallback_order=5,
        key_url="https://build.nvidia.com/",
    ),
    "ollama_cloud": ProviderSpec(
        slug="ollama_cloud",
        label="Ollama Cloud",
        default_base_url="https://ollama.com/v1",
        default_model="gpt-oss:120b",
        capabilities=frozenset({"chat", "stream", "structured"}),
        needs_key=True,
        cloud=True,
        fallback_order=1,
        key_url="https://ollama.com/settings/keys",
    ),
    "ollama": ProviderSpec(
        slug="ollama",
        label="Ollama Local",
        default_base_url="http://127.0.0.1:11434/v1",
        default_model="llama3.2",
        capabilities=frozenset({"chat", "stream", "structured", "embeddings"}),
        needs_key=False,
        cloud=False,
        fallback_order=99,
        key_url="",
    ),
    "openai": ProviderSpec(
        slug="openai",
        label="OpenAI",
        default_base_url="https://api.openai.com/v1",
        default_model="gpt-4.1-mini",
        capabilities=frozenset(
            {
                "chat",
                "stream",
                "structured",
                "vision",
                "embeddings",
                "tts",
                "stt",
                "image",
            }
        ),
        needs_key=True,
        cloud=True,
        fallback_order=3,
        key_url="https://platform.openai.com/api-keys",
        tts_languages=_SUPPORTED_LANGUAGES,
        stt_languages=_SUPPORTED_LANGUAGES,
        voices=_OPENAI_VOICES,
        role_models={"image": "gpt-image-1"},
    ),
    "openrouter": ProviderSpec(
        slug="openrouter",
        label="OpenRouter",
        default_base_url="https://openrouter.ai/api/v1",
        default_model="openai/gpt-4o-mini",
        capabilities=frozenset({"chat", "stream", "structured", "vision"}),
        needs_key=True,
        cloud=True,
        fallback_order=2,
        key_url="https://openrouter.ai/keys",
    ),
    "kokoro": ProviderSpec(
        slug="kokoro",
        label="Kokoro (local)",
        default_base_url="",
        default_model="kokoro-v1.0",
        capabilities=frozenset({"tts"}),
        needs_key=False,
        cloud=False,
        fallback_order=98,
        key_url="",
        kind="local_tts",
        tts_languages=_SUPPORTED_LANGUAGES,
        voices=_KOKORO_VOICES,
    ),
}

# Ordem legada, usada apenas para usuários sem rotas (compatibilidade da
# migration 0009). A ordem real agora vem de `provider_routes`.
FALLBACK_ORDER: tuple[str, ...] = (
    "groq",
    "ollama_cloud",
    "openrouter",
    "openai",
    "anthropic",
    "nvidia",
    "ollama",
)

TASK_CAPABILITIES: dict[TaskName, frozenset[Capability]] = {
    "text": frozenset({"chat"}),
    "chat": frozenset({"chat"}),
    "feedback": frozenset({"chat"}),
    "correction": frozenset({"chat"}),
    "embedding": frozenset({"embeddings"}),
    "tts": frozenset({"tts"}),
    "stt": frozenset({"stt"}),
    "image": frozenset({"image"}),
}


def get_spec(slug: str) -> ProviderSpec | None:
    return PROVIDERS.get(slug)


def provider_languages(spec: ProviderSpec, role: TaskName) -> frozenset[str] | None:
    """Idiomas aceitos pelo provedor num papel. `None` = sem restrição."""
    if role == "tts":
        return spec.tts_languages
    if role == "stt":
        return spec.stt_languages
    return None


def voices_for(spec: ProviderSpec, language: str) -> tuple[VoiceSpec, ...]:
    """Vozes do provedor para o idioma alvo (inclui as multilíngues)."""
    base = language.split("-", 1)[0].lower()
    result = [
        voice
        for voice in spec.voices
        if voice.language in {"multi", language}
        or voice.language.split("-", 1)[0].lower() == base
    ]
    return tuple(result)


def default_voice_for(spec: ProviderSpec, language: str) -> str | None:
    """Primeira voz do provedor para o idioma (a de melhor qualidade)."""
    voices = voices_for(spec, language)
    return voices[0].id if voices else None


def public_catalog() -> list[dict[str, object]]:
    """Metadados seguros para a UI. Não inclui chave nem segredo.

    Ordem alfabética pelo rótulo; o front reordena com `Intl.Collator` para
    respeitar o locale ativo.
    """
    return [
        {
            "slug": spec.slug,
            "label": spec.label,
            "capabilities": sorted(spec.capabilities),
            "needs_key": spec.needs_key,
            "cloud": spec.cloud,
            "default_model": spec.default_model,
            "key_url": spec.key_url,
            "kind": spec.kind,
            "api_style": spec.api_style,
            "tts_languages": (
                sorted(spec.tts_languages) if spec.tts_languages is not None else None
            ),
            "stt_languages": (
                sorted(spec.stt_languages) if spec.stt_languages is not None else None
            ),
            "role_models": dict(spec.role_models),
            "voices": [
                {
                    "id": voice.id,
                    "label": voice.label,
                    "language": voice.language,
                    "gender": voice.gender,
                }
                for voice in spec.voices
            ],
        }
        for spec in sorted(PROVIDERS.values(), key=lambda item: item.label.casefold())
    ]
