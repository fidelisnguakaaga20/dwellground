"""durable_media_processing

Revision ID: 0010_media_jobs
Revises: 0009_photo_quarantine
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_media_jobs"
down_revision: str | Sequence[str] | None = "0009_photo_quarantine"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Reviewed durable-job schema; no original is scanned or released by migration.
    op.create_table(
        "media_jobs",
        sa.Column("photo_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default="pending", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "available_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("lease_token", sa.Uuid(), nullable=True),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=32), nullable=True),
        sa.Column("derivative_key", sa.Uuid(), nullable=True),
        sa.Column("derivative_digest", sa.String(length=64), nullable=True),
        sa.Column("derivative_bytes", sa.Integer(), nullable=True),
        sa.Column("derivative_width", sa.Integer(), nullable=True),
        sa.Column("derivative_height", sa.Integer(), nullable=True),
        sa.Column("scanner_version", sa.String(length=160), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'running' AND lease_token IS NOT NULL AND lease_until IS NOT NULL) "
            "OR (status <> 'running' AND lease_token IS NULL AND lease_until IS NULL)",
            name=op.f("ck_media_jobs_paired_lease"),
        ),
        sa.CheckConstraint(
            "(status IN ('ready','cancelled') AND derivative_key IS NOT NULL "
            "AND derivative_digest IS NOT NULL AND derivative_bytes IS NOT NULL "
            "AND derivative_width IS NOT NULL AND derivative_height IS NOT NULL "
            "AND derivative_bytes BETWEEN 1 AND 2097152 AND derivative_width BETWEEN 1 AND 1600 "
            "AND derivative_height BETWEEN 1 AND 1600 AND scanner_version IS NOT NULL) "
            "OR (status <> 'ready' AND derivative_key IS NULL AND derivative_digest IS NULL "
            "AND derivative_bytes IS NULL AND derivative_width IS NULL "
            "AND derivative_height IS NULL)",
            name=op.f("ck_media_jobs_paired_derivative"),
        ),
        sa.CheckConstraint(
            "status IN ('pending','running','retry','blocked','failed',"
            "'rejected','ready','cancelled')",
            name=op.f("ck_media_jobs_valid_status"),
        ),
        sa.CheckConstraint(
            "derivative_digest IS NULL OR length(derivative_digest) = 64",
            name=op.f("ck_media_jobs_valid_digest"),
        ),
        sa.CheckConstraint(
            "version > 0 AND attempts BETWEEN 0 AND 5", name=op.f("ck_media_jobs_bounded_attempts")
        ),
        sa.ForeignKeyConstraint(
            ["photo_id"],
            ["property_photos.id"],
            name=op.f("fk_media_jobs_photo_id_property_photos"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("photo_id", name=op.f("pk_media_jobs")),
        sa.UniqueConstraint("derivative_key", name=op.f("uq_media_jobs_derivative_key")),
    )
    op.create_index(
        op.f("ix_media_jobs_available_at"), "media_jobs", ["available_at"], unique=False
    )
    op.create_index(op.f("ix_media_jobs_status"), "media_jobs", ["status"], unique=False)
    # Existing selected originals are queued, never marked clean or publishable.
    op.execute(
        "INSERT INTO media_jobs (photo_id) SELECT id FROM property_photos "
        "WHERE state = 'quarantined'"
    )


def downgrade() -> None:
    # Local destructive downgrade removes processing state; files remain private.
    op.drop_index(op.f("ix_media_jobs_status"), table_name="media_jobs")
    op.drop_index(op.f("ix_media_jobs_available_at"), table_name="media_jobs")
    op.drop_table("media_jobs")
