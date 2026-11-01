"""Durable exact-source visit-photo scan attempts.
Revision ID: 0028_visit_photo_scans
Revises: 0027_visit_photo_quarantine
"""

import sqlalchemy as sa
from alembic import op

revision = "0028_visit_photo_scans"
down_revision = "0027_visit_photo_quarantine"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""

CREATE TABLE visit_photo_scan_jobs (
        photo_id UUID NOT NULL,
        photo_version INTEGER NOT NULL,
        source_digest VARCHAR(64) NOT NULL,
        status VARCHAR(16) NOT NULL,
        version INTEGER NOT NULL,
        attempts INTEGER NOT NULL,
        available_at TIMESTAMP WITH TIME ZONE NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
        lease_token UUID,
        lease_until TIMESTAMP WITH TIME ZONE,
        CONSTRAINT pk_visit_photo_scan_jobs PRIMARY KEY (photo_id),
        CONSTRAINT ck_visit_photo_scan_jobs_status CHECK (status IN
('pending','running','retry','blocked','failed','rejected','scanned','cancelled')),
        CONSTRAINT ck_visit_photo_scan_jobs_versions CHECK (photo_version > 0 AND
version > 0 AND attempts BETWEEN 0 AND 5),
        CONSTRAINT ck_visit_photo_scan_jobs_source CHECK (source_digest ~
'^[a-f0-9]{64}$'),
        CONSTRAINT ck_visit_photo_scan_jobs_lease CHECK ((status='running' AND
lease_token IS NOT NULL AND lease_until IS NOT NULL) OR (status<>'running' AND
lease_token IS NULL AND lease_until IS NULL)),
        CONSTRAINT fk_visit_photo_scan_jobs_photo_id_visit_photos FOREIGN KEY(photo_id)
REFERENCES visit_photos (id) ON DELETE RESTRICT
)

""")
    op.execute("""

CREATE TABLE visit_photo_scan_attempts (
        token UUID NOT NULL,
        photo_id UUID NOT NULL,
        photo_version INTEGER NOT NULL,
        source_digest VARCHAR(64) NOT NULL,
        number INTEGER NOT NULL,
        outcome VARCHAR(16) NOT NULL,
        started_at TIMESTAMP WITH TIME ZONE NOT NULL,
        finished_at TIMESTAMP WITH TIME ZONE,
        scanner_version VARCHAR(160),
        scanned_digest VARCHAR(64),
        error_code VARCHAR(32),
        authorized_until TIMESTAMP WITH TIME ZONE,
        receipt_digest VARCHAR(64),
        CONSTRAINT pk_visit_photo_scan_attempts PRIMARY KEY (token),
        CONSTRAINT uq_visit_photo_scan_attempts_photo_id UNIQUE (photo_id, number),
        CONSTRAINT ck_visit_photo_scan_attempts_versions CHECK (number BETWEEN 1 AND 5
AND photo_version > 0),
        CONSTRAINT ck_visit_photo_scan_attempts_source CHECK (source_digest ~
'^[a-f0-9]{64}$'),
        CONSTRAINT ck_visit_photo_scan_attempts_outcome CHECK (outcome IN
('running','retry','blocked','failed','rejected','scanned','cancelled','interrupted')),
        CONSTRAINT ck_visit_photo_scan_attempts_finish CHECK ((outcome='running' AND
finished_at IS NULL AND receipt_digest IS NULL) OR (outcome<>'running' AND finished_at
IS NOT NULL AND finished_at >= started_at AND receipt_digest IS NOT NULL AND
receipt_digest ~ '^[a-f0-9]{64}$')),
        CONSTRAINT ck_visit_photo_scan_attempts_receipt CHECK ((outcome='scanned' AND
scanner_version IS NOT NULL AND scanned_digest IS NOT NULL AND scanned_digest ~
'^[a-f0-9]{64}$' AND error_code IS NULL AND authorized_until IS NOT NULL AND finished_at
< authorized_until) OR (outcome<>'scanned' AND scanner_version IS NULL AND
scanned_digest IS NULL AND authorized_until IS NULL)),
        CONSTRAINT fk_visit_photo_scan_attempts_photo_id_visit_photo_scan_jobs FOREIGN
KEY(photo_id) REFERENCES visit_photo_scan_jobs (photo_id) ON DELETE RESTRICT
)

""")
    op.execute("""
CREATE INDEX ix_visit_photo_scan_attempts_photo_id ON visit_photo_scan_attempts
(photo_id)
""")
    op.execute("""
INSERT INTO visit_photo_scan_jobs
    (photo_id, photo_version, source_digest, status, version, attempts, available_at, updated_at)
SELECT id, version, source_digest,
    CASE WHEN state='quarantined' THEN 'pending' ELSE 'cancelled' END,
    1, 0, created_at, COALESCE(withdrawn_at, created_at)
FROM visit_photos
""")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM visit_photo_scan_attempts")):
        raise RuntimeError("Refusing to discard retained visit-photo scan attempts.")
    op.drop_table("visit_photo_scan_attempts")
    op.drop_table("visit_photo_scan_jobs")
