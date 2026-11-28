"""exercício de imagem (image_naming) e colunas de imagem

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

OLD_TYPES = "'flashcard','multiple_choice','translation'"
NEW_TYPES = "'flashcard','multiple_choice','translation','image_naming'"


def upgrade() -> None:
    op.add_column(
        "exercises",
        sa.Column("image_prompt", sa.String(500), nullable=True),
    )
    op.add_column(
        "exercises",
        sa.Column("image_static", sa.String(120), nullable=True),
    )
    op.drop_constraint("ck_exercises_type", "exercises", type_="check")
    op.create_check_constraint(
        "ck_exercises_type",
        "exercises",
        f"type IN ({NEW_TYPES})",
    )


def downgrade() -> None:
    # Exercícios de imagem não cabem no tipo antigo: some com eles.
    op.execute("DELETE FROM exercises WHERE type = 'image_naming'")
    op.drop_constraint("ck_exercises_type", "exercises", type_="check")
    op.create_check_constraint(
        "ck_exercises_type",
        "exercises",
        f"type IN ({OLD_TYPES})",
    )
    op.drop_column("exercises", "image_static")
    op.drop_column("exercises", "image_prompt")
