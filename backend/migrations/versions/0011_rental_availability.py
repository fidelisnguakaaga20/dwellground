"""Private version-bound owner availability declarations.

Revision ID: 0011_rental_availability
Revises: 0010_media_jobs
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_rental_availability"
down_revision: str | Sequence[str] | None = "0010_media_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # No existing offer receives an inferred availability declaration.
    for table in ("rental_availability", "availability_events"):
        columns = [
            sa.Column("offer_id", sa.Uuid(), nullable=False),
            sa.Column("state", sa.String(16), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("property_version", sa.Integer(), nullable=False),
            sa.Column("offer_version", sa.Integer(), nullable=False),
            sa.Column("declared_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        ]
        constraints = [
            sa.CheckConstraint(
                "state IN ('available', 'pending', 'rented', 'withdrawn')",
                name=op.f(f"ck_{table}_valid_state"),
            ),
            sa.CheckConstraint(
                "(state = 'available' AND expires_at IS NOT NULL AND expires_at > declared_at "
                "AND expires_at <= declared_at + interval '30 days') "
                "OR (state <> 'available' AND expires_at IS NULL)",
                name=op.f(f"ck_{table}_paired_deadline"),
            ),
            sa.CheckConstraint(
                "version > 0 AND property_version > 0 AND offer_version > 0",
                name=op.f(f"ck_{table}_positive_versions"),
            ),
        ]
        if table == "rental_availability":
            constraints.extend(
                [
                    sa.ForeignKeyConstraint(
                        ["offer_id"],
                        ["rental_offers.id"],
                        name=op.f("fk_rental_availability_offer_id_rental_offers"),
                        ondelete="RESTRICT",
                    ),
                    sa.PrimaryKeyConstraint("offer_id", name=op.f("pk_rental_availability")),
                ]
            )
        else:
            columns.extend(
                [
                    sa.Column("id", sa.Uuid(), nullable=False),
                    sa.Column("actor_user_id", sa.Uuid(), nullable=False),
                    sa.Column("action", sa.String(16), nullable=False),
                ]
            )
            constraints.extend(
                [
                    sa.CheckConstraint(
                        "action IN ('declared', 'archived')",
                        name=op.f("ck_availability_events_valid_action"),
                    ),
                    sa.ForeignKeyConstraint(
                        ["offer_id"],
                        ["rental_availability.offer_id"],
                        name=op.f("fk_availability_events_offer_id_rental_availability"),
                        ondelete="RESTRICT",
                    ),
                    sa.ForeignKeyConstraint(
                        ["actor_user_id"],
                        ["users.id"],
                        name=op.f("fk_availability_events_actor_user_id_users"),
                        ondelete="RESTRICT",
                    ),
                    sa.PrimaryKeyConstraint("id", name=op.f("pk_availability_events")),
                    sa.UniqueConstraint(
                        "offer_id", "version", name=op.f("uq_availability_events_offer_id")
                    ),
                ]
            )
        op.create_table(table, *columns, *constraints)
    op.create_index("ix_availability_events_offer_id", "availability_events", ["offer_id"])


def downgrade() -> None:
    # Local destructive downgrade removes declarations/events, never properties or photos.
    op.drop_index("ix_availability_events_offer_id", table_name="availability_events")
    op.drop_table("availability_events")
    op.drop_table("rental_availability")
