"""Renters hear when a saved house is rented, taken off or changes rent (decision 243).

Revision ID: 0052_saved_house_updates
Revises: 0051_enquiry_waiting

No new table: notices gain the "saved_gone" and "saved_new_rent" kinds.
"""

import sqlalchemy as sa
from alembic import op

revision = "0052_saved_house_updates"
down_revision = "0051_enquiry_waiting"
branch_labels = None
depends_on = None

# Frozen copies as of this revision.
OLD_KINDS = (
    "enquiry_message",
    "viewing_requested",
    "viewing_updated",
    "viewing_reminder",
    "report_closed",
    "listing_suspended",
    "house_alert",
    "enquiry_waiting",
)
NEW_KINDS = (*OLD_KINDS, "saved_gone", "saved_new_rent")


def kind_check(kinds):
    op.execute("ALTER TABLE notices DROP CONSTRAINT ck_notices_kind")
    op.execute(f"ALTER TABLE notices ADD CONSTRAINT ck_notices_kind CHECK (kind IN {kinds})")


def upgrade():
    kind_check(NEW_KINDS)


def downgrade():
    retained = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM notices "
                "WHERE kind IN ('saved_gone', 'saved_new_rent'))"
            )
        )
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete renters' saved-house updates.")
    kind_check(OLD_KINDS)
