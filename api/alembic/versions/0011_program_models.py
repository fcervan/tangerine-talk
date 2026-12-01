"""programa por usuário, currículo, jobs de geração e tentativas

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-01

Esta migração prepara o motor de conteúdo personalizado:
- nível unitário no usuário (ZERO, A1...C2), com backfill das faixas antigas;
- `learning_programs`, `curriculum_documents`, `generation_jobs`;
- dono/programa nas unidades e referência de currículo em unidades, lições,
  itens e exercícios;
- habilidade (`skill`) e payload nos exercícios;
- tentativas por exercício para o painel.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

_TABLE_OPTIONS = {"mysql_charset": "utf8mb4", "mysql_collate": "utf8mb4_0900_as_cs"}

LEVELS = "'ZERO','A1','A2','B1','B2','C1','C2'"
PROGRAM_MODES = "'standard','curriculum'"
PROGRAM_STATUSES = (
    "'queued','planning','generating','validating','ready','partial','failed','cancelled'"
)
SOURCE_TYPES = "'file','text','url'"
EXERCISE_SKILLS = "'speaking','listening','writing','testing'"
EXERCISE_TYPES = (
    "'read_aloud','repeat_after','answer_spoken',"
    "'listen_choose','listen_type','dictation',"
    "'sentence_tiles','translate_write','fill_blank','order_words',"
    "'flashcard','multiple_choice','matching','image_naming','quiz','translation'"
)
OLD_EXERCISE_TYPES = "'flashcard','multiple_choice','translation','image_naming'"


def uuid_type() -> sa.types.TypeEngine[object]:
    return sa.LargeBinary(16).with_variant(mysql.BINARY(16), "mysql")


def timestamp_type() -> sa.types.TypeEngine[object]:
    return sa.DateTime().with_variant(mysql.DATETIME(fsp=6), "mysql")


def long_text_type() -> sa.types.TypeEngine[object]:
    return sa.Text().with_variant(mysql.LONGTEXT(), "mysql")


def upgrade() -> None:
    # ------------------------------------------------------------------
    # Usuário: nível unitário + backfill das faixas do onboarding v2.
    # ------------------------------------------------------------------
    op.add_column("users", sa.Column("level", sa.String(length=8), nullable=True))
    op.execute(
        """
        UPDATE users
        SET level = CASE level_band
            WHEN 'A1_A2' THEN 'A1'
            WHEN 'B1_B2' THEN 'B1'
            WHEN 'C1_C2' THEN 'C1'
            WHEN 'NONE' THEN 'ZERO'
            ELSE level
        END
        WHERE level IS NULL
        """
    )
    op.create_check_constraint(
        "ck_users_level",
        "users",
        f"level IS NULL OR level IN ({LEVELS})",
    )

    # ------------------------------------------------------------------
    # Currículo importado do usuário.
    # ------------------------------------------------------------------
    op.create_table(
        "curriculum_documents",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("user_id", uuid_type(), nullable=False),
        sa.Column("source_type", sa.String(length=16), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("content_type", sa.String(length=120), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("extracted_text", long_text_type(), nullable=False),
        sa.Column("outline", sa.JSON(), nullable=True),
        sa.Column("fetched_at", timestamp_type(), nullable=True),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.Column("updated_at", timestamp_type(), nullable=False),
        sa.CheckConstraint(
            f"source_type IN ({SOURCE_TYPES})",
            name="ck_curriculum_documents_source",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_curriculum_documents_user_id", "curriculum_documents", ["user_id"])
    op.create_index(
        "ix_curriculum_documents_user",
        "curriculum_documents",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_curriculum_documents_hash",
        "curriculum_documents",
        ["content_hash"],
    )

    # ------------------------------------------------------------------
    # Programa de aprendizagem do usuário.
    # ------------------------------------------------------------------
    op.create_table(
        "learning_programs",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("user_id", uuid_type(), nullable=False),
        sa.Column("target_language", sa.String(length=35), nullable=False),
        sa.Column("level", sa.String(length=8), nullable=False),
        sa.Column("mode", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="queued"),
        sa.Column("curriculum_document_id", uuid_type(), nullable=True),
        sa.Column("total_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_lessons", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_exercises", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("generated_units", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("generated_lessons", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("generated_exercises", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="1"),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("started_at", timestamp_type(), nullable=True),
        sa.Column("finished_at", timestamp_type(), nullable=True),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.Column("updated_at", timestamp_type(), nullable=False),
        sa.CheckConstraint(f"level IN ({LEVELS})", name="ck_learning_programs_level"),
        sa.CheckConstraint(f"mode IN ({PROGRAM_MODES})", name="ck_learning_programs_mode"),
        sa.CheckConstraint(
            f"status IN ({PROGRAM_STATUSES})", name="ck_learning_programs_status"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["curriculum_document_id"], ["curriculum_documents.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_learning_programs_user_id", "learning_programs", ["user_id"])
    op.create_index(
        "ix_learning_programs_target_language", "learning_programs", ["target_language"]
    )
    op.create_index("ix_learning_programs_status", "learning_programs", ["status"])
    op.create_index("ix_learning_programs_is_active", "learning_programs", ["is_active"])
    op.create_index(
        "ix_learning_programs_user_active", "learning_programs", ["user_id", "is_active"]
    )
    op.create_index(
        "ix_learning_programs_target_level",
        "learning_programs",
        ["target_language", "level"],
    )

    # ------------------------------------------------------------------
    # Fila de geração em background.
    # ------------------------------------------------------------------
    op.create_table(
        "generation_jobs",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("user_id", uuid_type(), nullable=False),
        sa.Column("program_id", uuid_type(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="queued"),
        sa.Column("stage", sa.String(length=32), nullable=True),
        sa.Column("total_lessons", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("done_lessons", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_exercises", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("done_exercises", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_label", sa.String(length=160), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", timestamp_type(), nullable=True),
        sa.Column("finished_at", timestamp_type(), nullable=True),
        sa.Column("heartbeat_at", timestamp_type(), nullable=True),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.Column("updated_at", timestamp_type(), nullable=False),
        sa.CheckConstraint(
            f"status IN ({PROGRAM_STATUSES})", name="ck_generation_jobs_status"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["program_id"], ["learning_programs.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        **_TABLE_OPTIONS,
    )
    op.create_index("ix_generation_jobs_user_id", "generation_jobs", ["user_id"])
    op.create_index("ix_generation_jobs_program_id", "generation_jobs", ["program_id"])
    op.create_index("ix_generation_jobs_status", "generation_jobs", ["status"])
    op.create_index(
        "ix_generation_jobs_pending", "generation_jobs", ["status", "created_at"]
    )
    op.create_index(
        "ix_generation_jobs_user", "generation_jobs", ["user_id", "created_at"]
    )

    # ------------------------------------------------------------------
    # Tentativas por exercício (painel, missões, proficiência).
    # ------------------------------------------------------------------
    op.create_table(
        "user_exercise_attempts",
        sa.Column("id", uuid_type(), nullable=False),
        sa.Column("user_id", uuid_type(), nullable=False),
        sa.Column("lesson_id", uuid_type(), nullable=False),
        sa.Column("exercise_id", uuid_type(), nullable=False),
        sa.Column("skill", sa.String(length=16), nullable=True),
        sa.Column("is_correct", sa.Boolean(), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", timestamp_type(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["lesson_id"], ["lessons.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exercise_id"], ["exercises.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        **_TABLE_OPTIONS,
    )
    op.create_index(
        "ix_user_exercise_attempts_user_id", "user_exercise_attempts", ["user_id"]
    )
    op.create_index(
        "ix_user_exercise_attempts_lesson_id", "user_exercise_attempts", ["lesson_id"]
    )
    op.create_index(
        "ix_user_exercise_attempts_exercise_id",
        "user_exercise_attempts",
        ["exercise_id"],
    )
    op.create_index(
        "ix_exercise_attempts_user_created",
        "user_exercise_attempts",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_exercise_attempts_user_skill",
        "user_exercise_attempts",
        ["user_id", "skill"],
    )

    # ------------------------------------------------------------------
    # Unidades: dono, programa e escopo oficial/gerado.
    # ------------------------------------------------------------------
    op.drop_constraint("ck_units_level", "units", type_="check")
    op.alter_column(
        "units",
        "level",
        type_=sa.String(length=8),
        existing_type=sa.String(length=2),
        existing_nullable=False,
    )
    op.create_check_constraint("ck_units_level", "units", f"level IN ({LEVELS})")
    op.add_column("units", sa.Column("program_id", uuid_type(), nullable=True))
    op.add_column("units", sa.Column("owner_user_id", uuid_type(), nullable=True))
    op.add_column(
        "units",
        sa.Column("scope", sa.String(length=40), nullable=False, server_default="official"),
    )
    op.add_column("units", sa.Column("source_ref", sa.String(length=255), nullable=True))
    op.create_index("ix_units_program_id", "units", ["program_id"])
    op.create_index("ix_units_owner_user_id", "units", ["owner_user_id"])
    op.create_foreign_key(
        "fk_units_program_id",
        "units",
        "learning_programs",
        ["program_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_units_owner_user_id",
        "units",
        "users",
        ["owner_user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint("uq_units_target_slug", "units", type_="unique")
    op.create_unique_constraint(
        "uq_units_target_slug_scope",
        "units",
        ["target_language", "slug", "scope"],
    )

    # ------------------------------------------------------------------
    # Lições/itens/exercícios: referência de currículo e habilidade.
    # ------------------------------------------------------------------
    op.add_column("lessons", sa.Column("source_ref", sa.String(length=255), nullable=True))
    op.add_column("items", sa.Column("source_ref", sa.String(length=255), nullable=True))

    op.add_column("exercises", sa.Column("skill", sa.String(length=16), nullable=True))
    op.add_column("exercises", sa.Column("payload", sa.JSON(), nullable=True))
    op.add_column("exercises", sa.Column("audio_text", sa.String(length=500), nullable=True))
    op.add_column("exercises", sa.Column("explanation", sa.String(length=500), nullable=True))
    op.add_column("exercises", sa.Column("source_ref", sa.String(length=255), nullable=True))
    op.add_column(
        "exercises", sa.Column("validated_at", timestamp_type(), nullable=True)
    )
    op.create_index(
        "ix_exercises_lesson_skill", "exercises", ["lesson_id", "skill"]
    )
    op.create_index("ix_exercises_skill", "exercises", ["skill"])
    op.drop_constraint("ck_exercises_type", "exercises", type_="check")
    op.create_check_constraint(
        "ck_exercises_type", "exercises", f"type IN ({EXERCISE_TYPES})"
    )
    op.create_check_constraint(
        "ck_exercises_skill",
        "exercises",
        f"skill IS NULL OR skill IN ({EXERCISE_SKILLS})",
    )


def downgrade() -> None:
    # Exercícios dos novos subtipos não cabem no CHECK antigo.
    op.drop_constraint("ck_exercises_skill", "exercises", type_="check")
    op.drop_constraint("ck_exercises_type", "exercises", type_="check")
    op.execute(f"DELETE FROM exercises WHERE type NOT IN ({OLD_EXERCISE_TYPES})")
    op.create_check_constraint(
        "ck_exercises_type", "exercises", f"type IN ({OLD_EXERCISE_TYPES})"
    )
    op.drop_index("ix_exercises_skill", table_name="exercises")
    op.drop_index("ix_exercises_lesson_skill", table_name="exercises")
    op.drop_column("exercises", "validated_at")
    op.drop_column("exercises", "source_ref")
    op.drop_column("exercises", "explanation")
    op.drop_column("exercises", "audio_text")
    op.drop_column("exercises", "payload")
    op.drop_column("exercises", "skill")

    op.drop_column("items", "source_ref")
    op.drop_column("lessons", "source_ref")

    op.drop_constraint("uq_units_target_slug_scope", "units", type_="unique")
    # Unidades geradas podem repetir target_language+slug; some com elas antes
    # de voltar à unicidade global.
    op.execute("DELETE FROM units WHERE owner_user_id IS NOT NULL")
    op.create_unique_constraint(
        "uq_units_target_slug", "units", ["target_language", "slug"]
    )
    op.drop_constraint("fk_units_owner_user_id", "units", type_="foreignkey")
    op.drop_constraint("fk_units_program_id", "units", type_="foreignkey")
    op.drop_index("ix_units_owner_user_id", table_name="units")
    op.drop_index("ix_units_program_id", table_name="units")
    op.drop_column("units", "source_ref")
    op.drop_column("units", "scope")
    op.drop_column("units", "owner_user_id")
    op.drop_column("units", "program_id")
    op.drop_constraint("ck_units_level", "units", type_="check")
    op.alter_column(
        "units",
        "level",
        type_=sa.String(length=2),
        existing_type=sa.String(length=8),
        existing_nullable=False,
    )
    op.create_check_constraint(
        "ck_units_level", "units", "level IN ('A1','A2','B1','B2','C1','C2')"
    )

    op.drop_table("user_exercise_attempts")
    op.drop_table("generation_jobs")
    op.drop_table("learning_programs")
    op.drop_table("curriculum_documents")

    op.drop_constraint("ck_users_level", "users", type_="check")
    op.drop_column("users", "level")
