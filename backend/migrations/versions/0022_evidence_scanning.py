"""Durable private document scan jobs and retained attempt receipts.

Revision ID: 0022_evidence_scanning
Revises: 0021_evidence_quarantine
"""

import sqlalchemy as sa
from alembic import op

revision = "0022_evidence_scanning"
down_revision = "0021_evidence_quarantine"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE evidence_scan_jobs (
	document_id UUID NOT NULL,
	document_version INTEGER NOT NULL,
	status VARCHAR(16) DEFAULT 'pending' NOT NULL,
	version INTEGER DEFAULT '1' NOT NULL,
	attempts INTEGER DEFAULT '0' NOT NULL,
	available_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	lease_token UUID,
	lease_until TIMESTAMP WITH TIME ZONE,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	CONSTRAINT pk_evidence_scan_jobs PRIMARY KEY (document_id),
        CONSTRAINT ck_evidence_scan_jobs_valid_status CHECK (status IN
('pending','running','retry','blocked','failed','rejected','scanned','cancelled')),
        CONSTRAINT ck_evidence_scan_jobs_bounded_versions CHECK (version > 0 AND
document_version > 0 AND attempts BETWEEN 0 AND 5),
        CONSTRAINT ck_evidence_scan_jobs_paired_lease CHECK ((status = 'running' AND lease_token
IS NOT NULL AND lease_until IS NOT NULL) OR (status <> 'running' AND lease_token IS NULL AND
lease_until IS NULL)),
        CONSTRAINT fk_evidence_scan_jobs_document_id_evidence_documents FOREIGN KEY(document_id)
REFERENCES evidence_documents (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE TABLE evidence_scan_attempts (
	token UUID NOT NULL,
	document_id UUID NOT NULL,
	number INTEGER NOT NULL,
	outcome VARCHAR(16) DEFAULT 'running' NOT NULL,
	started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	finished_at TIMESTAMP WITH TIME ZONE,
	scanner_version VARCHAR(160),
	scanned_digest VARCHAR(64),
	error_code VARCHAR(32),
	CONSTRAINT pk_evidence_scan_attempts PRIMARY KEY (token),
	CONSTRAINT uq_evidence_scan_attempt_number UNIQUE (document_id, number),
	CONSTRAINT ck_evidence_scan_attempts_bounded_number CHECK (number BETWEEN 1 AND 5),
        CONSTRAINT ck_evidence_scan_attempts_valid_outcome CHECK (outcome IN
('running','retry','blocked','failed','rejected','scanned','cancelled','interrupted')),
        CONSTRAINT ck_evidence_scan_attempts_paired_finish CHECK ((outcome = 'running' AND
finished_at IS NULL) OR (outcome <> 'running' AND finished_at IS NOT NULL AND finished_at >=
started_at)),
        CONSTRAINT ck_evidence_scan_attempts_paired_receipt CHECK ((outcome = 'scanned' AND
scanner_version IS NOT NULL AND scanned_digest IS NOT NULL AND scanned_digest ~ '^[a-f0-9]{64}$'
AND error_code IS NULL) OR (outcome <> 'scanned' AND scanner_version IS NULL AND scanned_digest
IS NULL)),
        CONSTRAINT fk_evidence_scan_attempts_document_id_evidence_scan_jobs FOREIGN
KEY(document_id) REFERENCES evidence_scan_jobs (document_id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_evidence_scan_attempts_document_id ON evidence_scan_attempts (document_id)
""")
    op.execute("""
INSERT INTO evidence_scan_jobs (document_id, document_version, status)
SELECT id, version, CASE WHEN state = 'quarantined' THEN 'pending' ELSE 'cancelled' END
FROM evidence_documents
""")


def downgrade():
    connection = op.get_bind()
    if connection.scalar(sa.text("SELECT count(*) FROM evidence_scan_jobs")):
        raise RuntimeError("Refusing to discard retained document history or scan receipts.")
    op.drop_table("evidence_scan_attempts")
    op.drop_table("evidence_scan_jobs")
