"""Web Push (Fase 14): chaves VAPID, inscrições e envio de mensagens.

O navegador assina o `PushManager` com a chave pública VAPID e manda o
`endpoint` + par de chaves para cá. O envio passa pelo serviço de push do
navegador, então funciona com o app fechado — diferente do lembrete local da
fase anterior, que só disparava com a aba aberta.

Nenhum dado pessoal vai na mensagem: o texto é montado no servidor a partir do
`ui_language` do usuário e o clique abre `/app`.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid
from pywebpush import WebPushException, webpush
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..i18n import base_language
from ..models import PushSubscription
from ..models.base import uuid7

logger = logging.getLogger(__name__)

SendResult = Literal["ok", "stale", "error"]
_STALE_STATUS = frozenset({404, 410})

# Texto bilíngue mínimo. O locale da interface é aberto, mas pt-BR é o padrão
# e en-US o secundário; qualquer outro cai no português.
_MESSAGES: dict[str, dict[str, str]] = {
    "pt": {
        "league_title": "Sua liga fechou",
        "league_body": "Você terminou em {rank}º lugar e ganhou {reward} XP.",
        "reminder_title": "Bora praticar?",
        "reminder_body": "Sua meta de XP do dia ainda não foi batida. Alguns minutos resolvem.",
        "test_title": "Push funcionando",
        "test_body": "É assim que o lembrete diário vai chegar.",
        "generic_title": "Novidade no Tangerine Talk",
        "generic_body": "Você tem uma atualização no app.",
    },
    "en": {
        "league_title": "Your league closed",
        "league_body": "You finished in {rank}th place and earned {reward} XP.",
        "reminder_title": "Ready to practice?",
        "reminder_body": "You haven't hit today's XP goal yet. A few minutes will do it.",
        "test_title": "Push is working",
        "test_body": "This is how the daily reminder will arrive.",
        "generic_title": "News in Tangerine Talk",
        "generic_body": "You have an update in the app.",
    },
}


def _messages(locale: str) -> dict[str, str]:
    return _MESSAGES.get(base_language(locale), _MESSAGES["pt"])


def _vapid() -> Vapid:
    """Carrega o par VAPID do volume; gera e persiste na primeira vez."""
    path = Path(settings.vapid_private_key_file)
    if path.is_file():
        return Vapid.from_file(str(path))
    vapid = Vapid()
    vapid.generate_keys()
    path.parent.mkdir(parents=True, exist_ok=True)
    vapid.save_key(str(path))
    path.chmod(0o600)
    logger.info("Par VAPID gerado em %s.", path)
    return vapid


def public_key() -> str:
    """Chave pública no formato `applicationServerKey` (base64url sem padding)."""
    raw = _vapid().public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


async def status(session: AsyncSession, user_id: Any) -> tuple[bool, bool]:
    """Devolve (tem inscrição, algum lembrete ligado)."""
    rows = list(
        await session.scalars(
            select(PushSubscription).where(PushSubscription.user_id == user_id)
        )
    )
    return bool(rows), any(row.reminder_enabled for row in rows)


async def save_subscription(
    session: AsyncSession,
    user_id: Any,
    *,
    endpoint: str,
    p256dh: str,
    auth: str,
    timezone: str,
    reminder_enabled: bool = True,
) -> PushSubscription:
    """Cria ou atualiza a inscrição. O endpoint identifica o navegador.

    Se outra conta tinha o mesmo endpoint (mesmo navegador, outro login), a
    inscrição passa para o usuário atual — é o que o navegador espera.
    """
    row = await session.scalar(
        select(PushSubscription).where(PushSubscription.endpoint == endpoint)
    )
    if row is None:
        row = PushSubscription(
            id=uuid7(),
            user_id=user_id,
            endpoint=endpoint,
            p256dh=p256dh,
            auth=auth,
            timezone=timezone,
            reminder_enabled=reminder_enabled,
        )
        session.add(row)
    else:
        row.user_id = user_id
        row.p256dh = p256dh
        row.auth = auth
        row.timezone = timezone
        row.reminder_enabled = reminder_enabled
    return row


async def delete_subscription(
    session: AsyncSession, user_id: Any, endpoint: str
) -> bool:
    row = await session.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == endpoint,
            PushSubscription.user_id == user_id,
        )
    )
    if row is None:
        return False
    await session.delete(row)
    return True


def _host(endpoint: str) -> str:
    return urlparse(endpoint).hostname or "push"


def _send(row: PushSubscription, payload: dict[str, Any]) -> SendResult:
    try:
        webpush(
            subscription_info={
                "endpoint": row.endpoint,
                "keys": {"p256dh": row.p256dh, "auth": row.auth},
            },
            data=json.dumps(payload, ensure_ascii=False),
            vapid_private_key=settings.vapid_private_key_file,
            vapid_claims={"sub": settings.vapid_subject},
            ttl=settings.push_ttl_seconds,
        )
        return "ok"
    except WebPushException as exc:
        code = getattr(exc.response, "status_code", None)
        if code in _STALE_STATUS:
            return "stale"
        logger.warning("Falha ao enviar push para %s: %s", _host(row.endpoint), exc)
        return "error"
    except Exception:  # noqa: BLE001 - um push ruim não pode derrubar a rotina
        logger.exception("Erro inesperado ao enviar push")
        return "error"


async def send_one(row: PushSubscription, payload: dict[str, Any]) -> SendResult:
    """Envia para uma inscrição. `to_thread`: o pywebpush é síncrono."""
    return await asyncio.to_thread(_send, row, payload)


async def send_to_user(
    session: AsyncSession, user_id: Any, payload: dict[str, Any]
) -> int:
    """Envia para todas as inscrições do usuário; remove as expiradas.

    Não faz commit: quem chama decide quando persistir (o worker ou a rota).
    """
    if not settings.push_enabled:
        return 0
    rows = list(
        await session.scalars(
            select(PushSubscription).where(PushSubscription.user_id == user_id)
        )
    )
    sent = 0
    for row in rows:
        result = await send_one(row, payload)
        if result == "stale":
            await session.delete(row)
        elif result == "ok":
            sent += 1
    return sent


def league_payload(locale: str, *, rank: int, reward: int) -> dict[str, Any]:
    text = _messages(locale)
    return {
        "title": text["league_title"],
        "body": text["league_body"].format(rank=rank, reward=reward),
        "url": "/app",
        "tag": "tt-league",
    }


def reminder_payload(locale: str) -> dict[str, Any]:
    text = _messages(locale)
    return {
        "title": text["reminder_title"],
        "body": text["reminder_body"],
        "url": "/app",
        "tag": "tt-reminder",
    }


def test_payload(locale: str) -> dict[str, Any]:
    text = _messages(locale)
    return {
        "title": text["test_title"],
        "body": text["test_body"],
        "url": "/app",
        "tag": "tt-test",
    }


def generic_payload(locale: str) -> dict[str, Any]:
    text = _messages(locale)
    return {
        "title": text["generic_title"],
        "body": text["generic_body"],
        "url": "/app",
        "tag": "tt-update",
    }
