"""Owner-published listings (SRS-A-003, decision 204).

Revision ID: 0048_owner_listings
Revises: 0047_google_sign_in

Owners list their own houses after an honesty declaration; staff can remove a listing.
Both new tables feed the public listing check, and so do reports now (a listing reported
by several people is hidden until staff look), so all three get the change-mark trigger.
"""

import sqlalchemy as sa
from alembic import op

revision = "0048_owner_listings"
down_revision = "0047_google_sign_in"
branch_labels = None
depends_on = None

MARKED = ("owner_listings", "owner_listing_events", "user_reports")


def upgrade():
    op.execute("""
CREATE TABLE owner_listings (
    property_id UUID NOT NULL,
    owner_id UUID NOT NULL,
    state VARCHAR(8) NOT NULL,
    version INTEGER NOT NULL,
    removed_reason VARCHAR(24),
    listed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_owner_listings PRIMARY KEY (property_id),
    CONSTRAINT fk_owner_listings_property_id_properties FOREIGN KEY(property_id)
        REFERENCES properties (id) ON DELETE RESTRICT,
    CONSTRAINT fk_owner_listings_owner_id_users FOREIGN KEY(owner_id)
        REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT ck_owner_listings_state CHECK (state IN ('listed', 'unlisted', 'removed')),
    CONSTRAINT ck_owner_listings_version CHECK (version BETWEEN 1 AND 1000),
    CONSTRAINT ck_owner_listings_removal CHECK (
        (state = 'removed' AND removed_reason IN
            ('report_under_review', 'evidence_concern', 'policy_breach')) OR
        (state <> 'removed' AND removed_reason IS NULL))
)
""")
    op.execute("""
CREATE TABLE owner_listing_events (
    id UUID NOT NULL,
    property_id UUID NOT NULL,
    version INTEGER NOT NULL,
    action VARCHAR(8) NOT NULL,
    actor_id UUID NOT NULL,
    declaration VARCHAR(32),
    reason VARCHAR(24),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_owner_listing_events PRIMARY KEY (id),
    CONSTRAINT uq_owner_listing_events_property_id UNIQUE (property_id, version),
    CONSTRAINT fk_owner_listing_events_property_id_owner_listings FOREIGN KEY(property_id)
        REFERENCES owner_listings (property_id) ON DELETE RESTRICT,
    CONSTRAINT fk_owner_listing_events_actor_id_users FOREIGN KEY(actor_id)
        REFERENCES users (id) ON DELETE RESTRICT,
    CONSTRAINT ck_owner_listing_events_version CHECK (version BETWEEN 1 AND 1000),
    CONSTRAINT ck_owner_listing_events_action CHECK (
        (action = 'listed' AND declaration = 'own_or_authorised_v1' AND reason IS NULL) OR
        (action IN ('unlisted', 'restored') AND declaration IS NULL AND reason IS NULL) OR
        (action = 'removed' AND declaration IS NULL AND reason IN
            ('report_under_review', 'evidence_concern', 'policy_breach')))
)
""")
    op.execute(
        "CREATE INDEX ix_owner_listing_events_property_id ON owner_listing_events (property_id)"
    )
    for table in MARKED:
        op.execute(
            f"CREATE TRIGGER public_listing_mark AFTER INSERT OR UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION public_listing_mark_row('property_id')"
        )


def downgrade():
    retained = (
        op.get_bind().execute(sa.text("SELECT EXISTS (SELECT 1 FROM owner_listings)")).scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete owners' listing history.")
    for table in MARKED:
        op.execute(f"DROP TRIGGER IF EXISTS public_listing_mark ON {table}")
    op.execute("DROP TABLE owner_listing_events")
    op.execute("DROP TABLE owner_listings")
