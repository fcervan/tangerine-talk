"""Chave mestra e corpo das requisições aos provedores."""

from __future__ import annotations

import pytest

from app.config import Settings
from app.providers.client import _retry_after_seconds, build_chat_body


def test_chave_mestra_persiste_entre_processos(tmp_path) -> None:
    """Em desenvolvimento a chave é gravada em disco e sobrevive ao restart."""
    path = tmp_path / "app_secret_key"

    first = Settings(app_env="dev", app_secret_key="", secret_key_file=str(path))
    first.ensure_secret_key()
    assert first.app_secret_key
    assert path.exists()

    second = Settings(app_env="dev", app_secret_key="", secret_key_file=str(path))
    second.ensure_secret_key()
    assert second.app_secret_key == first.app_secret_key


def test_producao_exige_chave_mestra_no_ambiente() -> None:
    settings = Settings(app_env="production", app_secret_key="")
    with pytest.raises(RuntimeError, match="APP_SECRET_KEY"):
        settings.ensure_secret_key()


def test_corpo_de_chat_usa_max_completion_tokens_em_modelo_de_raciocinio() -> None:
    body = build_chat_body(
        "groq",
        "openai/gpt-oss-120b",
        [{"role": "user", "content": "oi"}],
        temperature=0.5,
        max_tokens=6000,
    )
    assert body["max_completion_tokens"] == 6000
    assert "max_tokens" not in body
    # O raciocínio longo só consome orçamento e latência.
    assert body["reasoning_effort"] == "low"


def test_corpo_de_chat_com_modelo_comum() -> None:
    body = build_chat_body(
        "groq",
        "llama-3.3-70b-versatile",
        [{"role": "user", "content": "oi"}],
        temperature=0.5,
        max_tokens=400,
    )
    assert body["max_tokens"] == 400
    assert "max_completion_tokens" not in body
    assert "reasoning_effort" not in body


def test_retry_after_lido_do_header_e_da_mensagem() -> None:
    assert _retry_after_seconds("2.5") == 2.5
    assert _retry_after_seconds(
        None, "Rate limit reached. Please try again in 502.5ms"
    ) == pytest.approx(0.5025)
    assert _retry_after_seconds(None, "Please try again in 30s") == 30.0
    assert _retry_after_seconds(None, "sem informação de espera") is None
