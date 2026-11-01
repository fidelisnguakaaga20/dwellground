"""Separate owner photo consent and retained verifier quarantine.
Revision ID: 0027_visit_photo_quarantine
Revises: 0026_verifier_findings
"""

import sqlalchemy as sa
from alembic import op

revision = "0027_visit_photo_quarantine"
down_revision = "0026_verifier_findings"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""

CREATE TABLE visit_photo_consents (
        property_id UUID NOT NULL,
        version INTEGER NOT NULL,
        digest VARCHAR(64) NOT NULL,
        CONSTRAINT pk_visit_photo_consents PRIMARY KEY (property_id),
        CONSTRAINT ck_visit_photo_consents_version CHECK (version BETWEEN 1 AND 256),
        CONSTRAINT ck_visit_photo_consents_digest CHECK (digest ~ '^[0-9a-f]{64}$'),
        CONSTRAINT fk_visit_photo_consents_property_id_properties FOREIGN
KEY(property_id) REFERENCES properties (id) ON DELETE RESTRICT
)

""")
    op.execute("""

CREATE TABLE visit_photo_consent_events (
        id UUID NOT NULL,
        property_id UUID NOT NULL,
        version INTEGER NOT NULL,
        visit_version INTEGER NOT NULL,
        policy_version INTEGER NOT NULL,
        policy_digest VARCHAR(64) NOT NULL,
        owner_id UUID NOT NULL,
        verifier_id UUID NOT NULL,
        actor_id UUID NOT NULL,
        action VARCHAR(12) NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        previous_digest VARCHAR(64),
        digest VARCHAR(64) NOT NULL,
        CONSTRAINT pk_visit_photo_consent_events PRIMARY KEY (id),
        CONSTRAINT uq_visit_photo_consent_events_property_id UNIQUE (property_id,
version),
        CONSTRAINT fk_visit_photo_consent_events_property_id_field_visit_events FOREIGN
KEY(property_id, visit_version) REFERENCES field_visit_events (property_id, version) ON
DELETE RESTRICT,
        CONSTRAINT ck_visit_photo_consent_events_versions CHECK (version BETWEEN 1 AND
256 AND visit_version > 0),
        CONSTRAINT ck_visit_photo_consent_events_action CHECK (action IN
('permitted','withdrawn','cancelled')),
        CONSTRAINT ck_visit_photo_consent_events_actors CHECK (owner_id <> verifier_id
AND (action='cancelled' OR actor_id=owner_id)),
        CONSTRAINT ck_visit_photo_consent_events_link CHECK ((version=1 AND
previous_digest IS NULL) OR (version>1 AND previous_digest IS NOT NULL)),
        CONSTRAINT ck_visit_photo_consent_events_digests CHECK (digest ~
'^[0-9a-f]{64}$' AND policy_digest ~ '^[0-9a-f]{64}$' AND (previous_digest IS NULL OR
previous_digest ~ '^[0-9a-f]{64}$')),
        CONSTRAINT fk_visit_photo_consent_events_property_id_visit_photo_consents
FOREIGN KEY(property_id) REFERENCES visit_photo_consents (property_id) ON DELETE
RESTRICT,
        CONSTRAINT fk_visit_photo_consent_events_policy_version_evidence_p_9f36 FOREIGN
KEY(policy_version) REFERENCES evidence_policy_revisions (version) ON DELETE RESTRICT,
        CONSTRAINT fk_visit_photo_consent_events_owner_id_users FOREIGN KEY(owner_id)
REFERENCES users (id) ON DELETE RESTRICT,
        CONSTRAINT fk_visit_photo_consent_events_verifier_id_users FOREIGN
KEY(verifier_id) REFERENCES users (id) ON DELETE RESTRICT,
        CONSTRAINT fk_visit_photo_consent_events_actor_id_users FOREIGN KEY(actor_id)
REFERENCES users (id) ON DELETE RESTRICT
)

""")
    op.execute("""
CREATE INDEX ix_visit_photo_consent_events_property_id ON visit_photo_consent_events
(property_id)
""")
    op.execute("""

CREATE TABLE visit_photos (
        id UUID NOT NULL,
        property_id UUID NOT NULL,
        request_id UUID NOT NULL,
        consent_version INTEGER NOT NULL,
        source_digest VARCHAR(64) NOT NULL,
        byte_size INTEGER NOT NULL,
        document_format VARCHAR(4) NOT NULL,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        content_digest VARCHAR(64) NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        state VARCHAR(12) NOT NULL,
        version INTEGER NOT NULL,
        withdrawn_at TIMESTAMP WITH TIME ZONE,
        CONSTRAINT pk_visit_photos PRIMARY KEY (id),
        CONSTRAINT uq_visit_photos_property_id UNIQUE (property_id, request_id),
        CONSTRAINT fk_visit_photos_property_id_visit_photo_consent_events FOREIGN
KEY(property_id, consent_version) REFERENCES visit_photo_consent_events (property_id,
version) ON DELETE RESTRICT,
        CONSTRAINT ck_visit_photos_versions CHECK (consent_version > 0 AND version IN
(1,2)),
        CONSTRAINT ck_visit_photos_state CHECK (state IN
('quarantined','removed','withdrawn')),
        CONSTRAINT ck_visit_photos_withdrawal CHECK ((state='quarantined' AND version=1
AND withdrawn_at IS NULL) OR (state<>'quarantined' AND version=2 AND withdrawn_at IS NOT
NULL AND withdrawn_at >= created_at)),
        CONSTRAINT ck_visit_photos_bounds CHECK (byte_size BETWEEN 1 AND 10485760 AND
width BETWEEN 1 AND 12000 AND height BETWEEN 1 AND 12000 AND width::bigint * height <=
24000000),
        CONSTRAINT ck_visit_photos_format CHECK (document_format IN
('JPEG','PNG','WEBP')),
        CONSTRAINT ck_visit_photos_digests CHECK (content_digest ~ '^[0-9a-f]{64}$' AND
source_digest ~ '^[0-9a-f]{64}$'),
        CONSTRAINT fk_visit_photos_property_id_properties FOREIGN KEY(property_id)
REFERENCES properties (id) ON DELETE RESTRICT
)

""")
    op.execute("""
CREATE INDEX ix_visit_photos_property_id ON visit_photos (property_id)
""")
    op.execute("""

CREATE TABLE visit_photo_events (
        id UUID NOT NULL,
        photo_id UUID NOT NULL,
        version INTEGER NOT NULL,
        actor_id UUID NOT NULL,
        action VARCHAR(10) NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        previous_digest VARCHAR(64),
        digest VARCHAR(64) NOT NULL,
        CONSTRAINT pk_visit_photo_events PRIMARY KEY (id),
        CONSTRAINT uq_visit_photo_events_photo_id UNIQUE (photo_id, version),
        CONSTRAINT ck_visit_photo_events_state CHECK (version IN (1,2) AND ((version=1
AND action='uploaded' AND previous_digest IS NULL) OR (version=2 AND action IN
('removed','withdrawn') AND previous_digest IS NOT NULL))),
        CONSTRAINT ck_visit_photo_events_digests CHECK (digest ~ '^[0-9a-f]{64}$' AND
(previous_digest IS NULL OR previous_digest ~ '^[0-9a-f]{64}$')),
        CONSTRAINT fk_visit_photo_events_photo_id_visit_photos FOREIGN KEY(photo_id)
REFERENCES visit_photos (id) ON DELETE RESTRICT,
        CONSTRAINT fk_visit_photo_events_actor_id_users FOREIGN KEY(actor_id) REFERENCES
users (id) ON DELETE RESTRICT
)

""")
    op.execute("""
CREATE INDEX ix_visit_photo_events_photo_id ON visit_photo_events (photo_id)
""")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM visit_photo_consents")):
        raise RuntimeError("Refusing to discard retained visit-photo history.")
    op.drop_table("visit_photo_events")
    op.drop_table("visit_photos")
    op.drop_table("visit_photo_consent_events")
    op.drop_table("visit_photo_consents")
