"""Private amenities and sharing choices, with no inferred answers.

Revision ID: 0013_listing_details
Revises: 0012_owner_review
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_listing_details"
down_revision: str | Sequence[str] | None = "0012_owner_review"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    amenities = (
        "water_supply",
        "electricity_connection",
        "parking",
        "fenced_compound",
        "security_presence",
        "internet_connection",
    )
    op.create_table(
        "listing_details",
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        *(sa.Column(name, sa.String(8), nullable=False) for name in amenities),
        sa.Column("share_phone", sa.Boolean(), nullable=True),
        sa.Column("share_whatsapp", sa.Boolean(), nullable=True),
        sa.Column("share_viewing_address", sa.Boolean(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version > 0", name=op.f("ck_listing_details_positive_version")),
        *(
            sa.CheckConstraint(
                f"{name} IN ('unknown', 'present', 'absent')",
                name=op.f(f"ck_listing_details_valid_{name}"),
            )
            for name in amenities
        ),
        sa.ForeignKeyConstraint(
            ["property_id"],
            ["properties.id"],
            ondelete="RESTRICT",
            name=op.f("fk_listing_details_property_id_properties"),
        ),
        sa.PrimaryKeyConstraint("property_id", name=op.f("pk_listing_details")),
    )
    op.create_table(
        "listing_details_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("property_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "version > 0 AND property_version > 0",
            name=op.f("ck_listing_details_events_positive_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["property_id"],
            ["listing_details.property_id"],
            ondelete="RESTRICT",
            name=op.f("fk_listing_details_events_property_id_listing_details"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_listing_details_events_actor_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_listing_details_events")),
        sa.UniqueConstraint(
            "property_id", "version", name=op.f("uq_listing_details_events_property_id")
        ),
    )
    op.create_index(
        "ix_listing_details_events_property_id", "listing_details_events", ["property_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_listing_details_events_property_id", table_name="listing_details_events")
    op.drop_table("listing_details_events")
    op.drop_table("listing_details")
