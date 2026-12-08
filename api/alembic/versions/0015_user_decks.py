"""cartas de baralhos próprios e o SRS delas

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-08

`decks` já previa baralhos do usuário (`is_official=False`, `user_id`), mas as
cartas só existiam como `deck_items` apontando para `items` do currículo. Esta
migração cria `user_deck_cards` (frente/verso/exemplo do usuário) e
`user_card_srs` (SM-2 por carta e usuário), para os decks próprios não
dependerem da estrutura da trilha.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

_TABLE_OPTIONS = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_as_cs"}


def uuid_type() -> sa.types.TypeEngine[object]:
    return sa.LargeBinary(16).with_variant(mysql.BINARY(16), "mysql")


def timestamp_type() -> sa.types.TypeEngine[object]:
    return sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


def upgrade() -> None:
    op.create_table(
        "user_deck_cards",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("deck_id", uuid_type(), nullable=False),
        sa.Column("front_text", sa.String(length=200), nullable=False),
        sa.Column("back_text", sa.String(length=300), nullable=False),
        sa.Column("example", sa.String(length=300), nullable=True),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.Column("updated_at", timestamp_type(), nullable=False),
        sa.ForeignKeyConstraint(["deck_id"], ["decks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("deck_id", "front_text", name="uq_user_card_front"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_user_deck_cards_deck_id", "user_deck_cards", ["deck_id"])

    op.create_table(
        "user_card_srs",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("user_id", uuid_type(), nullable=False),
        sa.Column("card_id", uuid_type(), nullable=False),
        sa.Column("interval_days", sa.Integer(), nullable=False),
        sa.Column("ease_factor", sa.Float(), nullable=False),
        sa.Column("repetitions", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("last_quality", sa.Integer(), nullable=True),
        sa.Column("last_reviewed_at", timestamp_type(), nullable=True),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.Column("updated_at", timestamp_type(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["card_id"], ["user_deck_cards.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "card_id", name="uq_card_srs_user_card"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_user_card_srs_user_id", "user_card_srs", ["user_id"])
    op.create_index("ix_user_card_srs_card_id", "user_card_srs", ["card_id"])
    op.create_index("ix_user_card_srs_due_date", "user_card_srs", ["due_date"])
    op.create_index("ix_card_srs_user_due", "user_card_srs", ["user_id", "due_date"])


def downgrade() -> None:
    op.drop_table("user_card_srs")
    op.drop_table("user_deck_cards")
