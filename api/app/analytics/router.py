"""Analytics de performance com opt-in.

O navegador só envia depois que a pessoa aceita no banner de consentimento.
O que chega aqui é anônimo: nenhuma linha liga a métrica a uma conta, IP ou
sessão. O `owner` pode ler o resumo agregado dos últimos dias.
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from datetime import timedelta
from time import monotonic

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from sqlalchemy import select

from ..auth.deps import CurrentUser, SessionDep
from ..models import WebVital
from ..models.base import utcnow
from .schemas import METRICS, MetricSummaryOut, VitalIn, VitalsSummaryOut

router = APIRouter(prefix="/analytics", tags=["analytics"])


class EventLimiter:
    """Limite em memória por cliente; melhor-esforço contra spam do endpoint."""

    def __init__(self, max_events: int = 120, window_seconds: float = 60.0) -> None:
        self._max_events = max_events
        self._window = window_seconds
        self._events: dict[str, deque[float]] = {}

    def allow(self, key: str) -> bool:
        now = monotonic()
        bucket = self._events.setdefault(key, deque())
        while bucket and now - bucket[0] > self._window:
            bucket.popleft()
        if len(bucket) >= self._max_events:
            return False
        bucket.append(now)
        return True


vitals_limiter = EventLimiter()


@router.post("/vitals", status_code=status.HTTP_204_NO_CONTENT)
async def ingest_vital(
    payload: VitalIn,
    request: Request,
    session: SessionDep,
) -> Response:
    """Recebe uma métrica de Web Vitals; chamado só com consentimento."""
    key = request.client.host if request.client else "unknown"
    if not vitals_limiter.allow(key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Muitas métricas em pouco tempo.",
        )
    session.add(
        WebVital(
            metric=payload.metric,
            value=round(payload.value, 4),
            rating=payload.rating,
            path=payload.path,
        )
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[index]


@router.get("/vitals/summary", response_model=VitalsSummaryOut)
async def vitals_summary(
    user: CurrentUser,
    session: SessionDep,
    days: int = Query(default=28, ge=1, le=90),
) -> VitalsSummaryOut:
    """Resumo por métrica (p75 e média) para o `owner` acompanhar o INP real."""
    if user.role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Apenas o owner pode ver o resumo de performance.",
        )

    cutoff = utcnow() - timedelta(days=days)
    rows = await session.execute(
        select(WebVital.metric, WebVital.value).where(WebVital.created_at >= cutoff)
    )
    grouped: dict[str, list[float]] = defaultdict(list)
    for metric, value in rows:
        if metric in METRICS:
            grouped[metric].append(float(value))

    metrics = [
        MetricSummaryOut(
            metric=metric,
            count=len(values),
            p75=round(_percentile(values, 0.75), 2),
            average=round(sum(values) / len(values), 2),
        )
        for metric, values in sorted(grouped.items())
    ]
    return VitalsSummaryOut(
        days=days,
        total=sum(item.count for item in metrics),
        metrics=metrics,
    )
