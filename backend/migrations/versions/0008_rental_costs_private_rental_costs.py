"""private_rental_costs

Revision ID: 0008_rental_costs
Revises: 0007_property_drafts
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_rental_costs"
down_revision: str | Sequence[str] | None = "0007_property_drafts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Reviewed private-offer schema; no property/user data is rewritten.
    op.create_table(
        "rental_offers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(length=16), server_default="draft", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="NGN", nullable=False),
        sa.Column("rent_amount_kobo", sa.BigInteger(), nullable=True),
        sa.Column("rent_period", sa.String(length=5), nullable=True),
        sa.Column("upfront_periods", sa.Integer(), nullable=True),
        sa.Column("available_from", sa.Date(), nullable=True),
        sa.Column("no_other_mandatory_charges", sa.Boolean(), nullable=True),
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
        sa.CheckConstraint("currency = 'NGN'", name=op.f("ck_rental_offers_valid_currency")),
        sa.CheckConstraint(
            "rent_period IS NULL OR rent_period IN ('month', 'year')",
            name=op.f("ck_rental_offers_valid_period"),
        ),
        sa.CheckConstraint(
            "state IN ('draft', 'archived')", name=op.f("ck_rental_offers_valid_state")
        ),
        sa.CheckConstraint(
            "rent_amount_kobo IS NULL OR rent_amount_kobo BETWEEN 1 AND 100000000000000",
            name=op.f("ck_rental_offers_valid_rent"),
        ),
        sa.CheckConstraint(
            "upfront_periods IS NULL OR upfront_periods BETWEEN 1 AND 24",
            name=op.f("ck_rental_offers_valid_upfront"),
        ),
        sa.CheckConstraint("version > 0", name=op.f("ck_rental_offers_positive_version")),
        sa.ForeignKeyConstraint(
            ["property_id"],
            ["properties.id"],
            name=op.f("fk_rental_offers_property_id_properties"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rental_offers")),
    )
    op.create_index(
        op.f("ix_rental_offers_property_id"), "rental_offers", ["property_id"], unique=False
    )
    op.create_index(
        "uq_rental_offers_current_property",
        "rental_offers",
        ["property_id"],
        unique=True,
        postgresql_where=sa.text("state <> 'archived'"),
    )
    op.create_table(
        "rental_charges",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("offer_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False),
        sa.Column("purpose", sa.String(length=100), nullable=False),
        sa.Column("amount_kobo", sa.BigInteger(), nullable=True),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("mandatory", sa.Boolean(), nullable=False),
        sa.Column("refundability", sa.String(length=16), nullable=True),
        sa.Column("refund_conditions", sa.String(length=500), nullable=True),
        sa.Column("frequency", sa.String(length=7), nullable=True),
        sa.Column("due_before_move_in_kobo", sa.BigInteger(), nullable=True),
        sa.Column("receiving_party", sa.String(length=100), nullable=True),
        sa.Column("payment_conditions", sa.String(length=500), nullable=True),
        sa.CheckConstraint(
            "category IN ('caution_deposit', 'service', 'agreement', 'estate', "
            "'utility_deposit', 'other')",
            name=op.f("ck_rental_charges_valid_category"),
        ),
        sa.CheckConstraint("currency = 'NGN'", name=op.f("ck_rental_charges_valid_currency")),
        sa.CheckConstraint(
            "frequency IS NULL OR frequency IN ('once', 'monthly', 'yearly')",
            name=op.f("ck_rental_charges_valid_frequency"),
        ),
        sa.CheckConstraint(
            "refundability IS NULL OR refundability IN ('refundable', 'non_refundable')",
            name=op.f("ck_rental_charges_valid_refundability"),
        ),
        sa.CheckConstraint(
            "amount_kobo IS NULL OR amount_kobo BETWEEN 0 AND 100000000000000",
            name=op.f("ck_rental_charges_valid_amount"),
        ),
        sa.CheckConstraint(
            "amount_kobo IS NULL OR due_before_move_in_kobo IS NULL OR "
            "due_before_move_in_kobo <= amount_kobo",
            name=op.f("ck_rental_charges_bounded_due"),
        ),
        sa.CheckConstraint(
            "due_before_move_in_kobo IS NULL OR "
            "due_before_move_in_kobo BETWEEN 0 AND 100000000000000",
            name=op.f("ck_rental_charges_valid_due"),
        ),
        sa.CheckConstraint(
            "position BETWEEN 0 AND 19", name=op.f("ck_rental_charges_valid_position")
        ),
        sa.ForeignKeyConstraint(
            ["offer_id"],
            ["rental_offers.id"],
            name=op.f("fk_rental_charges_offer_id_rental_offers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rental_charges")),
        sa.UniqueConstraint("offer_id", "position", name=op.f("uq_rental_charges_offer_id")),
    )
    op.create_table(
        "rental_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("offer_id", sa.Uuid(), nullable=False),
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
            "action IN ('created', 'updated', 'archived')",
            name=op.f("ck_rental_events_valid_action"),
        ),
        sa.CheckConstraint("version > 0", name=op.f("ck_rental_events_positive_version")),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_rental_events_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["offer_id"],
            ["rental_offers.id"],
            name=op.f("fk_rental_events_offer_id_rental_offers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rental_events")),
        sa.UniqueConstraint("offer_id", "version", name=op.f("uq_rental_events_offer_id")),
    )


def downgrade() -> None:
    # Destructive local downgrade: removes offer data, never revives sessions.
    op.drop_table("rental_events")
    op.drop_table("rental_charges")
    op.drop_index(
        "uq_rental_offers_current_property",
        table_name="rental_offers",
        postgresql_where=sa.text("state <> 'archived'"),
    )
    op.drop_index(op.f("ix_rental_offers_property_id"), table_name="rental_offers")
    op.drop_table("rental_offers")
