"""Papel `image`: geração de imagem, cache em disco e exercício de imagem.

Cobre o adapter OpenAI-compatible (`/images/generations`), o cache por hash,
o pacote estático de reserva e a regra de omitir o exercício quando não há
imagem possível.
"""

from __future__ import annotations

import base64
import uuid
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.media import cache as media_cache
from app.models import UserLessonProgress
from app.models.base import utcnow
from app.providers import client as provider_client
from app.providers.catalog import public_catalog

from .helpers import login, make_user

OPENAI_KEY = "sk-chave-de-teste-1234567890"
PNG_1PX = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


@pytest.fixture(autouse=True)
def media_tmp(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    """Cache de mídia num diretório temporário."""
    monkeypatch.setattr(settings, "media_dir", str(tmp_path / "media"))
    yield tmp_path


async def unlock_all(
    session: AsyncSession, user_id: Any, curriculum: dict[str, Any]
) -> None:
    """Abre todas as unidades para o usuário (a trilha é sequencial)."""
    for unit in curriculum["units"]:
        for lesson in unit["lessons"]:
            session.add(
                UserLessonProgress(
                    user_id=user_id,
                    lesson_id=uuid.UUID(lesson["id"]),
                    completed_at=utcnow(),
                )
            )
    await session.commit()


async def test_catalogo_anuncia_a_capacidade_de_imagem() -> None:
    catalog = {item["slug"]: item for item in public_catalog()}
    openai = catalog["openai"]
    assert "image" in openai["capabilities"]
    assert openai["role_models"]["image"] == "gpt-image-1"
    # Só quem sabe gerar imagens entra no papel.
    assert "image" not in catalog["groq"]["capabilities"]
    assert "image" not in catalog["anthropic"]["capabilities"]


def test_hash_da_imagem_e_deterministico() -> None:
    first = media_cache.image_hash("a loaf of bread", "1024x1024", "gpt-image-1")
    second = media_cache.image_hash("a loaf of bread", "1024x1024", "gpt-image-1")
    other = media_cache.image_hash("a loaf of bread", "1024x1536", "gpt-image-1")
    assert first == second
    assert first != other
    assert len(first) == 40


def test_cache_grava_lê_e_limpa() -> None:
    image_hash = media_cache.image_hash("a red apple", "1024x1024", "gpt-image-1")
    assert media_cache.read(image_hash) is None
    media_cache.write(image_hash, PNG_1PX)
    cached = media_cache.read(image_hash)
    assert cached is not None
    assert cached.path.read_bytes() == PNG_1PX
    assert cached.content_type == "image/png"
    assert media_cache.usage_bytes() == len(PNG_1PX)
    media_cache.clear()
    assert media_cache.read(image_hash) is None


def test_cache_guarda_jpeg_com_o_tem_certo() -> None:
    image_hash = media_cache.image_hash("um gato", "1024x1024", "gpt-image-1")
    media_cache.write(image_hash, b"\xff\xd8\xff-jpeg", "image/jpeg")
    cached = media_cache.read(image_hash)
    assert cached is not None
    assert cached.content_type == "image/jpeg"
    assert cached.path.suffix == ".jpg"
    assert cached.path.read_bytes() == b"\xff\xd8\xff-jpeg"
    media_cache.clear()


def test_cache_respeita_o_limite_de_tamanho() -> None:
    for index in range(4):
        media_cache.write(media_cache.image_hash(f"objeto {index}", "1024x1024", "g"), b"x" * 512)
    removed = media_cache.prune(max_mb=0)
    assert removed >= 1


async def test_teste_de_imagem_devolve_o_arquivo(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await make_user(session, "imagem@example.com")
    await login(client, "imagem@example.com")
    await client.post("/me/providers", json={"provider": "openai", "api_key": OPENAI_KEY})

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/images/generations"
        assert request.headers["Authorization"] == f"Bearer {OPENAI_KEY}"
        return httpx.Response(
            200, json={"data": [{"b64_json": base64.b64encode(PNG_1PX).decode()}]}
        )

    real_client = httpx.AsyncClient

    def fake_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), timeout=5.0)

    monkeypatch.setattr(provider_client.httpx, "AsyncClient", fake_client)

    response = await client.post("/me/providers/openai/test?task=image")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert base64.b64decode(body["image_base64"]) == PNG_1PX


async def test_rota_de_imagem_exige_provedor_com_capacidade(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "sem-imagem@example.com")
    await login(client, "sem-imagem@example.com")
    await client.post("/me/providers", json={"provider": "groq", "api_key": "gsk-teste-123456"})

    response = await client.put(
        "/me/providers/routes",
        json={"routes": {"image": [{"provider": "groq", "model": "imagem-1"}]}},
    )

    assert response.status_code == 422, response.text
    assert "não atende" in response.json()["detail"]


async def test_rota_de_imagem_e_resolvida_na_cadeia(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "cadeia-imagem@example.com")
    await login(client, "cadeia-imagem@example.com")
    await client.post("/me/providers", json={"provider": "openai", "api_key": OPENAI_KEY})
    await client.put(
        "/me/providers/routes",
        json={
            "routes": {
                "text": [{"provider": "openai", "model": "gpt-4.1-mini"}],
                "image": [{"provider": "openai", "model": "gpt-image-1"}],
            }
        },
    )

    chain = (await client.get("/me/providers/route?task=image")).json()["chain"]

    assert [item["provider"] for item in chain] == ["openai"]
    assert chain[0]["model"] == "gpt-image-1"


async def test_exercicio_de_imagem_usa_o_pacote_estatico(
    client: AsyncClient, session: AsyncSession
) -> None:
    from app.content.seed import seed_content

    await seed_content(session, target_language="es")
    user = await make_user(session, "estatico@example.com")
    await login(client, "estatico@example.com")

    curriculum = (await client.get("/curriculum?target_language=es")).json()
    await unlock_all(session, user.id, curriculum)
    lesson_id = curriculum["units"][7]["lessons"][0]["id"]
    detail = (await client.get(f"/curriculum/lessons/{lesson_id}")).json()

    image_exercises = [item for item in detail["exercises"] if item["type"] == "image_naming"]
    assert len(image_exercises) == 1
    exercise = image_exercises[0]
    assert exercise["image_available"] is True
    assert exercise["image_url"] == "/images/exercises/bread.svg"
    # A resposta avaliada é a palavra no idioma alvo.
    assert exercise["answer"] == "Pan"
    # A instrução vem da interface: a glossa não aparece (daria a resposta).
    assert exercise["prompt"] == ""


async def test_exercicio_de_imagem_fica_de_fora_sem_imagem(
    client: AsyncClient, session: AsyncSession
) -> None:
    from app.content.seed import seed_content
    from app.models import Exercise
    from app.models.base import uuid7

    await seed_content(session, target_language="es")
    user = await make_user(session, "sem-rota@example.com")
    await login(client, "sem-rota@example.com")

    curriculum = (await client.get("/curriculum?target_language=es")).json()
    await unlock_all(session, user.id, curriculum)
    lesson_id = curriculum["units"][7]["lessons"][0]["id"]
    # Conteúdo sem pacote estático: só existe imagem se houver rota.
    session.add(
        Exercise(
            id=uuid7(),
            lesson_id=uuid.UUID(lesson_id),
            type="image_naming",
            prompt="",
            answer="Carro",
            options=None,
            image_prompt="a blue car",
            image_static=None,
            order_index=9,
        )
    )
    await session.commit()

    detail = (await client.get(f"/curriculum/lessons/{lesson_id}")).json()

    # A lição continua intacta; o exercício sem imagem possível é sinalizado
    # como indisponível (o player o omite).
    assert len(detail["exercises"]) == 10
    sem_imagem = next(item for item in detail["exercises"] if item["answer"] == "Carro")
    assert sem_imagem["image_available"] is False
    assert sem_imagem["image_url"] is None
    # O exercício com pacote estático continua disponível.
    com_estatico = next(item for item in detail["exercises"] if item["answer"] == "Pan")
    assert com_estatico["image_available"] is True


async def test_imagem_do_exercicio_e_gerada_e_guardada_em_cache(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.content.seed import seed_content

    await seed_content(session, target_language="en")
    user = await make_user(session, "gerar@example.com")
    await login(client, "gerar@example.com")
    await client.post("/me/providers", json={"provider": "openai", "api_key": OPENAI_KEY})
    await client.put(
        "/me/providers/routes",
        json={
            "routes": {
                "text": [{"provider": "openai", "model": "gpt-4.1-mini"}],
                "image": [{"provider": "openai", "model": "gpt-image-1"}],
            }
        },
    )

    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(
            200, json={"data": [{"b64_json": base64.b64encode(PNG_1PX).decode()}]}
        )

    real_client = httpx.AsyncClient

    def fake_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=httpx.MockTransport(handler), timeout=5.0)

    monkeypatch.setattr(provider_client.httpx, "AsyncClient", fake_client)

    curriculum = (await client.get("/curriculum?target_language=en")).json()
    await unlock_all(session, user.id, curriculum)
    lesson_id = curriculum["units"][7]["lessons"][0]["id"]
    detail = (await client.get(f"/curriculum/lessons/{lesson_id}")).json()
    exercise = next(item for item in detail["exercises"] if item["type"] == "image_naming")
    assert exercise["image_url"].startswith("/api/exercises/")

    first = await client.get(exercise["image_url"].replace("/api", "", 1))
    assert first.status_code == 200, first.text
    assert first.content == PNG_1PX
    assert calls == ["/v1/images/generations"]

    # Segunda chamada usa o cache: o provedor não é chamado de novo.
    second = await client.get(exercise["image_url"].replace("/api", "", 1))
    assert second.status_code == 200
    assert second.content == PNG_1PX
    assert calls == ["/v1/images/generations"]


async def test_media_por_hash_serve_o_arquivo_do_cache(
    client: AsyncClient, session: AsyncSession
) -> None:
    image_hash = media_cache.image_hash("a red apple", "1024x1024", "gpt-image-1")
    media_cache.write(image_hash, PNG_1PX)

    response = await client.get(f"/media/images/{image_hash}")

    assert response.status_code == 200
    assert response.content == PNG_1PX
    assert "immutable" in response.headers["cache-control"]

    missing = await client.get("/media/images/" + "0" * 40)
    assert missing.status_code == 404
