"""Worker de limpeza das gravações de entrevista.

Roda dentro da API (como os workers de geração e de push). A cada intervalo
marca envios parados como `failed`, zera registros cujo arquivo sumiu e apaga
arquivos órfãos antigos — mantendo as cotas (1 GB/usuário, 10 GB/servidor)
livres de lixo de uploads interrompidos.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

from ..config import settings
from ..db import get_session_factory
from . import recordings

logger = logging.getLogger(__name__)


async def run_once() -> dict[str, int]:
    factory = get_session_factory()
    async with factory() as session:
        result = await recordings.cleanup(session)
    if result["stale_uploads"] or result["orphan_files"] or result["broken_recordings"]:
        logger.info(
            "Limpeza de gravações: %s envios parados, %s órfãos, %s quebrados, %s bytes liberados.",
            result["stale_uploads"],
            result["orphan_files"],
            result["broken_recordings"],
            result["freed_bytes"],
        )
    return result


async def worker_loop(stop: asyncio.Event) -> None:
    interval = max(60.0, settings.interview_cleanup_interval_seconds)
    logger.info("Worker de limpeza de gravações iniciado (intervalo %.0fs).", interval)
    while not stop.is_set():
        try:
            await run_once()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - o laço não pode morrer
            logger.exception("Erro na limpeza de gravações")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=interval)
    logger.info("Worker de limpeza de gravações encerrado.")


def start_worker() -> tuple[asyncio.Task[None], asyncio.Event] | None:
    if not settings.interview_cleanup_worker_enabled or settings.app_env == "test":
        return None
    stop = asyncio.Event()
    task = asyncio.create_task(worker_loop(stop), name="interview-cleanup-worker")
    return task, stop


async def stop_worker(handle: tuple[asyncio.Task[None], asyncio.Event] | None) -> None:
    if handle is None:
        return
    task, stop = handle
    stop.set()
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await task
