"""Motor de voz local (Kokoro).

Os testes nunca baixam nem carregam o modelo: o engine é simulado. O que
importa aqui é o contrato — voz por idioma, cache, concorrência e as mensagens
de erro quando o motor não está instalado.
"""

from __future__ import annotations

import io
import wave
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.providers import kokoro
from app.providers.catalog import (
    default_voice_for,
    get_spec,
    public_catalog,
    voices_for,
)

from .helpers import login, make_user

OPENAI_KEY = "sk-chave-de-teste-1234567890"


def _wav_bytes(seconds: float = 0.2) -> bytes:
    """WAV mínimo para fingir uma saída do engine."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(24_000)
        handle.writeframes(b"\x00\x00" * int(24_000 * seconds))
    return buffer.getvalue()


class FakeEngine:
    """Dublê do `kokoro_onnx.Kokoro`."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def create(
        self,
        text: str,
        voice: str,
        speed: float = 1.0,
        lang: str = "en-us",
    ) -> tuple[Any, int]:
        self.calls.append(
            {"text": text, "voice": voice, "speed": speed, "lang": lang}
        )
        return [0.0, 0.1, 0.2], 24_000


@pytest.fixture
def fake_engine(monkeypatch: pytest.MonkeyPatch) -> FakeEngine:
    engine = FakeEngine()
    monkeypatch.setattr(kokoro, "_engine", engine)
    monkeypatch.setattr(kokoro, "is_available", lambda: True)
    return engine


@pytest.fixture(autouse=True)
def temp_cache(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "kokoro_cache_dir", str(tmp_path / "cache"))
    kokoro.reset_engine()


# --------------------------------------------------------------------------
# Catálogo
# --------------------------------------------------------------------------


def test_catalogo_tem_o_motor_local() -> None:
    spec = get_spec("kokoro")
    assert spec is not None
    assert spec.kind == "local_tts"
    assert spec.needs_key is False
    assert spec.cloud is False
    assert spec.capabilities == frozenset({"tts"})
    assert spec.default_model == "kokoro-v1.0"


def test_catalogo_alfabetico_com_o_motor_local() -> None:
    labels = [item["label"] for item in public_catalog()]
    assert labels == sorted(labels, key=str.casefold)
    assert labels.index("Kokoro (local)") < labels.index("Nvidia")


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("pt-BR", "pf_dora"),
        ("en-US", "af_heart"),
        ("es-ES", "ef_dora"),
        ("fr-FR", "ff_siwis"),
        ("it-IT", "if_sara"),
        ("ja-JP", "jf_alpha"),
        ("zh-CN", "zf_xiaoxiao"),
    ],
)
def test_cada_idioma_tem_voz(language: str, expected: str) -> None:
    spec = get_spec("kokoro")
    assert spec is not None
    assert default_voice_for(spec, language) == expected
    assert voices_for(spec, language)


def test_vozes_do_motor_local_sao_por_idioma() -> None:
    spec = get_spec("kokoro")
    assert spec is not None
    Languages = {voice.language for voice in spec.voices}
    assert Languages == {"en-US", "es-ES", "fr-FR", "it-IT", "ja-JP", "pt-BR", "zh-CN"}


def test_espeak_por_idioma() -> None:
    assert kokoro.espeak_lang("pt-BR") == "pt-br"
    assert kokoro.espeak_lang("zh-CN") == "cmn"
    assert kokoro.espeak_lang("ja-JP") == "ja"
    assert kokoro.espeak_lang("en-GB") == "en-us"


# --------------------------------------------------------------------------
# Motor
# --------------------------------------------------------------------------


async def test_sintese_devolve_wav(fake_engine: FakeEngine) -> None:
    audio = await kokoro.synthesize("Bom dia", voice="pf_dora", language="pt-BR")
    assert audio.startswith(b"RIFF")
    assert fake_engine.calls[0]["voice"] == "pf_dora"
    assert fake_engine.calls[0]["lang"] == "pt-br"


async def test_cache_evita_segunda_inferencia(fake_engine: FakeEngine) -> None:
    first = await kokoro.synthesize("Bom dia", voice="pf_dora", language="pt-BR")
    second = await kokoro.synthesize("Bom dia", voice="pf_dora", language="pt-BR")
    assert first == second
    assert len(fake_engine.calls) == 1


async def test_voz_diferente_usa_chave_de_cache_diferente(
    fake_engine: FakeEngine,
) -> None:
    await kokoro.synthesize("Bom dia", voice="pf_dora", language="pt-BR")
    await kokoro.synthesize("Bom dia", voice="pm_alex", language="pt-BR")
    assert len(fake_engine.calls) == 2


async def test_motor_ausente_da_mensagem_clara(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(kokoro, "is_available", lambda: False)
    kokoro.reset_engine()
    with pytest.raises(kokoro.KokoroUnavailableError) as excinfo:
        await kokoro.synthesize("Bom dia", voice="pf_dora", language="pt-BR")
    assert "não está instalado" in str(excinfo.value)


async def test_texto_vazio_e_erro_de_entrada(fake_engine: FakeEngine) -> None:
    with pytest.raises(kokoro.KokoroInputError):
        await kokoro.synthesize("   ", voice="pf_dora", language="pt-BR")


def test_modelo_ausente_motor_indisponivel(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "kokoro_model_path", str(tmp_path / "nao-existe.onnx"))
    monkeypatch.setattr(settings, "kokoro_voices_path", str(tmp_path / "nao-existe.bin"))
    assert kokoro.is_available() is False


# --------------------------------------------------------------------------
# Integração com a API
# --------------------------------------------------------------------------


async def test_rota_local_entra_sem_credencial(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "local@example.com")
    await login(client, "local@example.com")
    await client.post(
        "/me/providers",
        json={"provider": "openai", "api_key": OPENAI_KEY},
    )

    response = await client.put(
        "/me/providers/routes",
        json={
            "routes": {
                "text": [{"provider": "openai", "model": "gpt-4.1-mini"}],
                "tts": [{"provider": "kokoro", "model": "kokoro-v1.0", "voice": "pf_dora"}],
                "stt": [],
                "image": [],
            }
        },
    )
    assert response.status_code == 200
    routes = response.json()["routes"]
    assert routes["tts"][0]["provider"] == "kokoro"

    # Não existe credencial do Kokoro: a credencial é do OpenAI (chave do texto).
    items = response.json()["items"]
    assert all(item["provider"] != "kokoro" for item in items)


async def test_cadeia_tts_inclui_o_motor_local(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "cadeia@example.com")
    await login(client, "cadeia@example.com")
    await client.post(
        "/me/providers",
        json={"provider": "openai", "api_key": OPENAI_KEY},
    )
    await client.put(
        "/me/providers/routes",
        json={
            "routes": {
                "text": [{"provider": "openai", "model": "gpt-4.1-mini"}],
                "tts": [{"provider": "kokoro", "model": "kokoro-v1.0", "voice": "pf_dora"}],
                "stt": [],
                "image": [],
            }
        },
    )

    response = await client.get("/me/providers/route?task=tts&language=pt-BR")
    assert response.status_code == 200
    chain = response.json()["chain"]
    assert [item["provider"] for item in chain] == ["kokoro"]
    assert chain[0]["voice"] == "pf_dora"


async def test_cadeia_tts_respeita_o_idioma(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "idioma@example.com")
    await login(client, "idioma@example.com")
    await client.post(
        "/me/providers",
        json={"provider": "openai", "api_key": OPENAI_KEY},
    )
    await client.put(
        "/me/providers/routes",
        json={
            "routes": {
                "text": [{"provider": "openai", "model": "gpt-4.1-mini"}],
                "tts": [{"provider": "kokoro", "model": "kokoro-v1.0", "voice": "pf_dora"}],
                "stt": [],
                "image": [],
            }
        },
    )

    response = await client.get("/me/providers/route?task=tts&language=ko-KR")
    assert response.json()["chain"] == []


async def test_tutor_tts_usa_o_motor_local(
    client: AsyncClient,
    session: AsyncSession,
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(kokoro, "is_available", lambda: True)
    await make_user(session, "tutor@example.com")
    await login(client, "tutor@example.com")
    await client.post(
        "/me/providers",
        json={"provider": "openai", "api_key": OPENAI_KEY},
    )
    await client.put(
        "/me/providers/routes",
        json={
            "routes": {
                "text": [{"provider": "openai", "model": "gpt-4.1-mini"}],
                "tts": [{"provider": "kokoro", "model": "kokoro-v1.0", "voice": "pf_dora"}],
                "stt": [],
                "image": [],
            }
        },
    )

    response = await client.post(
        "/tutor/tts", json={"text": "Bom dia", "language": "pt-BR"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["provider"] == "kokoro"
    assert body["content_type"] == "audio/wav"
    assert body["audio_base64"]
    assert fake_engine.calls[0]["voice"] == "pf_dora"


async def test_tutor_tts_fala_telefone_digito_a_digito(
    client: AsyncClient,
    session: AsyncSession,
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(kokoro, "is_available", lambda: True)
    await make_user(session, "telefone@example.com")
    await login(client, "telefone@example.com")
    await client.post(
        "/me/providers",
        json={"provider": "openai", "api_key": OPENAI_KEY},
    )
    await client.put(
        "/me/providers/routes",
        json={
            "routes": {
                "text": [{"provider": "openai", "model": "gpt-4.1-mini"}],
                "tts": [{"provider": "kokoro", "model": "kokoro-v1.0", "voice": "af_heart"}],
                "stt": [],
                "image": [],
            }
        },
    )

    response = await client.post(
        "/tutor/tts",
        json={"text": "My phone is 11993774082", "language": "en-US"},
    )
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert fake_engine.calls[0]["text"] == "My phone is 1 1 9 9 3 7 7 4 0 8 2"


async def test_teste_do_motor_local_devolve_audio(
    client: AsyncClient,
    session: AsyncSession,
    fake_engine: FakeEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(kokoro, "is_available", lambda: True)
    await make_user(session, "teste-local@example.com")
    await login(client, "teste-local@example.com")

    response = await client.post("/me/providers/kokoro/test?task=tts&language=pt-BR")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["content_type"] == "audio/wav"
    assert body["audio_base64"]


async def test_motor_local_ausente_responde_sem_quebrar(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(kokoro, "is_available", lambda: False)
    kokoro.reset_engine()
    await make_user(session, "sem-motor@example.com")
    await login(client, "sem-motor@example.com")

    response = await client.post("/me/providers/kokoro/test?task=tts&language=pt-BR")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert "não está instalado" in body["message"]


async def test_catalogo_publico_nao_expoe_segredo(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "catalogo@example.com")
    await login(client, "catalogo@example.com")
    response = await client.get("/me/providers")
    assert response.status_code == 200
    catalog = response.json()["catalog"]
    kokoro_item = next(item for item in catalog if item["slug"] == "kokoro")
    assert kokoro_item["needs_key"] is False
    assert kokoro_item["kind"] == "local_tts"
    assert kokoro_item["voices"]
    assert "api_key" not in kokoro_item
