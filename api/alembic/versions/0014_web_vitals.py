"""web vitals anônimos para medir INP/LCP/CLS reais

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-08

O Lighthouse cobre o laboratório; INP só existe em campo. A tabela guarda
apenas métrica, valor, classificação e rota normalizada — sem usuário, IP,
cookie ou user-agent. O envio acontece só depois do opt-in no navegador.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

_TABLE_OPTIONS = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_as_cs"}


def uuid_type() -> sa.types.TypeEngine[object]:
    return sa.LargeBinary(16).with_variant(mysql.BINARY(16), "mysql")


def timestamp_type() -> sa.types.TypeEngine[object]:
    return sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


def upgrade() -> None:
    op.create_table(
        "web_vitals",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("metric", sa.String(length=16), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("rating", sa.String(length=24), nullable=False, server_default="good"),
        sa.Column("path", sa.String(length=160), nullable=False, server_default="/"),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        **_TABLE_OPTIONS,
    )
    op.create_index(
        "ix_web_vitals_metric_created",
        "web_vitals",
        ["metric", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_web_vitals_metric_created", table_name="web_vitals")
    op.drop_table("web_vitals")
