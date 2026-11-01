"""Private owner review requests; no approval or inferred submissions.

Revision ID: 0012_owner_review
Revises: 0011_rental_availability
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_owner_review"
down_revision: str | Sequence[str] | None = "0011_rental_availability"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "listing_reviews",
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("offer_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("property_version", sa.Integer(), nullable=False),
        sa.Column("offer_version", sa.Integer(), nullable=False),
        sa.Column("availability_version", sa.Integer(), nullable=False),
        sa.Column("context_digest", sa.String(64), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "state IN ('draft', 'submitted', 'archived')",
            name=op.f("ck_listing_reviews_valid_state"),
        ),
        sa.CheckConstraint(
            "version > 0 AND property_version > 0 AND offer_version > 0 "
            "AND availability_version > 0",
            name=op.f("ck_listing_reviews_positive_versions"),
        ),
        sa.CheckConstraint(
            "context_digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_listing_reviews_valid_digest")
        ),
        sa.ForeignKeyConstraint(
            ["property_id"],
            ["properties.id"],
            ondelete="RESTRICT",
            name=op.f("fk_listing_reviews_property_id_properties"),
        ),
        sa.ForeignKeyConstraint(
            ["offer_id"],
            ["rental_offers.id"],
            ondelete="RESTRICT",
            name=op.f("fk_listing_reviews_offer_id_rental_offers"),
        ),
        sa.PrimaryKeyConstraint("property_id", name=op.f("pk_listing_reviews")),
        sa.UniqueConstraint("offer_id", name=op.f("uq_listing_reviews_offer_id")),
    )
    op.create_table(
        "review_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("context_digest", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version > 0", name=op.f("ck_review_events_positive_version")),
        sa.CheckConstraint(
            "action IN ('submitted', 'withdrawn', 'archived')",
            name=op.f("ck_review_events_valid_action"),
        ),
        sa.CheckConstraint(
            "context_digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_review_events_valid_digest")
        ),
        sa.ForeignKeyConstraint(
            ["property_id"],
            ["listing_reviews.property_id"],
            ondelete="RESTRICT",
            name=op.f("fk_review_events_property_id_listing_reviews"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_review_events_actor_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_events")),
        sa.UniqueConstraint("property_id", "version", name=op.f("uq_review_events_property_id")),
    )
    op.create_index("ix_review_events_property_id", "review_events", ["property_id"])


def downgrade() -> None:
    op.drop_index("ix_review_events_property_id", table_name="review_events")
    op.drop_table("review_events")
    op.drop_table("listing_reviews")
