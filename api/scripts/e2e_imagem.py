"""E2E local da Fase C (papel `image`) contra a API em execução.

Roda o fluxo completo pela HTTP: cadastro, credencial, rota de imagem,
exercício de imagem na lição, geração (com chave falsa o provedor recusa) e
pacote estático de reserva quando o papel `image` está desligado.

```bash
cd api
PYTHONPATH=. DATABASE_URL="mysql+asyncmy://tangerine:troque-me@127.0.0.1:3310/tangerine" \
  uv run python scripts/e2e_imagem.py
```

A conta de teste criada (`e2e-imagem@example.com`) deve ser removida depois.
"""

from __future__ import annotations

import asyncio
import os
import uuid

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import User, UserLessonProgress
from app.models.base import utcnow

API = os.getenv("E2E_API_URL", "http://localhost:8010")
DATABASE_URL = os.getenv(
    "DATABASE_URL", "mysql+asyncmy://tangerine:troque-me@127.0.0.1:3310/tangerine"
)
EMAIL = "e2e-imagem@example.com"
PASSWORD = "senha-forte-de-teste"


async def unlock_all(
    session: object, user_id: uuid.UUID, curriculum: dict[str, object]
) -> None:
    """Abre todas as unidades para o usuário (a trilha é sequencial)."""
    for unit in curriculum["units"]:  # type: ignore[index]
        for lesson in unit["lessons"]:  # type: ignore[index]
            session.add(
                UserLessonProgress(
                    user_id=user_id,
                    lesson_id=uuid.UUID(lesson["id"]),  # type: ignore[index]
                    completed_at=utcnow(),
                )
            )
    await session.commit()  # type: ignore[attr-defined]


async def main() -> int:
    async with httpx.AsyncClient(base_url=API, timeout=30.0) as client:
        # 1. Cadastro público
        response = await client.post(
            "/auth/register-public",
            json={"email": EMAIL, "name": "E2E Imagem", "password": PASSWORD},
        )
        assert response.status_code in (200, 201), response.text
        print("cadastro:", response.status_code)

        # 2. Catálogo: o papel image só aparece no OpenAI
        catalog = (await client.get("/me/providers")).json()
        by_slug = {item["slug"]: item for item in catalog["catalog"]}
        assert "image" in by_slug["openai"]["capabilities"], by_slug["openai"]
        assert by_slug["openai"]["role_models"]["image"] == "gpt-image-1"
        print("catálogo: openai com imagem ->", by_slug["openai"]["role_models"]["image"])

        # 3. Credencial + rota de imagem
        response = await client.post(
            "/me/providers",
            json={"provider": "openai", "api_key": "sk-chave-falsa-e2e-1234567890"},
        )
        assert response.status_code in (200, 201), response.text
        response = await client.put(
            "/me/providers/routes",
            json={
                "routes": {
                    "text": [{"provider": "openai", "model": "gpt-4.1-mini"}],
                    "image": [{"provider": "openai", "model": "gpt-image-1"}],
                }
            },
        )
        assert response.status_code == 200, response.text
        chain = (await client.get("/me/providers/route?task=image")).json()["chain"]
        print("rota de imagem:", [(item["provider"], item["model"]) for item in chain])

        # 4. Provedor sem a capacidade é recusado
        response = await client.put(
            "/me/providers/routes",
            json={"routes": {"image": [{"provider": "groq", "model": "x"}]}},
        )
        assert response.status_code == 422, response.text
        print("rota inválida recusada:", response.json()["detail"])

        # 5. Teste do papel image (a chave falsa faz o provedor recusar)
        response = await client.post("/me/providers/openai/test?task=image")
        body = response.json()
        print("teste de imagem:", body["status"], "-", body["message"][:90])
        assert body["ok"] is False

        # 6. Libera a trilha e procura o exercício de imagem
        engine = create_async_engine(DATABASE_URL)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            user = await session.scalar(select(User).where(User.email == EMAIL))
            assert user is not None
            curriculum = (await client.get("/curriculum?target_language=es")).json()
            await unlock_all(session, user.id, curriculum)

        found = None
        for unit in curriculum["units"]:
            for lesson in unit["lessons"]:
                detail = (await client.get(f"/curriculum/lessons/{lesson['id']}")).json()
                for exercise in detail["exercises"]:
                    if exercise["type"] == "image_naming":
                        found = (lesson["title"], exercise)
                        break
                if found:
                    break
            if found:
                break
        assert found is not None, "nenhum exercício de imagem encontrado"
        lesson_title, exercise = found
        print(f"exercício de imagem em '{lesson_title}':", exercise["image_url"])
        assert exercise["image_url"].startswith("/api/exercises/"), exercise

        # 7. Geração real: com a chave falsa o provedor recusa (502 claro)
        response = await client.get(f"/exercises/{exercise['id']}/image")
        print("geração com chave falsa:", response.status_code, response.json())
        assert response.status_code == 502

        # 8. Sem rota de imagem, entra o pacote estático de reserva
        await client.put(
            "/me/providers/routes",
            json={"routes": {"text": [{"provider": "openai", "model": "gpt-4.1-mini"}]}},
        )
        curriculum = (await client.get("/curriculum?target_language=es")).json()
        for unit in curriculum["units"]:
            for lesson in unit["lessons"]:
                detail = (await client.get(f"/curriculum/lessons/{lesson['id']}")).json()
                for item in detail["exercises"]:
                    if item["type"] == "image_naming":
                        print("sem rota ->", item["image_url"])
                        assert item["image_url"].startswith("/images/exercises/"), item
                        assert item["image_available"] is True

        # 9. Mídia pública por hash
        response = await client.get("/media/images/" + "0" * 40)
        assert response.status_code == 404, response.text
        print("mídia inexistente: 404 ok")

        await engine.dispose()

    print("E2E da Fase C: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
