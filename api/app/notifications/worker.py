"""Worker do lembrete diário por Web Push (Fase 14).

Roda dentro da API, como o worker de geração. A cada minuto verifica as
inscrições com lembrete ligado e envia a mensagem quando o **horário local**
do aparelho passa do horário configurado (`PUSH_REMINDER_HOUR`, padrão 19h).

Cada inscrição guarda o último dia em que recebeu o lembrete: mesmo com o
worker rodando de minuto em minuto, o usuário recebe no máximo uma mensagem
por dia. Quem já bateu a meta de XP do dia não é incomodado.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..db import get_session_factory
from ..models import (
    PushSubscription,
    User,
    UserDailyStat,
    UserGamification,
    UserNotification,
)
from . import push

logger = logging.getLogger(__name__)


def _notification_payload(
    locale: str, kind: str, data: dict[str, Any]
) -> dict[str, Any]:
    if kind == "league_week":
        try:
            rank = int(data.get("rank", 0))
            reward = int(data.get("reward", 0))
        except (TypeError, ValueError):
            return push.generic_payload(locale)
        return push.league_payload(locale, rank=rank, reward=reward)
    return push.generic_payload(locale)


async def _dispatch_pending(session: AsyncSession, now: datetime) -> int:
    """Envia o push das notificações do inbox que ainda não saíram."""
    rows = list(
        await session.scalars(
            select(UserNotification)
            .where(UserNotification.pushed_at.is_(None))
            .order_by(UserNotification.created_at.asc())
            .limit(100)
        )
    )
    sent = 0
    for row in rows:
        user = await session.get(User, row.user_id)
        if user is None:
            await session.delete(row)
            continue
        payload = _notification_payload(user.ui_language, row.kind, dict(row.data or {}))
        sent += await push.send_to_user(session, row.user_id, payload)
        row.pushed_at = now
    return sent


async def run_once() -> int:
    """Envia notificações pendentes e os lembretes devidos."""
    now = datetime.now(UTC)
    factory = get_session_factory()
    async with factory() as session:
        sent = await _dispatch_pending(session, now)
        rows = list(
            await session.scalars(
                select(PushSubscription).where(PushSubscription.reminder_enabled.is_(True))
            )
        )
        for row in rows:
            if await _handle(session, row, now):
                sent += 1
        await session.commit()
        return sent


async def _handle(
    session: AsyncSession, row: PushSubscription, now: datetime
) -> bool:
    try:
        tz = ZoneInfo(row.timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo("UTC")

    local = now.astimezone(tz)
    if local.hour < settings.push_reminder_hour:
        return False
    if row.last_reminder_date == local.date():
        return False

    goal = await session.scalar(
        select(UserGamification.daily_goal_xp).where(
            UserGamification.user_id == row.user_id
        )
    )
    xp = await session.scalar(
        select(UserDailyStat.xp).where(
            UserDailyStat.user_id == row.user_id,
            UserDailyStat.day == now.date(),
        )
    )
    if goal and (xp or 0) >= goal:
        # Meta batida: não manda nada hoje e não tenta de novo.
        row.last_reminder_date = local.date()
        return False

    user = await session.get(User, row.user_id)
    if user is None:
        await session.delete(row)
        return False

    result = await push.send_one(row, push.reminder_payload(user.ui_language))
    if result == "stale":
        await session.delete(row)
        return False
    row.last_reminder_date = local.date()
    return result == "ok"


async def worker_loop(stop: asyncio.Event) -> None:
    poll = max(15.0, settings.push_reminder_poll_seconds)
    logger.info("Worker de lembrete (push) iniciado (poll %.0fs).", poll)
    while not stop.is_set():
        try:
            await run_once()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - o laço não pode morrer
            logger.exception("Erro no worker de lembrete")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=poll)
    logger.info("Worker de lembrete (push) encerrado.")


def start_worker() -> tuple[asyncio.Task[None], asyncio.Event] | None:
    if (
        not settings.push_enabled
        or not settings.push_reminder_enabled
        or settings.app_env == "test"
    ):
        return None
    stop = asyncio.Event()
    task = asyncio.create_task(worker_loop(stop), name="push-reminder-worker")
    return task, stop


async def stop_worker(handle: tuple[asyncio.Task[None], asyncio.Event] | None) -> None:
    if handle is None:
        return
    task, stop = handle
    stop.set()
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await task
