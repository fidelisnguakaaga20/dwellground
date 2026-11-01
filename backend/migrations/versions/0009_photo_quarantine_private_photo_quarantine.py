"""private_photo_quarantine

Revision ID: 0009_photo_quarantine
Revises: 0008_rental_costs
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_photo_quarantine"
down_revision: str | Sequence[str] | None = "0008_rental_costs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Reviewed private quarantine schema; no existing records are rewritten.
    op.create_table(
        "property_photos",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(length=16), server_default="quarantined", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("image_format", sa.String(length=4), nullable=False),
        sa.Column("content_digest", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(state = 'quarantined' AND withdrawn_at IS NULL) OR "
            "(state <> 'quarantined' AND withdrawn_at IS NOT NULL)",
            name=op.f("ck_property_photos_paired_withdrawal"),
        ),
        sa.CheckConstraint(
            "image_format IN ('JPEG', 'PNG', 'WEBP')", name=op.f("ck_property_photos_valid_format")
        ),
        sa.CheckConstraint(
            "state IN ('quarantined', 'removed', 'withdrawn')",
            name=op.f("ck_property_photos_valid_state"),
        ),
        sa.CheckConstraint(
            "byte_size BETWEEN 1 AND 10485760", name=op.f("ck_property_photos_bounded_size")
        ),
        sa.CheckConstraint(
            "length(content_digest) = 64", name=op.f("ck_property_photos_valid_digest")
        ),
        sa.CheckConstraint("version > 0", name=op.f("ck_property_photos_positive_version")),
        sa.CheckConstraint(
            "width BETWEEN 1 AND 12000 AND height BETWEEN 1 AND 12000 "
            "AND width * height <= 24000000",
            name=op.f("ck_property_photos_bounded_dimensions"),
        ),
        sa.ForeignKeyConstraint(
            ["property_id"],
            ["properties.id"],
            name=op.f("fk_property_photos_property_id_properties"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_property_photos")),
        sa.UniqueConstraint(
            "property_id", "request_id", name=op.f("uq_property_photos_property_id")
        ),
    )
    op.create_index(
        op.f("ix_property_photos_property_id"), "property_photos", ["property_id"], unique=False
    )
    op.create_table(
        "photo_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("photo_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "action IN ('uploaded', 'removed', 'withdrawn')",
            name=op.f("ck_photo_events_valid_action"),
        ),
        sa.CheckConstraint("version > 0", name=op.f("ck_photo_events_positive_version")),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_photo_events_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["photo_id"],
            ["property_photos.id"],
            name=op.f("fk_photo_events_photo_id_property_photos"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_photo_events")),
        sa.UniqueConstraint("photo_id", "version", name=op.f("uq_photo_events_photo_id")),
    )


def downgrade() -> None:
    # Local destructive downgrade drops metadata, not retained quarantine files.
    op.drop_table("photo_events")
    op.drop_index(op.f("ix_property_photos_property_id"), table_name="property_photos")
    op.drop_table("property_photos")
