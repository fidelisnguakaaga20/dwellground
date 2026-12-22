"""Owners are reminded when a renter waits a day for a reply (decision 229).

Revision ID: 0051_enquiry_waiting
Revises: 0050_house_alerts

No new table: notices gain the "enquiry_waiting" kind, which links to the owner's own
conversation page.
"""

import sqlalchemy as sa
from alembic import op

revision = "0051_enquiry_waiting"
down_revision = "0050_house_alerts"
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
)
NEW_KINDS = (*OLD_KINDS, "enquiry_waiting")


def kind_check(kinds):
    op.execute("ALTER TABLE notices DROP CONSTRAINT ck_notices_kind")
    op.execute(f"ALTER TABLE notices ADD CONSTRAINT ck_notices_kind CHECK (kind IN {kinds})")


def upgrade():
    kind_check(NEW_KINDS)


def downgrade():
    retained = (
        op.get_bind()
        .execute(sa.text("SELECT EXISTS (SELECT 1 FROM notices WHERE kind = 'enquiry_waiting')"))
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete owners' reply reminders.")
    kind_check(OLD_KINDS)
