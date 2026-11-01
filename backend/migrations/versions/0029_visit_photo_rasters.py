"""Retained exact-receipt private visit-photo raster generations.
Revision ID: 0029_visit_photo_rasters
Revises: 0028_visit_photo_scans
"""

import sqlalchemy as sa
from alembic import op

revision = "0029_visit_photo_rasters"
down_revision = "0028_visit_photo_scans"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""

CREATE TABLE visit_photo_render_jobs (
        photo_id UUID NOT NULL,
        source_scan_token UUID NOT NULL,
        photo_version INTEGER NOT NULL,
        source_digest VARCHAR(64) NOT NULL,
        status VARCHAR(16) NOT NULL,
        version INTEGER NOT NULL,
        attempts INTEGER NOT NULL,
        available_at TIMESTAMP WITH TIME ZONE NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
        lease_token UUID,
        lease_until TIMESTAMP WITH TIME ZONE,
        ready_token UUID,
        CONSTRAINT pk_visit_photo_render_jobs PRIMARY KEY (photo_id),
        CONSTRAINT ck_visit_photo_render_jobs_status CHECK (status IN
('pending','running','retry','failed','ready','cancelled')),
        CONSTRAINT ck_visit_photo_render_jobs_versions CHECK (photo_version > 0 AND
version > 0 AND attempts BETWEEN 0 AND 3),
        CONSTRAINT ck_visit_photo_render_jobs_source CHECK (source_digest ~
'^[a-f0-9]{64}$'),
        CONSTRAINT ck_visit_photo_render_jobs_lease CHECK ((status='running' AND
lease_token IS NOT NULL AND lease_until IS NOT NULL) OR (status<>'running' AND
lease_token IS NULL AND lease_until IS NULL)),
        CONSTRAINT ck_visit_photo_render_jobs_ready CHECK ((status='ready' AND
ready_token IS NOT NULL) OR (status<>'ready' AND ready_token IS NULL)),
        CONSTRAINT fk_visit_photo_render_jobs_photo_id_visit_photos FOREIGN
KEY(photo_id) REFERENCES visit_photos (id) ON DELETE RESTRICT,
        CONSTRAINT fk_visit_photo_render_jobs_source_scan_token_visit_phot_1378 FOREIGN
KEY(source_scan_token) REFERENCES visit_photo_scan_attempts (token) ON DELETE RESTRICT
)

""")
    op.execute("""

CREATE TABLE visit_photo_render_attempts (
        token UUID NOT NULL,
        photo_id UUID NOT NULL,
        source_scan_token UUID NOT NULL,
        photo_version INTEGER NOT NULL,
        source_digest VARCHAR(64) NOT NULL,
        number INTEGER NOT NULL,
        outcome VARCHAR(16) NOT NULL,
        started_at TIMESTAMP WITH TIME ZONE NOT NULL,
        finished_at TIMESTAMP WITH TIME ZONE,
        renderer VARCHAR(80),
        total_bytes INTEGER,
        authorized_until TIMESTAMP WITH TIME ZONE,
        error_code VARCHAR(32),
        receipt_digest VARCHAR(64),
        CONSTRAINT pk_visit_photo_render_attempts PRIMARY KEY (token),
        CONSTRAINT uq_visit_photo_render_attempts_photo_id UNIQUE (photo_id, number),
        CONSTRAINT ck_visit_photo_render_attempts_versions CHECK (number BETWEEN 1 AND 3
AND photo_version > 0),
        CONSTRAINT ck_visit_photo_render_attempts_source CHECK (source_digest ~
'^[a-f0-9]{64}$'),
        CONSTRAINT ck_visit_photo_render_attempts_outcome CHECK (outcome IN
('running','retry','failed','ready','cancelled','interrupted')),
        CONSTRAINT ck_visit_photo_render_attempts_finish CHECK ((outcome='running' AND
finished_at IS NULL AND receipt_digest IS NULL) OR (outcome<>'running' AND finished_at
IS NOT NULL AND finished_at >= started_at AND receipt_digest IS NOT NULL AND
receipt_digest ~ '^[a-f0-9]{64}$')),
        CONSTRAINT ck_visit_photo_render_attempts_result CHECK ((outcome='ready' AND
renderer IS NOT NULL AND total_bytes BETWEEN 1 AND 2097152 AND total_bytes IS NOT NULL
AND authorized_until IS NOT NULL AND finished_at < authorized_until AND error_code IS
NULL) OR (outcome<>'ready' AND renderer IS NULL AND total_bytes IS NULL AND
authorized_until IS NULL)),
        CONSTRAINT fk_visit_photo_render_attempts_photo_id_visit_photo_render_jobs
FOREIGN KEY(photo_id) REFERENCES visit_photo_render_jobs (photo_id) ON DELETE RESTRICT,
        CONSTRAINT fk_visit_photo_render_attempts_source_scan_token_visit__12e2 FOREIGN
KEY(source_scan_token) REFERENCES visit_photo_scan_attempts (token) ON DELETE RESTRICT
)

""")
    op.execute("""
CREATE INDEX ix_visit_photo_render_attempts_photo_id ON visit_photo_render_attempts
(photo_id)
""")
    op.execute("""

CREATE TABLE visit_photo_derivatives (
        id UUID NOT NULL,
        generation_token UUID NOT NULL,
        ordinal INTEGER NOT NULL,
        byte_size INTEGER NOT NULL,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        content_digest VARCHAR(64) NOT NULL,
        CONSTRAINT pk_visit_photo_derivatives PRIMARY KEY (id),
        CONSTRAINT uq_visit_photo_derivatives_generation_token UNIQUE
(generation_token),
        CONSTRAINT ck_visit_photo_derivatives_bounds CHECK (ordinal = 1 AND byte_size
BETWEEN 1 AND 2097152),
        CONSTRAINT ck_visit_photo_derivatives_dimensions CHECK (width BETWEEN 1 AND 1600
AND height BETWEEN 1 AND 1600),
        CONSTRAINT ck_visit_photo_derivatives_digest CHECK (content_digest ~
'^[a-f0-9]{64}$'),
        CONSTRAINT fk_visit_photo_derivatives_generation_token_visit_photo_5a59 FOREIGN
KEY(generation_token) REFERENCES visit_photo_render_attempts (token) ON DELETE RESTRICT
)

""")
    op.execute("""
CREATE INDEX ix_visit_photo_derivatives_generation_token ON visit_photo_derivatives
(generation_token)
""")
    op.execute("""
INSERT INTO visit_photo_render_jobs
 (photo_id, source_scan_token, photo_version, source_digest, status, version, attempts,
  available_at, updated_at)
SELECT p.id, a.token, j.photo_version, p.source_digest,
 CASE WHEN p.state='quarantined' AND p.version=j.photo_version AND j.status='scanned'
 THEN 'pending' ELSE 'cancelled' END, 1, 0,
 a.finished_at, a.finished_at
FROM visit_photos p JOIN visit_photo_scan_jobs j ON j.photo_id=p.id
JOIN visit_photo_scan_attempts a ON a.photo_id=p.id AND a.number=j.attempts
WHERE a.outcome='scanned' AND a.scanned_digest=p.content_digest
""")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM visit_photo_render_attempts")):
        raise RuntimeError("Refusing to discard retained visit-photo raster attempts.")
    op.drop_table("visit_photo_derivatives")
    op.drop_table("visit_photo_render_attempts")
    op.drop_table("visit_photo_render_jobs")
