"""Painel de conteúdo oficial: resumo por idioma e reaplicação do seed."""

from __future__ import annotations

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.content.seed import seed_content

from .helpers import login, make_user


async def test_owner_ve_resumo_e_reaplica_o_seed(
    client: AsyncClient, session: AsyncSession
) -> None:
    await seed_content(session, target_language="es")
    await make_user(session, "owner@example.com", role="owner")
    await login(client, "owner@example.com")

    summary = await client.get("/admin/content/summary")
    assert summary.status_code == 200, summary.text
    [language] = summary.json()["languages"]
    assert language["target_language"] == "es"
    assert language["units"] > 0
    assert language["lessons"] > 0
    assert language["items"] > 0
    assert language["exercises"] > 0

    # Primeira aplicação completa os idiomas que faltavam; a segunda é no-op.
    first = await client.post("/admin/content/seed")
    assert first.status_code == 200, first.text
    seeded = await client.post("/admin/content/seed")
    assert seeded.status_code == 200, seeded.text
    assert sum(seeded.json()["counts"].values()) == 0


async def test_membro_nao_acessa_o_painel_de_conteudo(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "membro@example.com")
    await login(client, "membro@example.com")

    assert (await client.get("/admin/content/summary")).status_code == 403
    assert (await client.post("/admin/content/seed")).status_code == 403
