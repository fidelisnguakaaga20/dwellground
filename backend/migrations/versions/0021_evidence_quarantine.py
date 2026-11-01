"""Private unscanned evidence originals and retained selection history.

Revision ID: 0021_evidence_quarantine
Revises: 0020_evidence_policy
"""

import sqlalchemy as sa
from alembic import op

revision = "0021_evidence_quarantine"
down_revision = "0020_evidence_policy"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE evidence_documents (
id UUID NOT NULL,
property_id UUID NOT NULL,
request_id UUID NOT NULL,
purpose VARCHAR(24) NOT NULL,
policy_version INTEGER NOT NULL,
context_digest VARCHAR(64) NOT NULL,
state VARCHAR(16) DEFAULT 'quarantined' NOT NULL,
version INTEGER DEFAULT '1' NOT NULL,
byte_size INTEGER NOT NULL,
document_format VARCHAR(4) NOT NULL,
width INTEGER,
height INTEGER,
pages INTEGER,
content_digest VARCHAR(64) NOT NULL,
created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
withdrawn_at TIMESTAMP WITH TIME ZONE,
CONSTRAINT pk_evidence_documents PRIMARY KEY (id),
CONSTRAINT uq_evidence_property_request UNIQUE (property_id, request_id),
CONSTRAINT ck_evidence_documents_valid_purpose CHECK (purpose IN
('identity','letting_authority')),
CONSTRAINT ck_evidence_documents_valid_state CHECK (state IN
('quarantined','removed','withdrawn')),
CONSTRAINT ck_evidence_documents_bounded_bytes CHECK (version > 0 AND byte_size BETWEEN 1 AND
10485760),
CONSTRAINT ck_evidence_documents_valid_digests CHECK (content_digest ~ '^[a-f0-9]{64}$' AND
context_digest ~ '^[a-f0-9]{64}$'),
CONSTRAINT ck_evidence_documents_bounded_format CHECK ((document_format = 'PDF' AND pages IS
NOT NULL AND pages BETWEEN 1 AND 20 AND width IS NULL AND height IS NULL) OR (document_format
IN ('JPEG','PNG','WEBP') AND pages IS NULL AND width IS NOT NULL AND height IS NOT NULL AND
width BETWEEN 1 AND 12000 AND height BETWEEN 1 AND 12000 AND width::bigint * height::bigint <=
24000000)),
CONSTRAINT ck_evidence_documents_paired_withdrawal CHECK ((state = 'quarantined' AND
withdrawn_at IS NULL) OR (state IN ('removed','withdrawn') AND withdrawn_at IS NOT NULL)),
CONSTRAINT fk_evidence_documents_property_id_properties FOREIGN KEY(property_id) REFERENCES
properties (id) ON DELETE RESTRICT,
CONSTRAINT fk_evidence_documents_policy_version_evidence_policy_revisions FOREIGN
KEY(policy_version) REFERENCES evidence_policy_revisions (version) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_evidence_documents_property_id ON evidence_documents (property_id)
""")
    op.execute("""
CREATE TABLE evidence_events (
id UUID NOT NULL,
document_id UUID NOT NULL,
actor_user_id UUID NOT NULL,
version INTEGER NOT NULL,
action VARCHAR(16) NOT NULL,
created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
CONSTRAINT pk_evidence_events PRIMARY KEY (id),
CONSTRAINT uq_evidence_event_version UNIQUE (document_id, version),
CONSTRAINT ck_evidence_events_positive_version CHECK (version > 0),
CONSTRAINT ck_evidence_events_valid_action CHECK (action IN
('uploaded','removed','withdrawn')),
CONSTRAINT fk_evidence_events_document_id_evidence_documents FOREIGN KEY(document_id)
REFERENCES evidence_documents (id) ON DELETE RESTRICT,
CONSTRAINT fk_evidence_events_actor_user_id_users FOREIGN KEY(actor_user_id) REFERENCES users
(id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_evidence_events_document_id ON evidence_events (document_id)
""")


def downgrade():
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM evidence_documents) "
            "OR EXISTS (SELECT 1 FROM evidence_events)"
        )
    ):
        raise RuntimeError("Refusing to discard retained document history.")
    op.drop_table("evidence_events")
    op.drop_table("evidence_documents")
