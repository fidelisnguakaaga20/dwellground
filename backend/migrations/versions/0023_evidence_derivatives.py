"""Private document raster generations and retained pages.
Revision ID: 0023_evidence_derivatives
Revises: 0022_evidence_scanning
"""

import sqlalchemy as sa
from alembic import op

revision = "0023_evidence_derivatives"
down_revision = "0022_evidence_scanning"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE evidence_render_jobs (
        document_id UUID NOT NULL,
        source_scan_token UUID NOT NULL,
        document_version INTEGER NOT NULL,
        status VARCHAR(16) DEFAULT 'pending' NOT NULL,
        version INTEGER DEFAULT '1' NOT NULL,
        attempts INTEGER DEFAULT '0' NOT NULL,
        available_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        lease_token UUID,
        lease_until TIMESTAMP WITH TIME ZONE,
        ready_token UUID,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        CONSTRAINT pk_evidence_render_jobs PRIMARY KEY (document_id),
        CONSTRAINT ck_evidence_render_jobs_valid_status CHECK (status IN
('pending','running','retry','failed','ready','cancelled')),
        CONSTRAINT ck_evidence_render_jobs_bounded_versions CHECK (version > 0 AND
document_version > 0 AND attempts BETWEEN 0 AND 3),
        CONSTRAINT ck_evidence_render_jobs_paired_lease CHECK ((status = 'running' AND
lease_token IS NOT NULL AND lease_until IS NOT NULL) OR (status <> 'running' AND lease_token
IS NULL AND lease_until IS NULL)),
        CONSTRAINT ck_evidence_render_jobs_paired_ready CHECK ((status = 'ready' AND
ready_token IS NOT NULL) OR (status <> 'ready' AND ready_token IS NULL)),
        CONSTRAINT fk_evidence_render_jobs_document_id_evidence_documents FOREIGN
KEY(document_id) REFERENCES evidence_documents (id) ON DELETE RESTRICT,
        CONSTRAINT fk_evidence_render_jobs_source_scan_token_evidence_scan_ad1a FOREIGN
KEY(source_scan_token) REFERENCES evidence_scan_attempts (token) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE TABLE evidence_render_attempts (
        token UUID NOT NULL,
        document_id UUID NOT NULL,
        number INTEGER NOT NULL,
        outcome VARCHAR(16) DEFAULT 'running' NOT NULL,
        started_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        finished_at TIMESTAMP WITH TIME ZONE,
        page_count INTEGER,
        total_bytes INTEGER,
        renderer VARCHAR(80),
        error_code VARCHAR(32),
        CONSTRAINT pk_evidence_render_attempts PRIMARY KEY (token),
        CONSTRAINT uq_evidence_render_attempt_number UNIQUE (document_id, number),
        CONSTRAINT ck_evidence_render_attempts_bounded_number CHECK (number BETWEEN 1 AND 3),
        CONSTRAINT ck_evidence_render_attempts_valid_outcome CHECK (outcome IN
('running','retry','failed','ready','cancelled','interrupted')),
        CONSTRAINT ck_evidence_render_attempts_paired_finish CHECK ((outcome = 'running' AND
finished_at IS NULL) OR (outcome <> 'running' AND finished_at IS NOT NULL AND finished_at >=
started_at)),
        CONSTRAINT ck_evidence_render_attempts_paired_result CHECK ((outcome = 'ready' AND
page_count IS NOT NULL AND page_count BETWEEN 1 AND 20 AND total_bytes IS NOT NULL AND
total_bytes BETWEEN 1 AND 8388608 AND renderer IS NOT NULL AND error_code IS NULL) OR (outcome
<> 'ready' AND page_count IS NULL AND total_bytes IS NULL AND renderer IS NULL)),
        CONSTRAINT fk_evidence_render_attempts_document_id_evidence_render_jobs FOREIGN
KEY(document_id) REFERENCES evidence_render_jobs (document_id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_evidence_render_attempts_document_id ON evidence_render_attempts (document_id)
""")
    op.execute("""
CREATE TABLE evidence_derivative_pages (
        id UUID NOT NULL,
        generation_token UUID NOT NULL,
        ordinal INTEGER NOT NULL,
        byte_size INTEGER NOT NULL,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        content_digest VARCHAR(64) NOT NULL,
        CONSTRAINT pk_evidence_derivative_pages PRIMARY KEY (id),
        CONSTRAINT uq_evidence_derivative_ordinal UNIQUE (generation_token, ordinal),
        CONSTRAINT ck_evidence_derivative_pages_bounded_page CHECK (ordinal BETWEEN 1 AND 20
AND byte_size BETWEEN 1 AND 2097152),
        CONSTRAINT ck_evidence_derivative_pages_bounded_dimensions CHECK (width BETWEEN 1 AND
1600 AND height BETWEEN 1 AND 1600),
        CONSTRAINT ck_evidence_derivative_pages_valid_digest CHECK (content_digest ~
'^[a-f0-9]{64}$'),
        CONSTRAINT fk_evidence_derivative_pages_generation_token_evidence__a0cf FOREIGN
KEY(generation_token) REFERENCES evidence_render_attempts (token) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_evidence_derivative_pages_generation_token ON evidence_derivative_pages
(generation_token)
""")
    op.execute("""
INSERT INTO evidence_render_jobs (document_id,document_version,source_scan_token)
SELECT d.id,d.version,a.token FROM evidence_documents d
JOIN evidence_scan_jobs j ON j.document_id=d.id
JOIN evidence_scan_attempts a ON a.document_id=d.id AND a.number=j.attempts
WHERE d.state='quarantined' AND j.status='scanned' AND a.outcome='scanned'
AND a.scanned_digest=d.content_digest AND j.document_version=d.version
""")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM evidence_render_jobs")):
        raise RuntimeError("Refusing to discard retained document history or raster generations.")
    op.drop_table("evidence_derivative_pages")
    op.drop_table("evidence_render_attempts")
    op.drop_table("evidence_render_jobs")
