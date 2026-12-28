"""correção híbrida dos exercícios e cache de vereditos

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-15

A nota deixa de vir pronta do navegador: o backend compara a resposta de forma
determinística e, quando necessário, chama o provedor de correção. O veredito
do LLM fica em cache por usuário + exercício + resposta + versão do prompt.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

_TABLE_OPTIONS = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_as_cs"}


def uuid_type() -> sa.types.TypeEngine[object]:
    return sa.LargeBinary(16).with_variant(mysql.BINARY(16), "mysql")


def timestamp_type() -> sa.types.TypeEngine[object]:
    return sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


def upgrade() -> None:
    for column in (
        sa.Column("graded_by", sa.String(length=24), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("grader_provider", sa.String(length=32), nullable=True),
        sa.Column("grader_model", sa.String(length=120), nullable=True),
        sa.Column("grader_confidence", sa.Float(), nullable=True),
    ):
        op.add_column("user_exercise_attempts", column)

    op.create_table(
        "exercise_grade_cache",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("user_id", uuid_type(), nullable=False),
        sa.Column("exercise_id", uuid_type(), nullable=False),
        sa.Column("answer_hash", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.Integer(), nullable=False),
        sa.Column("correct", sa.Boolean(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("expected", sa.Text(), nullable=False),
        sa.Column("feedback", sa.Text(), nullable=True),
        sa.Column("corrected_answer", sa.Text(), nullable=True),
        sa.Column("items", sa.JSON(), nullable=True),
        sa.Column("provider", sa.String(length=32), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exercise_id"], ["exercises.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id",
            "exercise_id",
            "answer_hash",
            "prompt_version",
            name="uq_grade_cache_answer",
        ),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_grade_cache_user_created", "exercise_grade_cache", ["user_id", "created_at"])
    op.create_index("ix_exercise_grade_cache_user_id", "exercise_grade_cache", ["user_id"])
    op.create_index("ix_exercise_grade_cache_exercise_id", "exercise_grade_cache", ["exercise_id"])


def downgrade() -> None:
    op.drop_index("ix_exercise_grade_cache_exercise_id", table_name="exercise_grade_cache")
    op.drop_index("ix_exercise_grade_cache_user_id", table_name="exercise_grade_cache")
    op.drop_index("ix_grade_cache_user_created", table_name="exercise_grade_cache")
    op.drop_table("exercise_grade_cache")
    for column in (
        "grader_confidence",
        "grader_model",
        "grader_provider",
        "feedback",
        "graded_by",
    ):
        op.drop_column("user_exercise_attempts", column)
