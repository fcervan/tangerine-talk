"""Inbox de notificações: criado no fim da liga e marcado como lido."""

from __future__ import annotations

from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.gamification.service import _week_start, get_or_create_gamification
from app.models import PushSubscription, User, UserNotification
from app.models.base import utcnow, uuid7
from app.notifications import push as push_module
from app.notifications import worker

from .helpers import login, make_user


def _today():
    return utcnow().date()


async def test_fim_da_liga_cria_notificacao_e_marca_como_lida(
    client: AsyncClient, session: AsyncSession
) -> None:
    user = await make_user(session, "inbox@example.com")
    gam = await get_or_create_gamification(session, user.id)
    gam.league_week_start = _week_start(_today() - timedelta(days=7))
    gam.league_xp_this_week = 70
    gam.league_tier = "bronze"
    await session.commit()

    await login(client, "inbox@example.com")
    # Abrir a liga fecha a semana anterior e gera a notificação.
    assert (await client.get("/gamification/league/current")).status_code == 200

    inbox = (await client.get("/me/notifications")).json()
    assert inbox["unread"] == 1
    [item] = inbox["items"]
    assert item["kind"] == "league_week"
    assert item["data"]["rank"] == 1
    assert item["data"]["reward"] == 100
    assert item["read"] is False

    read = await client.post(f"/me/notifications/{item['id']}/read")
    assert read.status_code == 200
    assert read.json()["read"] is True
    assert (await client.get("/me/notifications")).json()["unread"] == 0


async def test_marcar_todas_como_lidas(
    client: AsyncClient, session: AsyncSession
) -> None:
    user = await make_user(session, "inbox2@example.com")
    for kind in ("league_week", "daily_goal"):
        session.add(UserNotification(id=uuid7(), user_id=user.id, kind=kind, data={}))
    await session.commit()

    await login(client, "inbox2@example.com")
    assert (await client.get("/me/notifications")).json()["unread"] == 2
    result = await client.post("/me/notifications/read-all")
    assert result.json()["updated"] == 2
    assert (await client.get("/me/notifications")).json()["unread"] == 0

    other = await session.get(User, user.id)
    assert other is not None


async def test_inscricao_push_e_status(
    client: AsyncClient, session: AsyncSession
) -> None:
    await make_user(session, "push@example.com")
    await login(client, "push@example.com")

    inbox = (await client.get("/me/notifications")).json()
    assert inbox["push"] == {"subscribed": False, "reminder_enabled": False}

    key = (await client.get("/me/notifications/push/key")).json()
    assert key["enabled"] is True
    assert len(key["key"]) > 40

    subscribed = await client.post(
        "/me/notifications/push/subscribe",
        json={
            "endpoint": "https://push.example/device-1",
            "keys": {"p256dh": "p" * 24, "auth": "a" * 12},
            "timezone": "America/Sao_Paulo",
        },
    )
    assert subscribed.status_code == 200, subscribed.text
    assert subscribed.json()["timezone"] == "America/Sao_Paulo"

    inbox = (await client.get("/me/notifications")).json()
    assert inbox["push"] == {"subscribed": True, "reminder_enabled": True}

    removed = await client.post(
        "/me/notifications/push/unsubscribe",
        json={"endpoint": "https://push.example/device-1"},
    )
    assert removed.json() == {"removed": True}
    inbox = (await client.get("/me/notifications")).json()
    assert inbox["push"]["subscribed"] is False


async def test_worker_envia_push_de_notificacao_pendente(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await make_user(session, "dispatch@example.com")
    session.add(
        PushSubscription(
            id=uuid7(),
            user_id=user.id,
            endpoint="https://push.example/device-2",
            p256dh="p" * 24,
            auth="a" * 12,
            timezone="UTC",
        )
    )
    note = UserNotification(
        id=uuid7(), user_id=user.id, kind="league_week", data={"rank": 1, "reward": 100}
    )
    session.add(note)
    await session.commit()

    sent_payloads: list[dict[str, object]] = []

    async def fake_send(row: PushSubscription, payload: dict[str, object]) -> str:
        sent_payloads.append(payload)
        return "ok"

    monkeypatch.setattr(push_module, "send_one", fake_send)

    sent = await worker._dispatch_pending(session, utcnow())
    assert sent == 1
    assert sent_payloads and sent_payloads[0]["title"]
    await session.commit()
    await session.refresh(note)
    assert note.pushed_at is not None
