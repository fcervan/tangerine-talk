"""azure speech no catálogo de provedores

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-08

O `ck_provider_credentials_provider` é uma lista fechada de slugs. O Azure
Speech entra como provedor de TTS, então a restrição precisa aceitá-lo.
"""

from __future__ import annotations

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

_OLD = (
    "provider IN ('anthropic','groq','nvidia','ollama_cloud','ollama','openai',"
    "'openrouter','kokoro')"
)
_NEW = (
    "provider IN ('anthropic','azure','groq','nvidia','ollama_cloud','ollama','openai',"
    "'openrouter','kokoro')"
)


def upgrade() -> None:
    op.drop_constraint(
        "ck_provider_credentials_provider", "provider_credentials", type_="check"
    )
    op.create_check_constraint("ck_provider_credentials_provider", "provider_credentials", _NEW)


def downgrade() -> None:
    op.drop_constraint(
        "ck_provider_credentials_provider", "provider_credentials", type_="check"
    )
    op.create_check_constraint("ck_provider_credentials_provider", "provider_credentials", _OLD)
