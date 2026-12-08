"""caderno de erros do aluno

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-08

Cada exercício errado vira uma linha (uma por usuário e exercício) com a
contagem de erros e a última resposta. Acertar de novo preenche
`resolved_at`; a linha fica para o histórico.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

_TABLE_OPTIONS = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_as_cs"}


def uuid_type() -> sa.types.TypeEngine[object]:
    return sa.LargeBinary(16).with_variant(mysql.BINARY(16), "mysql")


def timestamp_type() -> sa.types.TypeEngine[object]:
    return sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


def upgrade() -> None:
    op.create_table(
        "user_error_notes",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("user_id", uuid_type(), nullable=False),
        sa.Column("exercise_id", uuid_type(), nullable=False),
        sa.Column("lesson_id", uuid_type(), nullable=False),
        sa.Column("skill", sa.String(length=16), nullable=True),
        sa.Column("wrong_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_answer", sa.Text(), nullable=True),
        sa.Column("resolved_at", timestamp_type(), nullable=True),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.Column("updated_at", timestamp_type(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exercise_id"], ["exercises.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["lesson_id"], ["lessons.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "exercise_id", name="uq_error_note_user_exercise"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_user_error_notes_user_id", "user_error_notes", ["user_id"])
    op.create_index("ix_user_error_notes_exercise_id", "user_error_notes", ["exercise_id"])
    op.create_index("ix_user_error_notes_lesson_id", "user_error_notes", ["lesson_id"])
    op.create_index(
        "ix_error_note_user_open", "user_error_notes", ["user_id", "resolved_at"]
    )


def downgrade() -> None:
    op.drop_table("user_error_notes")
