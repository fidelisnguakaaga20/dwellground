"""Scheduled file deletions and retired listings (F29 second delivery, step 2).
Revision ID: 0044_retention_records
Revises: 0043_privacy
"""

import sqlalchemy as sa
from alembic import op

revision = "0044_retention_records"
down_revision = "0043_privacy"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE media_erasures (
    path VARCHAR(80) NOT NULL,
    category VARCHAR(16) NOT NULL,
    byte_size INTEGER NOT NULL,
    content_digest VARCHAR(64) NOT NULL,
    erased_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_media_erasures PRIMARY KEY (path),
    CONSTRAINT ck_media_erasures_valid_path CHECK (
        path ~ '^(originals|evidence)/[a-f0-9]{32}[.]quarantine$' OR
        path ~ '^(derivatives|evidence_derivatives)/[a-f0-9]{32}[.]webp$'),
    CONSTRAINT ck_media_erasures_valid_category CHECK (
        category IN ('evidence', 'visit_photos', 'listing_photos')),
    CONSTRAINT ck_media_erasures_bounded_bytes CHECK (byte_size BETWEEN 0 AND 10485760),
    CONSTRAINT ck_media_erasures_valid_digest CHECK (content_digest ~ '^[a-f0-9]{64}$')
)
""")
    op.execute("""
CREATE TABLE property_retirements (
    property_id UUID NOT NULL,
    rule VARCHAR(12) NOT NULL,
    retired_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_property_retirements PRIMARY KEY (property_id),
    CONSTRAINT ck_property_retirements_valid_rule CHECK (
        rule IN ('drafts', 'rejected', 'listings')),
    CONSTRAINT fk_property_retirements_property_id_properties FOREIGN KEY(property_id)
        REFERENCES properties (id) ON DELETE RESTRICT
)
""")


def downgrade():
    retained = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM media_erasures) "
                "OR EXISTS (SELECT 1 FROM property_retirements)"
            )
        )
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete retained retention history.")
    op.drop_table("property_retirements")
    op.drop_table("media_erasures")
