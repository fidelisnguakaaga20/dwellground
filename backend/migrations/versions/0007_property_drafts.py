"""Landlord activation and private physical-unit drafts, without rental offers."""

import sqlalchemy as sa
from alembic import op

revision = "0007_property_drafts"
down_revision = "0006_account_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "landlord_activations",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "properties",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("creation_digest", sa.String(64), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("property_type", sa.String(20)),
        sa.Column("bedrooms", sa.Integer()),
        sa.Column("bathrooms", sa.Integer()),
        sa.Column("furnishing", sa.String(20)),
        sa.Column("area_description", sa.String(200)),
        sa.Column("description", sa.String(2000)),
        sa.Column("private_address", sa.String(500)),
        sa.Column("state", sa.String(16), server_default="draft", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("owner_id", "request_id", name=op.f("uq_properties_owner_id")),
        sa.CheckConstraint(
            "length(btrim(label)) BETWEEN 2 AND 100", name=op.f("ck_properties_valid_label")
        ),
        sa.CheckConstraint(
            "state IN ('draft', 'archived')", name=op.f("ck_properties_valid_state")
        ),
        sa.CheckConstraint("version > 0", name=op.f("ck_properties_positive_version")),
        sa.CheckConstraint(
            "property_type IS NULL OR property_type IN ('self_contained', 'flat', 'house')",
            name=op.f("ck_properties_valid_property_type"),
        ),
        sa.CheckConstraint(
            "bedrooms IS NULL OR bedrooms BETWEEN 0 AND 50",
            name=op.f("ck_properties_valid_bedrooms"),
        ),
        sa.CheckConstraint(
            "bathrooms IS NULL OR bathrooms BETWEEN 0 AND 50",
            name=op.f("ck_properties_valid_bathrooms"),
        ),
        sa.CheckConstraint(
            "furnishing IS NULL OR furnishing IN ('unfurnished', 'semi_furnished', 'furnished')",
            name=op.f("ck_properties_valid_furnishing"),
        ),
        sa.CheckConstraint(
            "(state = 'draft' AND archived_at IS NULL) OR "
            "(state = 'archived' AND archived_at IS NOT NULL)",
            name=op.f("ck_properties_paired_archive"),
        ),
    )
    op.create_index("ix_properties_owner_id", "properties", ["owner_id"])
    op.create_table(
        "property_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "property_id",
            sa.Uuid(),
            sa.ForeignKey("properties.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("property_id", "version", name=op.f("uq_property_events_property_id")),
        sa.CheckConstraint(
            "action IN ('created', 'updated', 'archived')",
            name=op.f("ck_property_events_valid_action"),
        ),
        sa.CheckConstraint("version > 0", name=op.f("ck_property_events_positive_version")),
    )


def downgrade() -> None:
    # Removing draft capability never revives existing sessions or removes MFA.
    op.execute(
        "UPDATE auth_sessions SET revoked_at = now() "
        "WHERE user_id IS NOT NULL AND revoked_at IS NULL"
    )
    op.drop_table("property_events")
    op.drop_table("properties")
    op.drop_table("landlord_activations")
