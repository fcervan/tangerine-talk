"""rotas por papel (texto, stt, tts, imagem) e provedores novos

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-28
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

OLD_PROVIDERS = "('groq','ollama_cloud','openrouter','ollama')"
NEW_PROVIDERS = (
    "('anthropic','groq','nvidia','ollama_cloud','ollama','openai',"
    "'openrouter','kokoro')"
)


def uuid_type() -> sa.types.TypeEngine[object]:
    return sa.LargeBinary(16).with_variant(mysql.BINARY(16), "mysql")


def timestamp_type() -> sa.types.TypeEngine[object]:
    return sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


def _as_json(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def upgrade() -> None:
    op.drop_constraint(
        "ck_provider_credentials_provider", "provider_credentials", type_="check"
    )
    op.create_check_constraint(
        "ck_provider_credentials_provider",
        "provider_credentials",
        f"provider IN {NEW_PROVIDERS}",
    )
    # Engines locais (Kokoro) não têm URL.
    op.alter_column(
        "provider_credentials",
        "base_url",
        existing_type=sa.String(255),
        nullable=True,
    )

    op.create_table(
        "provider_routes",
        sa.Column("id", uuid_type(), primary_key=True),
        sa.Column(
            "user_id",
            uuid_type(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("voice", sa.String(64), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.Column("updated_at", timestamp_type(), nullable=False),
        sa.CheckConstraint(
            "role IN ('text','stt','tts','image')",
            name="ck_provider_routes_role",
        ),
        sa.UniqueConstraint(
            "user_id",
            "role",
            "provider",
            name="uq_provider_routes_user_role_provider",
        ),
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_as_cs",
    )
    op.create_index(
        "ix_provider_routes_user_id", "provider_routes", ["user_id"]
    )
    op.create_index(
        "ix_provider_routes_user_role_order",
        "provider_routes",
        ["user_id", "role", "sort_order"],
    )

    _backfill_text_routes()


def _backfill_text_routes() -> None:
    """Converte a escolha antiga (principal + fallbacks) em rotas `text`.

    Não cria rotas de áudio: as capacidades antigas do catálogo estavam
    incorretas e dariam falsa sensação de suporte.
    """
    bind = op.get_bind()
    users = sa.table(
        "users",
        sa.column("id", uuid_type()),
        sa.column("inference_provider", sa.String(32)),
        sa.column("inference_fallbacks", sa.JSON()),
        sa.column("settings", sa.JSON()),
    )
    credentials = sa.table(
        "provider_credentials",
        sa.column("user_id", uuid_type()),
        sa.column("provider", sa.String(32)),
        sa.column("model", sa.String(120)),
    )
    routes = sa.table(
        "provider_routes",
        sa.column("id", uuid_type()),
        sa.column("user_id", uuid_type()),
        sa.column("role", sa.String(16)),
        sa.column("sort_order", sa.Integer()),
        sa.column("provider", sa.String(32)),
        sa.column("model", sa.String(120)),
        sa.column("voice", sa.String(64)),
        sa.column("is_active", sa.Boolean()),
        sa.column("created_at", timestamp_type()),
        sa.column("updated_at", timestamp_type()),
    )

    models_by_user: dict[Any, dict[str, str]] = {}
    for row in bind.execute(
        sa.select(credentials.c.user_id, credentials.c.provider, credentials.c.model)
    ):
        models_by_user.setdefault(row.user_id, {})[row.provider] = row.model

    now = datetime.now(timezone.utc)
    for user in bind.execute(sa.select(users)):
        primary = user.inference_provider
        if not primary:
            continue
        fallbacks = _as_json(user.inference_fallbacks) or []
        if not isinstance(fallbacks, list):
            fallbacks = []
        settings = _as_json(user.settings) or {}
        models = settings.get("inference_models", {}) if isinstance(settings, dict) else {}
        if not isinstance(models, dict):
            models = {}

        available = models_by_user.get(user.id, {})
        chosen: list[str] = []
        for provider in [primary, *fallbacks]:
            if isinstance(provider, str) and provider not in chosen:
                chosen.append(provider)

        for order, provider in enumerate(chosen):
            model = models.get(provider) or available.get(provider)
            if not model:
                continue
            bind.execute(
                routes.insert().values(
                    id=uuid.uuid4().bytes,
                    user_id=user.id,
                    role="text",
                    sort_order=order,
                    provider=provider,
                    model=model,
                    voice=None,
                    is_active=True,
                    created_at=now,
                    updated_at=now,
                )
            )


def downgrade() -> None:
    op.drop_index(
        "ix_provider_routes_user_role_order", table_name="provider_routes"
    )
    op.drop_index("ix_provider_routes_user_id", table_name="provider_routes")
    op.drop_table("provider_routes")

    op.execute(
        "UPDATE provider_credentials SET base_url = '' WHERE base_url IS NULL"
    )
    op.alter_column(
        "provider_credentials",
        "base_url",
        existing_type=sa.String(255),
        nullable=False,
    )
    op.drop_constraint(
        "ck_provider_credentials_provider", "provider_credentials", type_="check"
    )
    op.create_check_constraint(
        "ck_provider_credentials_provider",
        "provider_credentials",
        f"provider IN {OLD_PROVIDERS}",
    )
