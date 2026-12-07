"""contadores diários (XP, cartas, fala, escrita) e meta em XP

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-07

A home nova mostra "XP de hoje", barras da semana e o progresso das missões
diárias. Até aqui só existiam minutos e lições por dia, então o XP do dia
não podia ser calculado. Esta migração cria `user_daily_stats` (fonte desses
números) e `user_gamification.daily_goal_xp` (meta exibida como 30/50).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

_TABLE_OPTIONS = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_as_cs"}


def uuid_type() -> sa.types.TypeEngine[object]:
    return sa.LargeBinary(16).with_variant(mysql.BINARY(16), "mysql")


def timestamp_type() -> sa.types.TypeEngine[object]:
    return sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


def upgrade() -> None:
    op.add_column(
        "user_gamification",
        sa.Column("daily_goal_xp", sa.Integer(), nullable=False, server_default="50"),
    )
    op.create_table(
        "user_daily_stats",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("user_id", uuid_type(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("xp", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lessons_completed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cards_reviewed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cards_streak_max", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("speaking_ok", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("words_written", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.Column("updated_at", timestamp_type(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "day", name="uq_daily_stat_user_day"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_daily_stat_user_day", "user_daily_stats", ["user_id", "day"])


def downgrade() -> None:
    op.drop_index("ix_daily_stat_user_day", table_name="user_daily_stats")
    op.drop_table("user_daily_stats")
    op.drop_column("user_gamification", "daily_goal_xp")
