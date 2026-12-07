"""último provedor/modelo usado na geração

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-02

O painel `/app` mostra qual provedor e modelo realmente responderam a última
lição gerada (não só a cadeia configurada). O worker grava esses campos a cada
resposta bem-sucedida; o retry mantém o último valor conhecido.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "generation_jobs",
        sa.Column("last_provider", sa.String(length=32), nullable=True),
    )
    op.add_column(
        "generation_jobs",
        sa.Column("last_model", sa.String(length=120), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("generation_jobs", "last_model")
    op.drop_column("generation_jobs", "last_provider")
