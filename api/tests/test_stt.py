"""STT: o idioma enviado ao Whisper precisa ser ISO-639-1."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ProviderCredential
from app.providers import client as provider_client
from app.providers.client import RouteTarget

from .helpers import login, make_user


async def test_stt_normaliza_locale_para_codigo_iso(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(session, "stt@example.com")
    await login(client, "stt@example.com")
    created = await client.post(
        "/me/providers", json={"provider": "groq", "api_key": "gsk_chave_de_teste_123456"}
    )
    assert created.status_code == 201, created.text

    credential = (
        await session.execute(
            select(ProviderCredential).where(ProviderCredential.user_id == user.id)
        )
    ).scalar_one()
    target = RouteTarget(
        provider="groq",
        model="whisper-large-v3-turbo",
        voice=None,
        credential=credential,
    )

    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = request.content
        return httpx.Response(200, json={"text": "hello world"})

    real_client = httpx.AsyncClient

    def fake_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), timeout=5.0)

    monkeypatch.setattr(provider_client.httpx, "AsyncClient", fake_client)

    result = await provider_client.stt_transcribe(
        target, b"RIFF-fake-wav", content_type="audio/wav", language="en-US"
    )

    assert result.ok is True
    assert result.text == "hello world"
    # O multipart precisa levar "en", nunca "en-US" (o Whisper recusa 400).
    body = seen["body"]
    assert b'name="language"' in body
    assert b"\r\n\r\nen\r\n" in body
    assert b"en-US" not in body
