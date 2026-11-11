"""quick generations (Stage 6F)

Revision ID: 0012_quick_generations
Revises: 0011_mouth_calibrations
Create Date: 2026-11-09

Adds one-off generation records that are not tied to project/scene/shot. Jobs of
kind `quick_generate` have no shot_id/scene_id; render attempts may have a NULL
shot_id only when they belong to such a job.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012_quick_generations"
down_revision: str | None = "0011_mouth_calibrations"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quick_generations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "input_artifact_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("artifacts.id"),
            nullable=True,
        ),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("workflow", sa.Text(), nullable=False),
        sa.Column("preset", sa.Text(), nullable=True),
        sa.Column("seed", sa.BigInteger(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("frames", sa.Integer(), nullable=False),
        sa.Column("fps", sa.Numeric(8, 3), nullable=False),
        sa.Column("cfg_scale", sa.Numeric(6, 3), nullable=False),
        sa.Column("parameters", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.add_column(
        "jobs",
        sa.Column("quick_generation_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_jobs_quick_generation",
        "jobs",
        "quick_generations",
        ["quick_generation_id"],
        ["id"],
    )
    op.create_unique_constraint(
        "uq_jobs_quick_generation", "jobs", ["quick_generation_id"]
    )
    op.drop_constraint("ck_jobs_single_target", "jobs", type_="check")
    op.create_check_constraint(
        "ck_jobs_single_target",
        "jobs",
        "((kind = 'quick_generate' AND scene_id IS NULL AND shot_id IS NULL"
        "  AND quick_generation_id IS NOT NULL)"
        " OR (kind <> 'quick_generate'"
        "  AND (scene_id IS NOT NULL)::int + (shot_id IS NOT NULL)::int = 1"
        "  AND quick_generation_id IS NULL))",
    )
    op.alter_column(
        "render_attempts", "shot_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True
    )


def downgrade() -> None:
    op.alter_column(
        "render_attempts", "shot_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False
    )
    op.drop_constraint("ck_jobs_single_target", "jobs", type_="check")
    op.create_check_constraint(
        "ck_jobs_single_target",
        "jobs",
        "(scene_id IS NOT NULL)::int + (shot_id IS NOT NULL)::int = 1",
    )
    op.drop_constraint("uq_jobs_quick_generation", "jobs", type_="unique")
    op.drop_constraint("fk_jobs_quick_generation", "jobs", type_="foreignkey")
    op.drop_column("jobs", "quick_generation_id")
    op.drop_table("quick_generations")
