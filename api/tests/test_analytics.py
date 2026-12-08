"""Ingestão anônima de Web Vitals e resumo para o owner."""

from __future__ import annotations

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import WebVital

from .helpers import login, make_user


async def test_ingest_guarda_metrica_e_normaliza_ids_da_rota(
    client: AsyncClient, session: AsyncSession
) -> None:
    lesson = "01a23451-d299-7b4e-afe3-7c9fffd40f69"
    response = await client.post(
        "/analytics/vitals",
        json={
            "metric": "LCP",
            "value": 1234.5678,
            "rating": "good",
            "path": f"/lesson/{lesson}?compartilhado=1",
        },
    )
    assert response.status_code == 204

    row = await session.scalar(select(WebVital))
    assert row is not None
    assert row.metric == "LCP"
    assert row.value == 1234.5678
    assert row.path == "/lesson/:id"


async def test_ingest_rejeita_metrica_classificacao_e_valor_invalidos(
    client: AsyncClient,
) -> None:
    invalid = [
        {"metric": "XYZ", "value": 10, "rating": "good", "path": "/"},
        {"metric": "LCP", "value": -1, "rating": "good", "path": "/"},
        {"metric": "LCP", "value": 10, "rating": "excelente", "path": "/"},
    ]
    for payload in invalid:
        response = await client.post("/analytics/vitals", json=payload)
        assert response.status_code == 422, payload


async def test_resumo_agrega_por_metrica_e_e_exclusivo_do_owner(
    client: AsyncClient, session: AsyncSession
) -> None:
    for value in (1000, 2000, 3000, 4000):
        response = await client.post(
            "/analytics/vitals",
            json={"metric": "INP", "value": value, "rating": "good", "path": "/app"},
        )
        assert response.status_code == 204

    await make_user(session, "owner-analytics@example.com", role="owner")
    await login(client, "owner-analytics@example.com")

    response = await client.get("/analytics/vitals/summary")
    assert response.status_code == 200
    body = response.json()
    assert body["days"] == 28
    assert body["total"] == 4
    [metric] = body["metrics"]
    assert metric["metric"] == "INP"
    assert metric["count"] == 4
    assert metric["p75"] == 3000.0
    assert metric["average"] == 2500.0

    await make_user(session, "membro-analytics@example.com")
    await login(client, "membro-analytics@example.com")
    assert (await client.get("/analytics/vitals/summary")).status_code == 403
