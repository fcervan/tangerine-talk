"""entrevistas com IA, currículo profissional e gravações

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-28

Quatro tabelas novas: o CV profissional (`resumes`), a sessão de entrevista, os
turnos da conversa e o registro do vídeo gravado no navegador.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

_TABLE_OPTIONS = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_as_cs"}


def uuid_type() -> sa.types.TypeEngine[object]:
    return sa.LargeBinary(16).with_variant(mysql.BINARY(16), "mysql")


def timestamp_type() -> sa.types.TypeEngine[object]:
    return sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


def upgrade() -> None:
    op.create_table(
        "resumes",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("user_id", uuid_type(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("language", sa.String(length=35), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("content_type", sa.String(length=120), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column("profile", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.Column("updated_at", timestamp_type(), nullable=False),
        sa.CheckConstraint("source IN ('upload','text')", name="ck_resumes_source"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_resumes_user_id", "resumes", ["user_id"])
    op.create_index("ix_resumes_user_created", "resumes", ["user_id", "created_at"])

    op.create_table(
        "interview_sessions",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("user_id", uuid_type(), nullable=False),
        sa.Column("target_language", sa.String(length=35), nullable=False),
        sa.Column("ui_language", sa.String(length=35), nullable=False),
        sa.Column("stage", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("resume_id", uuid_type(), nullable=True),
        sa.Column("job_description", sa.Text(), nullable=True),
        sa.Column("script_key", sa.String(length=40), nullable=True),
        sa.Column("script", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("turn_count", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("report", sa.JSON(), nullable=True),
        sa.Column("xp_awarded", sa.Integer(), nullable=False),
        sa.Column("last_provider", sa.String(length=32), nullable=True),
        sa.Column("last_model", sa.String(length=120), nullable=True),
        sa.Column("started_at", timestamp_type(), nullable=False),
        sa.Column("ended_at", timestamp_type(), nullable=True),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.CheckConstraint(
            "status IN ('active','completed','abandoned')", name="ck_interview_sessions_status"
        ),
        sa.CheckConstraint(
            "mode IN ('vocab','resume','job','open')", name="ck_interview_sessions_mode"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resume_id"], ["resumes.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_interview_sessions_user_id", "interview_sessions", ["user_id"])
    op.create_index(
        "ix_interview_sessions_user_created", "interview_sessions", ["user_id", "created_at"]
    )

    op.create_table(
        "interview_turns",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("session_id", uuid_type(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("translation", sa.Text(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("meta", sa.JSON(), nullable=True),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.CheckConstraint("role IN ('interviewer','candidate')", name="ck_interview_turns_role"),
        sa.ForeignKeyConstraint(["session_id"], ["interview_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "seq", name="uq_interview_turns_seq"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_interview_turns_session_id", "interview_turns", ["session_id"])

    op.create_table(
        "interview_recordings",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("session_id", uuid_type(), nullable=False),
        sa.Column("user_id", uuid_type(), nullable=False),
        sa.Column("storage_path", sa.String(length=400), nullable=False),
        sa.Column("content_type", sa.String(length=80), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.Column("updated_at", timestamp_type(), nullable=False),
        sa.CheckConstraint(
            "status IN ('uploading','ready','failed')", name="ck_interview_recordings_status"
        ),
        sa.ForeignKeyConstraint(["session_id"], ["interview_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", name="uq_interview_recordings_session"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_interview_recordings_session_id", "interview_recordings", ["session_id"])
    op.create_index("ix_interview_recordings_user_id", "interview_recordings", ["user_id"])
    op.create_index(
        "ix_interview_recordings_user_created",
        "interview_recordings",
        ["user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_interview_recordings_user_created", table_name="interview_recordings")
    op.drop_index("ix_interview_recordings_user_id", table_name="interview_recordings")
    op.drop_index("ix_interview_recordings_session_id", table_name="interview_recordings")
    op.drop_table("interview_recordings")
    op.drop_index("ix_interview_turns_session_id", table_name="interview_turns")
    op.drop_table("interview_turns")
    op.drop_index("ix_interview_sessions_user_created", table_name="interview_sessions")
    op.drop_index("ix_interview_sessions_user_id", table_name="interview_sessions")
    op.drop_table("interview_sessions")
    op.drop_index("ix_resumes_user_created", table_name="resumes")
    op.drop_index("ix_resumes_user_id", table_name="resumes")
    op.drop_table("resumes")
