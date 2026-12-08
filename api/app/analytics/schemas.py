"""Schemas do analytics anônimo de Web Vitals."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

METRICS = frozenset({"CLS", "FCP", "INP", "LCP", "TTFB"})
RATINGS = frozenset({"good", "needs-improvement", "poor"})

_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_NUMBER_RE = re.compile(r"/\d+(?=/|$)")


def normalize_path(value: str) -> str:
    """Remove query/hash e troca ids por `:id`.

    A rota é o contexto da métrica; ids de lição/usuário não são necessários e
    não devem sair do navegador.
    """
    path = value.split("?", 1)[0].split("#", 1)[0].strip()
    if not path.startswith("/"):
        return "/"
    path = _UUID_RE.sub(":id", path)
    path = _NUMBER_RE.sub("/:id", path)
    return path[:160]


class VitalIn(BaseModel):
    metric: str = Field(min_length=2, max_length=16)
    value: float = Field(ge=0, le=600_000)
    rating: str = Field(default="good", max_length=24)
    path: str = Field(default="/", max_length=300)

    @field_validator("metric")
    @classmethod
    def _known_metric(cls, value: str) -> str:
        if value not in METRICS:
            raise ValueError("métrica desconhecida")
        return value

    @field_validator("rating")
    @classmethod
    def _known_rating(cls, value: str) -> str:
        if value not in RATINGS:
            raise ValueError("classificação desconhecida")
        return value

    @field_validator("path")
    @classmethod
    def _clean_path(cls, value: str) -> str:
        return normalize_path(value)


class MetricSummaryOut(BaseModel):
    metric: str
    count: int
    p75: float
    average: float


class VitalsSummaryOut(BaseModel):
    days: int
    total: int
    metrics: list[MetricSummaryOut]
