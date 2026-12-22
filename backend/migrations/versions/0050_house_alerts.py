"""Renters' new-house alerts and the alert notice (decision 228).

Revision ID: 0050_house_alerts
Revises: 0049_street_facts

Alerts do not feed the public listing, so they get no change-mark trigger. Notices gain the
"house_alert" kind, whose link is one public house page.
"""

import sqlalchemy as sa
from alembic import op

revision = "0050_house_alerts"
down_revision = "0049_street_facts"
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
)
NEW_KINDS = (*OLD_KINDS, "house_alert")
OLD_LINK = "link ~ '^/(account|landlord)/[a-z0-9/-]{1,72}$'"
NEW_LINK = (
    OLD_LINK + " OR link ~ "
    "'^/listings/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'"
)


def notice_checks(kinds, link):
    op.execute("ALTER TABLE notices DROP CONSTRAINT ck_notices_kind")
    op.execute(f"ALTER TABLE notices ADD CONSTRAINT ck_notices_kind CHECK (kind IN {kinds})")
    op.execute("ALTER TABLE notices DROP CONSTRAINT ck_notices_link")
    op.execute(f"ALTER TABLE notices ADD CONSTRAINT ck_notices_link CHECK ({link})")


def upgrade():
    op.execute("""
CREATE TABLE house_alerts (
    id UUID NOT NULL,
    user_id UUID NOT NULL,
    area_id UUID,
    property_type VARCHAR(20),
    max_annual_rent_kobo BIGINT,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_house_alerts PRIMARY KEY (id),
    CONSTRAINT ck_house_alerts_property_type CHECK (property_type IS NULL OR property_type IN
        ('self_contained', 'flat', 'house')),
    CONSTRAINT ck_house_alerts_max_rent CHECK (max_annual_rent_kobo IS NULL OR
        (max_annual_rent_kobo > 0 AND max_annual_rent_kobo <= 100000000000000)),
    CONSTRAINT ck_house_alerts_expiry CHECK (expires_at > created_at),
    CONSTRAINT fk_house_alerts_user_id_users FOREIGN KEY(user_id)
        REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT fk_house_alerts_area_id_geography_nodes FOREIGN KEY(area_id)
        REFERENCES geography_nodes (id) ON DELETE RESTRICT
)
""")
    op.execute("CREATE INDEX ix_house_alerts_user_id ON house_alerts (user_id)")
    op.execute("CREATE INDEX ix_house_alerts_expires_at ON house_alerts (expires_at)")
    notice_checks(NEW_KINDS, NEW_LINK)


def downgrade():
    bind = op.get_bind()
    retained = bind.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM house_alerts) "
            "OR EXISTS (SELECT 1 FROM notices WHERE kind = 'house_alert')"
        )
    ).scalar()
    if retained:
        raise RuntimeError("Refusing to delete renters' house alerts or their notices.")
    notice_checks(OLD_KINDS, OLD_LINK)
    op.execute("DROP TABLE house_alerts")
