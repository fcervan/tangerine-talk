"""Rotas por papel: texto, STT, TTS e imagem.

Cobre a gravação das rotas, a validação por papel e a ordem usada pelo tutor.
"""

from __future__ import annotations

import base64
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.providers import client as provider_client

from .helpers import login, make_user

OPENAI_KEY = "sk-chave-de-teste-1234567890"
GROQ_KEY = "gsk-chave-de-teste-1234567890"


def onboarding_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ui_language": "pt-BR",
        "study_languages": ["ja-JP"],
        "level_band": "A1_A2",
        "program_source": "topics",
        "program_topics": ["travel"],
        "daily_goal_minutes": 15,
    }
    payload.update(overrides)
    return payload


async def test_onboarding_v3_salva_chaves_e_rotas(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "rotas@example.com")
    await login(client, "rotas@example.com")

    response = await client.post(
        "/me/onboarding",
        json=onboarding_payload(
            provider_keys=[
                {"provider": "openai", "api_key": OPENAI_KEY},
                {"provider": "groq", "api_key": GROQ_KEY},
            ],
            model_routes={
                "routes": {
                    "text": [
                        {"provider": "openai", "model": "gpt-4.1-mini"},
                        {"provider": "groq", "model": "llama-3.3-70b-versatile"},
                    ],
                    "tts": [{"provider": "openai", "model": "gpt-4o-mini-tts", "voice": "nova"}],
                    "stt": [],
                    "image": [],
                }
            },
        ),
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["inference_provider"] == "openai"
    assert data["inference_fallbacks"] == ["groq"]

    listed_response = await client.get("/me/providers")
    listed = listed_response.json()
    assert [item["provider"] for item in listed["items"]] == ["openai", "groq"]
    assert listed["items"][0]["key_hint"] == "sk-…7890"
    assert OPENAI_KEY not in listed_response.text

    routes = listed["routes"]
    assert [item["provider"] for item in routes["text"]] == ["openai", "groq"]
    assert routes["text"][0]["model"] == "gpt-4.1-mini"
    assert routes["tts"][0]["voice"] == "nova"
    assert routes["stt"] == []
    assert routes["image"] == []


async def test_rota_de_texto_exige_pelo_menos_um_provedor(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "vazio@example.com")
    await login(client, "vazio@example.com")

    response = await client.put(
        "/me/providers/routes",
        json={"routes": {"text": []}},
    )

    assert response.status_code == 422, response.text


async def test_rota_exige_chave_cadastrada(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "sem-chave@example.com")
    await login(client, "sem-chave@example.com")

    response = await client.put(
        "/me/providers/routes",
        json={"routes": {"text": [{"provider": "openai", "model": "gpt-4.1-mini"}]}},
    )

    assert response.status_code == 422, response.text
    assert "chave" in response.json()["detail"].lower()


async def test_rota_recusa_provedor_sem_a_capacidade(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "sem-tts@example.com")
    await login(client, "sem-tts@example.com")
    await client.post(
        "/me/providers", json={"provider": "groq", "api_key": GROQ_KEY}
    )

    response = await client.put(
        "/me/providers/routes",
        json={"routes": {"tts": [{"provider": "groq", "model": "whisper-large-v3"}]}},
    )

    assert response.status_code == 422, response.text
    assert "não atende" in response.json()["detail"]


async def test_put_de_rotas_substitui_a_ordem_anterior(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "ordem@example.com")
    await login(client, "ordem@example.com")
    await client.post("/me/providers", json={"provider": "openai", "api_key": OPENAI_KEY})
    await client.post("/me/providers", json={"provider": "groq", "api_key": GROQ_KEY})

    await client.put(
        "/me/providers/routes",
        json={
            "routes": {
                "text": [
                    {"provider": "openai", "model": "gpt-4.1-mini"},
                    {"provider": "groq", "model": "llama-3.3-70b-versatile"},
                ]
            }
        },
    )
    await client.put(
        "/me/providers/routes",
        json={"routes": {"text": [{"provider": "groq", "model": "llama-3.3-70b-versatile"}]}},
    )

    routes = (await client.get("/me/providers")).json()["routes"]
    assert [item["provider"] for item in routes["text"]] == ["groq"]

    chain = (await client.get("/me/providers/route?task=text")).json()["chain"]
    assert [item["provider"] for item in chain] == ["groq"]
    assert chain[0]["model"] == "llama-3.3-70b-versatile"


async def test_rota_de_audio_ignora_idioma_fora_da_cobertura(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "idioma@example.com")
    await login(client, "idioma@example.com")
    await client.post("/me/providers", json={"provider": "openai", "api_key": OPENAI_KEY})
    await client.put(
        "/me/providers/routes",
        json={"routes": {"tts": [{"provider": "openai", "model": "gpt-4o-mini-tts"}]}},
    )

    dentro = (await client.get("/me/providers/route?task=tts&language=ja-JP")).json()
    assert [item["provider"] for item in dentro["chain"]] == ["openai"]

    fora = (await client.get("/me/providers/route?task=tts&language=ko-KR")).json()
    assert fora["chain"] == []


async def test_remover_credencial_remove_as_rotas(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "remove@example.com")
    await login(client, "remove@example.com")
    await client.post("/me/providers", json={"provider": "openai", "api_key": OPENAI_KEY})
    await client.put(
        "/me/providers/routes",
        json={"routes": {"text": [{"provider": "openai", "model": "gpt-4.1-mini"}]}},
    )

    assert (await client.delete("/me/providers/openai")).status_code == 204

    routes = (await client.get("/me/providers")).json()["routes"]
    assert routes["text"] == []


async def test_export_lista_rotas_sem_chaves(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "export-rotas@example.com")
    await login(client, "export-rotas@example.com")
    await client.post(
        "/me/onboarding",
        json=onboarding_payload(
            provider_keys=[{"provider": "openai", "api_key": OPENAI_KEY}],
            model_routes={
                "routes": {"text": [{"provider": "openai", "model": "gpt-4.1-mini"}]}
            },
        ),
    )

    response = await client.get("/me/export")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["model_routes"]["text"][0]["provider"] == "openai"
    assert body["model_routes"]["text"][0]["model"] == "gpt-4.1-mini"
    assert OPENAI_KEY not in response.text


async def test_anthropic_usa_o_formato_proprio(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await make_user(session, "anthropic@example.com")
    await login(client, "anthropic@example.com")
    await client.post(
        "/me/providers", json={"provider": "anthropic", "api_key": "sk-ant-teste-123456"}
    )
    await client.put(
        "/me/providers/routes",
        json={
            "routes": {
                "text": [{"provider": "anthropic", "model": "claude-sonnet-4-5"}],
            }
        },
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/messages"
        assert request.headers["x-api-key"] == "sk-ant-teste-123456"
        assert request.headers["anthropic-version"] == "2023-06-01"
        assert "Authorization" not in request.headers
        payload = httpx.Response(200, json={"content": [{"type": "text", "text": "olá"}]})
        return payload

    real_client = httpx.AsyncClient

    def fake_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), timeout=5.0)

    monkeypatch.setattr(provider_client.httpx, "AsyncClient", fake_client)

    response = await client.post(
        "/tutor/chat",
        json={
            "messages": [
                {"role": "system", "content": "Você é um tutor."},
                {"role": "user", "content": "Oi"},
            ],
            "task": "chat",
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["content"] == "olá"
    assert body["provider"] == "anthropic"
    assert body["model"] == "claude-sonnet-4-5"


async def test_azure_fala_no_formato_proprio(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Azure Speech usa SSML e a chave no header próprio (não Bearer)."""
    azure_key = "azure-chave-de-teste-123456"
    await make_user(session, "azure@example.com")
    await login(client, "azure@example.com")
    await client.post("/me/providers", json={"provider": "azure", "api_key": azure_key})
    await client.put(
        "/me/providers/routes",
        json={"routes": {"tts": [{"provider": "azure", "model": "azure-speech"}]}},
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "eastus.tts.speech.microsoft.com"
        assert request.url.path == "/cognitiveservices/v1"
        assert request.headers["Ocp-Apim-Subscription-Key"] == azure_key
        assert "Authorization" not in request.headers
        assert request.headers["X-Microsoft-OutputFormat"] == "audio-24khz-48kbitrate-mono-mp3"
        body = request.content.decode("utf-8")
        assert "<speak" in body and "es-ES-ElviraNeural" in body
        return httpx.Response(
            200, headers={"content-type": "audio/mpeg"}, content=b"ID3fake-audio"
        )

    real_client = httpx.AsyncClient

    def fake_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), timeout=5.0)

    monkeypatch.setattr(provider_client.httpx, "AsyncClient", fake_client)

    response = await client.post(
        "/tutor/tts", json={"text": "Hola, ¿cómo estás?", "language": "es-ES"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["provider"] == "azure"
    assert body["audio_base64"]
    assert body["content_type"] == "audio/mpeg"


async def test_azure_transcreve_audio_wav(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    azure_key = "azure-chave-de-teste-123456"
    await make_user(session, "azure-stt@example.com")
    await login(client, "azure-stt@example.com")
    await client.post("/me/providers", json={"provider": "azure", "api_key": azure_key})
    await client.put(
        "/me/providers/routes",
        json={"routes": {"stt": [{"provider": "azure", "model": "azure-speech"}]}},
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "eastus.stt.speech.microsoft.com"
        assert request.url.params["language"] == "es-ES"
        assert request.headers["Ocp-Apim-Subscription-Key"] == azure_key
        assert request.headers["content-type"] == "audio/wav"
        assert request.content.startswith(b"RIFF")
        return httpx.Response(
            200, json={"DisplayText": "Hola mundo", "RecognitionStatus": "Success"}
        )

    real_client = httpx.AsyncClient

    def fake_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), timeout=5.0)

    monkeypatch.setattr(provider_client.httpx, "AsyncClient", fake_client)

    audio = base64.b64encode(b"RIFF....WAVEfmt ").decode()
    response = await client.post(
        "/tutor/stt",
        json={"audio_base64": audio, "content_type": "audio/wav", "language": "es-ES"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["text"] == "Hola mundo"
    assert body["provider"] == "azure"
