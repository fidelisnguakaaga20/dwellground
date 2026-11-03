"""Exact-version listing approval and suspension history.
Revision ID: 0036_publication
Revises: 0035_compensation
"""

import sqlalchemy as sa
from alembic import op

revision = "0036_publication"
down_revision = "0035_compensation"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE listing_publications (
    property_id UUID NOT NULL,
    version INTEGER NOT NULL,
    digest VARCHAR(64) NOT NULL,
    CONSTRAINT pk_listing_publications PRIMARY KEY (property_id),
CONSTRAINT ck_listing_publications_versions CHECK (version BETWEEN 1 AND 1000),
CONSTRAINT ck_listing_publications_digest CHECK (digest ~ '^[0-9a-f]{64}$'),
CONSTRAINT fk_listing_publications_property_id_properties FOREIGN KEY(property_id) REFERENCES
properties (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE TABLE listing_publication_events (
    id UUID NOT NULL,
    property_id UUID NOT NULL,
    version INTEGER NOT NULL,
    action VARCHAR(12) NOT NULL,
    suspend_reason VARCHAR(24),
    actor_id UUID NOT NULL,
    owner_id UUID NOT NULL,
    review_version INTEGER NOT NULL,
    context_digest VARCHAR(64) NOT NULL,
    property_version INTEGER NOT NULL,
    offer_id UUID NOT NULL,
    offer_version INTEGER NOT NULL,
    assignment_version INTEGER NOT NULL,
    identity_version INTEGER NOT NULL,
    authority_version INTEGER NOT NULL,
    photo_version INTEGER NOT NULL,
    visit_version INTEGER NOT NULL,
    photo_digest VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    previous_digest VARCHAR(64),
    digest VARCHAR(64) NOT NULL,
    CONSTRAINT pk_listing_publication_events PRIMARY KEY (id),
CONSTRAINT uq_listing_publication_events_property_id UNIQUE (property_id, version),
CONSTRAINT ck_listing_publication_events_versions CHECK (version BETWEEN 1 AND 1000 AND
review_version > 0 AND property_version > 0 AND offer_version > 0 AND assignment_version > 1 AND
identity_version > 0 AND authority_version > 0 AND photo_version > 0 AND visit_version > 0),
CONSTRAINT ck_listing_publication_events_action CHECK ((action = 'approved' AND suspend_reason IS
NULL) OR (action = 'suspended' AND suspend_reason IN
('report_under_review','evidence_concern','policy_breach'))),
CONSTRAINT ck_listing_publication_events_actors CHECK (actor_id <> owner_id),
CONSTRAINT ck_listing_publication_events_history_link CHECK ((version = 1 AND previous_digest IS
NULL) OR (version > 1 AND previous_digest ~ '^[0-9a-f]{64}$')),
CONSTRAINT ck_listing_publication_events_digests CHECK (digest ~ '^[0-9a-f]{64}$' AND
context_digest ~ '^[0-9a-f]{64}$' AND photo_digest ~ '^[0-9a-f]{64}$'),
CONSTRAINT fk_listing_publication_events_property_id_listing_publications FOREIGN KEY(property_id)
REFERENCES listing_publications (property_id) ON DELETE RESTRICT,
CONSTRAINT fk_listing_publication_events_actor_id_users FOREIGN KEY(actor_id) REFERENCES users
(id) ON DELETE RESTRICT,
CONSTRAINT fk_listing_publication_events_owner_id_users FOREIGN KEY(owner_id) REFERENCES users
(id) ON DELETE RESTRICT,
CONSTRAINT fk_listing_publication_events_offer_id_rental_offers FOREIGN KEY(offer_id) REFERENCES
rental_offers (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_listing_publication_events_property_id ON listing_publication_events (property_id)
""")


def downgrade():
    retained = (
        op.get_bind()
        .execute(sa.text("SELECT EXISTS (SELECT 1 FROM listing_publications)"))
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete retained publication history.")
    op.execute("DROP TABLE listing_publication_events")
    op.execute("DROP TABLE listing_publications")
