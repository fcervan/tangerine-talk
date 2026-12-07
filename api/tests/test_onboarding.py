"""Onboarding: interface e idioma estudado são eixos independentes."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.i18n import base_language, exercise_mode, normalize_locale
from app.models import GenerationJob, LearningProgram, User

from .helpers import login, make_user


def test_normalizacao_de_locale() -> None:
    assert normalize_locale("pt-br") == "pt-BR"
    assert normalize_locale("EN-us") == "en-US"
    assert normalize_locale("zh-hans-cn") == "zh-Hans-CN"
    assert normalize_locale("es-419") == "es-419"
    with pytest.raises(ValueError):
        normalize_locale("pt_br")
    with pytest.raises(ValueError):
        normalize_locale("ingles")


def test_modo_de_exercicio() -> None:
    assert exercise_mode("pt-BR", "ja-JP") == "bilingual"
    assert exercise_mode("en-US", "pt-BR") == "bilingual"
    assert exercise_mode("pt-BR", "pt-PT") == "monolingual"
    assert base_language("zh-Hans-CN") == "zh"


def onboarding_payload(**overrides: Any) -> dict[str, Any]:
    """Payload padrão do onboarding (campos obrigatórios + escolha de inferência)."""
    payload: dict[str, Any] = {
        "ui_language": "pt-BR",
        "study_languages": ["ja-JP"],
        "level_band": "A1_A2",
        "program_source": "topics",
        "program_topics": ["travel"],
        "daily_goal_minutes": 15,
        "inference_provider": "groq",
        "inference_fallbacks": ["ollama_cloud", "openrouter"],
    }
    payload.update(overrides)
    return payload


async def test_onboarding_salva_os_dois_eixos(client: AsyncClient, session: AsyncSession) -> None:
    await make_user(session, "pessoa@example.com")
    await login(client, "pessoa@example.com")

    response = await client.post(
        "/me/onboarding",
        json=onboarding_payload(
            ui_language="en-us",
            daily_goal_minutes=25,
        ),
    )

    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    assert data["ui_language"] == "en-US"
    assert data["target_language"] == "ja-JP"
    assert data["onboarding_completed"] is True
    assert data["exercise_mode"] == "bilingual"
    assert data["settings"]["level_band"] == "A1_A2"
    assert data["settings"]["daily_goal_minutes"] == 25

    user = await session.scalar(select(User).where(User.email == "pessoa@example.com"))
    assert user is not None
    assert user.target_language == "ja-JP"


async def test_onboarding_salva_provedor_de_inferencia(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "inferencia@example.com")
    await login(client, "inferencia@example.com")

    response = await client.post(
        "/me/onboarding",
        json=onboarding_payload(
            inference_provider="openrouter",
            inference_fallbacks=["groq", "ollama_cloud"],
            inference_model="  llama-3.3-70b-versatile  ",
        ),
    )

    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    assert data["inference_provider"] == "openrouter"
    assert data["inference_fallbacks"] == ["groq", "ollama_cloud"]
    assert data["settings"]["inference_model"] == "llama-3.3-70b-versatile"

    user = await session.scalar(select(User).where(User.email == "inferencia@example.com"))
    assert user is not None
    assert user.inference_provider == "openrouter"
    assert list(user.inference_fallbacks) == ["groq", "ollama_cloud"]


async def test_fallback_nao_repete_o_provedor_principal(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "dedup@example.com")
    await login(client, "dedup@example.com")

    response = await client.post(
        "/me/onboarding",
        json=onboarding_payload(
            inference_provider="groq",
            inference_fallbacks=["groq", "openrouter", "openrouter"],
        ),
    )

    assert response.status_code == 200, response.text
    assert response.json()["inference_fallbacks"] == ["openrouter"]


async def test_provedor_de_inferencia_desconhecido_e_rejeitado(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "provedor@example.com")
    await login(client, "provedor@example.com")

    response = await client.post(
        "/me/onboarding",
        json=onboarding_payload(inference_provider="desconhecido"),
    )

    assert response.status_code == 422


async def test_onboarding_cadastra_modelo_e_token_de_cada_provedor(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "tokens@example.com")
    await login(client, "tokens@example.com")

    response = await client.post(
        "/me/onboarding",
        json=onboarding_payload(
            inference_credentials=[
                {
                    "provider": "groq",
                    "model": "llama-3.3-70b-versatile",
                    "api_key": "gsk_token_groq_123456",
                },
                {
                    "provider": "ollama_cloud",
                    "model": "gpt-oss-120b",
                    "api_key": "oc_token_ollama_123456",
                },
                {
                    "provider": "openrouter",
                    "model": "deepseek/deepseek-chat",
                    "api_key": "or_token_openrouter_123456",
                },
            ]
        ),
    )

    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    assert data["inference_provider"] == "groq"
    assert data["inference_fallbacks"] == ["ollama_cloud", "openrouter"]

    providers = (await client.get("/me/providers")).json()
    itens = {item["provider"]: item for item in providers["items"]}
    assert set(itens) == {"groq", "ollama_cloud", "openrouter"}
    assert itens["groq"]["model"] == "llama-3.3-70b-versatile"
    assert itens["ollama_cloud"]["model"] == "gpt-oss-120b"
    assert itens["openrouter"]["model"] == "deepseek/deepseek-chat"

    # O token nunca volta para o cliente.
    assert "gsk_token_groq_123456" not in response.text
    assert "oc_token_ollama_123456" not in response.text
    assert "or_token_openrouter_123456" not in response.text
    assert "gsk_token_groq_123456" not in (await client.get("/me/export")).text

    chain = (await client.get("/me/providers/route?task=chat")).json()
    assert [item["provider"] for item in chain["chain"]] == [
        "groq",
        "ollama_cloud",
        "openrouter",
    ]


async def test_onboarding_atualiza_modelo_sem_trocar_o_token(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "update@example.com")
    await login(client, "update@example.com")
    criado = await client.post(
        "/me/providers",
        json={"provider": "groq", "api_key": "gsk_token_antigo_123456"},
    )
    assert criado.status_code == 201, criado.text
    hint_antigo = criado.json()["key_hint"]

    response = await client.post(
        "/me/onboarding",
        json=onboarding_payload(
            inference_credentials=[
                {"provider": "groq", "model": "llama-3.3-70b-versatile"}
            ]
        ),
    )

    assert response.status_code == 200, response.text
    providers = (await client.get("/me/providers")).json()
    groq = next(item for item in providers["items"] if item["provider"] == "groq")
    assert groq["model"] == "llama-3.3-70b-versatile"
    assert groq["key_hint"] == hint_antigo


async def test_provedor_sem_token_nao_entra_na_cadeia(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "semtoken@example.com")
    await login(client, "semtoken@example.com")

    response = await client.post(
        "/me/onboarding",
        json=onboarding_payload(
            inference_credentials=[
                {"provider": "groq", "api_key": "gsk_token_groq_123456"},
                {"provider": "openrouter", "model": "deepseek/deepseek-chat"},
            ]
        ),
    )

    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    assert data["inference_provider"] == "groq"
    assert data["inference_fallbacks"] == []

    providers = (await client.get("/me/providers")).json()
    assert [item["provider"] for item in providers["items"]] == ["groq"]


async def test_par_igual_gera_deck_monolingual(client: AsyncClient, session: AsyncSession) -> None:
    await make_user(session, "mono@example.com")
    await login(client, "mono@example.com")

    response = await client.post(
        "/me/onboarding",
        json=onboarding_payload(
            ui_language="en-US",
            study_languages=["en-GB"],
            level_band="B1_B2",
        ),
    )

    assert response.status_code == 200, response.text
    assert response.json()["exercise_mode"] == "monolingual"
    assert response.json()["settings"]["daily_goal_minutes"] == 15


async def test_patch_me_troca_apenas_a_interface(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "troca@example.com")
    await login(client, "troca@example.com")
    await client.post(
        "/me/onboarding",
        json=onboarding_payload(level_band="NONE"),
    )

    response = await client.patch("/me", json={"ui_language": "en-us"})

    assert response.status_code == 200, response.text
    data: dict[str, Any] = response.json()
    assert data["ui_language"] == "en-US"
    assert data["target_language"] == "ja-JP"
    assert data["onboarding_completed"] is True


async def test_locale_invalido_e_rejeitado(client: AsyncClient, session: AsyncSession) -> None:
    await make_user(session, "invalido@example.com")
    await login(client, "invalido@example.com")

    assert (await client.patch("/me", json={"ui_language": "pt_br"})).status_code == 422
    assert (
        await client.post(
            "/me/onboarding",
            json=onboarding_payload(study_languages=["qualquer-coisa"]),
        )
    ).status_code == 422


async def test_idiomas_fora_da_cobertura_sao_rejeitados(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "fora@example.com")
    await login(client, "fora@example.com")

    for code in ("de-DE", "ko-KR"):
        response = await client.post(
            "/me/onboarding",
            json=onboarding_payload(study_languages=[code]),
        )
        assert response.status_code == 422, response.text


async def test_export_inclui_os_novos_campos(client: AsyncClient, session: AsyncSession) -> None:
    await make_user(session, "export@example.com")
    await login(client, "export@example.com")
    await client.post(
        "/me/onboarding",
        json=onboarding_payload(study_languages=["es-ES"], level_band="NONE"),
    )

    response = await client.get("/me/export")

    assert response.status_code == 200, response.text
    profile = response.json()["profile"]
    assert profile["ui_language"] == "pt-BR"
    assert profile["target_language"] == "es-ES"
    assert profile["onboarding_completed"] is True
    assert profile["inference_provider"] == "groq"


async def test_onboarding_de_um_usuario_nao_altera_o_outro(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "um@example.com")
    await make_user(session, "dois@example.com")
    await login(client, "um@example.com")
    await client.post(
        "/me/onboarding",
        json=onboarding_payload(study_languages=["fr-FR"], level_band="NONE"),
    )
    client.cookies.clear()
    await login(client, "dois@example.com")

    me = await client.get("/me")

    assert me.status_code == 200, me.text
    assert me.json()["target_language"] is None
    assert me.json()["onboarding_completed"] is False
    assert me.json()["inference_provider"] is None


async def _programs(session: AsyncSession) -> list[LearningProgram]:
    return list(
        await session.scalars(
            select(LearningProgram).order_by(LearningProgram.created_at)
        )
    )


async def test_onboarding_reutiliza_o_programa_ao_salvar_de_novo(
    client: AsyncClient, session: AsyncSession
) -> None:
    """Salvar a mesma configuração não recria nem descarta o que já foi gerado."""
    await make_user(session, "reuso@example.com")
    await login(client, "reuso@example.com")
    payload = onboarding_payload(
        study_languages=["ja-JP", "en-US"],
        level="A1",
        program_mode="standard",
    )

    first = (await client.post("/me/onboarding", json=payload)).json()
    program_id = uuid.UUID(first["program_ids"][0])
    program = await session.scalar(
        select(LearningProgram).where(LearningProgram.id == program_id)
    )
    assert program is not None
    job = await session.scalar(
        select(GenerationJob).where(GenerationJob.program_id == program.id)
    )
    assert job is not None
    # Simula uma falha de cota: o programa fica retomável.
    program.status = "failed"
    program.error = "cota esgotada"
    job.status = "failed"
    job.error = "cota esgotada"
    job.attempts = 1
    await session.commit()

    second = (await client.post("/me/onboarding", json=payload)).json()

    assert second["program_ids"] == first["program_ids"]
    programs = await _programs(session)
    assert len(programs) == 2

    await session.refresh(program)
    assert program.is_active is True
    assert program.status == "queued"
    assert program.error is None
    await session.refresh(job)
    assert job.status == "queued"
    assert job.error is None
    assert job.attempts == 2


async def test_onboarding_recria_o_programa_quando_o_nivel_muda(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "nivel@example.com")
    await login(client, "nivel@example.com")

    first = (
        await client.post(
            "/me/onboarding",
            json=onboarding_payload(study_languages=["ja-JP"], level="A1"),
        )
    ).json()
    second = (
        await client.post(
            "/me/onboarding",
            json=onboarding_payload(study_languages=["ja-JP"], level="B1"),
        )
    ).json()

    assert second["program_ids"] != first["program_ids"]
    old_id = uuid.UUID(first["program_ids"][0])
    old = await session.scalar(
        select(LearningProgram).where(LearningProgram.id == old_id)
    )
    assert old is not None
    assert old.is_active is False
    assert old.status == "cancelled"

    active = [
        program
        for program in await _programs(session)
        if program.target_language == "ja-JP" and program.is_active
    ]
    assert len(active) == 1
    assert active[0].level == "B1"


async def test_onboarding_desativa_o_programa_do_idioma_removido(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "remove@example.com")
    await login(client, "remove@example.com")

    await client.post(
        "/me/onboarding",
        json=onboarding_payload(
            study_languages=["ja-JP", "en-US"], level="A1", program_mode="standard"
        ),
    )
    response = await client.post(
        "/me/onboarding",
        json=onboarding_payload(
            study_languages=["ja-JP"], level="A1", program_mode="standard"
        ),
    )
    assert response.status_code == 200, response.text

    english = [
        program
        for program in await _programs(session)
        if program.target_language == "en-US"
    ]
    assert english
    assert all(program.is_active is False for program in english)
    assert all(program.status == "cancelled" for program in english)


async def test_programas_expoem_a_cadeia_de_provedores(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "cadeia@example.com")
    await login(client, "cadeia@example.com")
    await client.post(
        "/me/onboarding",
        json=onboarding_payload(
            study_languages=["ja-JP"],
            provider_keys=[
                {"provider": "groq", "api_key": "gsk-teste"},
                {"provider": "openrouter", "api_key": "sk-or-teste"},
            ],
            model_routes={
                "routes": {
                    "text": [
                        {"provider": "groq", "model": "llama-3.3-70b-versatile"},
                        {"provider": "openrouter", "model": "meta-llama/llama-3.1-70b"},
                    ]
                }
            },
        ),
    )

    response = await client.get("/me/programs")

    assert response.status_code == 200, response.text
    program = response.json()[0]
    assert program["provider_chain"] == [
        {"provider": "groq", "model": "llama-3.3-70b-versatile"},
        {"provider": "openrouter", "model": "meta-llama/llama-3.1-70b"},
    ]
    assert program["job"]["last_provider"] is None
    assert program["job"]["last_model"] is None
