"""Tenant enquiries, immutable messages and logged contact reveals.
Revision ID: 0038_enquiries
Revises: 0037_saved_listings
"""

import sqlalchemy as sa
from alembic import op

revision = "0038_enquiries"
down_revision = "0037_saved_listings"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE listing_enquiries (
    id UUID NOT NULL,
    property_id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    owner_id UUID NOT NULL,
    request_id UUID NOT NULL,
    state VARCHAR(6) NOT NULL,
    closed_by VARCHAR(6),
    version INTEGER NOT NULL,
    message_count INTEGER NOT NULL,
    tenant_read_count INTEGER NOT NULL,
    owner_read_count INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_listing_enquiries PRIMARY KEY (id),
    CONSTRAINT uq_listing_enquiries_tenant_id UNIQUE (tenant_id, request_id),
    CONSTRAINT ck_listing_enquiries_participants CHECK (tenant_id <> owner_id),
    CONSTRAINT ck_listing_enquiries_state CHECK ((state = 'open' AND closed_by IS NULL) OR
(state = 'closed' AND closed_by IN ('tenant','owner'))),
    CONSTRAINT ck_listing_enquiries_counts CHECK (version BETWEEN 1 AND 1000 AND message_count
BETWEEN 1 AND 50 AND tenant_read_count BETWEEN 0 AND message_count AND owner_read_count BETWEEN 0
AND message_count),
    CONSTRAINT fk_listing_enquiries_property_id_properties FOREIGN KEY(property_id) REFERENCES
properties (id) ON DELETE RESTRICT,
    CONSTRAINT fk_listing_enquiries_tenant_id_users FOREIGN KEY(tenant_id) REFERENCES users (id)
ON DELETE RESTRICT,
    CONSTRAINT fk_listing_enquiries_owner_id_users FOREIGN KEY(owner_id) REFERENCES users (id)
ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE UNIQUE INDEX ix_listing_enquiries_one_open ON listing_enquiries (tenant_id, property_id)
WHERE state = 'open'
""")
    op.execute("""
CREATE INDEX ix_listing_enquiries_owner_id ON listing_enquiries (owner_id)
""")
    op.execute("""
CREATE INDEX ix_listing_enquiries_property_id ON listing_enquiries (property_id)
""")
    op.execute("""
CREATE TABLE enquiry_messages (
    id UUID NOT NULL,
    enquiry_id UUID NOT NULL,
    sequence INTEGER NOT NULL,
    author VARCHAR(6) NOT NULL,
    request_id UUID NOT NULL,
    body VARCHAR(1000) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_enquiry_messages PRIMARY KEY (id),
    CONSTRAINT uq_enquiry_messages_sequence UNIQUE (enquiry_id, sequence),
    CONSTRAINT uq_enquiry_messages_request UNIQUE (enquiry_id, request_id),
    CONSTRAINT ck_enquiry_messages_sequence CHECK (sequence BETWEEN 1 AND 50),
    CONSTRAINT ck_enquiry_messages_author CHECK (author IN ('tenant','owner')),
    CONSTRAINT ck_enquiry_messages_body CHECK (char_length(body) BETWEEN 2 AND 1000),
    CONSTRAINT fk_enquiry_messages_enquiry_id_listing_enquiries FOREIGN KEY(enquiry_id)
REFERENCES listing_enquiries (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE TABLE contact_reveals (
    id UUID NOT NULL,
    property_id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    owner_id UUID NOT NULL,
    channel VARCHAR(8) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_contact_reveals PRIMARY KEY (id),
    CONSTRAINT ck_contact_reveals_channel CHECK (channel IN ('phone','whatsapp')),
    CONSTRAINT ck_contact_reveals_participants CHECK (tenant_id <> owner_id),
    CONSTRAINT fk_contact_reveals_property_id_properties FOREIGN KEY(property_id) REFERENCES
properties (id) ON DELETE RESTRICT,
    CONSTRAINT fk_contact_reveals_tenant_id_users FOREIGN KEY(tenant_id) REFERENCES users (id)
ON DELETE RESTRICT,
    CONSTRAINT fk_contact_reveals_owner_id_users FOREIGN KEY(owner_id) REFERENCES users (id) ON
DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_contact_reveals_owner_id ON contact_reveals (owner_id)
""")
    op.execute("""
CREATE INDEX ix_contact_reveals_property_id ON contact_reveals (property_id)
""")
    op.execute("""
CREATE INDEX ix_contact_reveals_tenant_time ON contact_reveals (tenant_id, created_at)
""")


def downgrade():
    retained = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM listing_enquiries) "
                "OR EXISTS (SELECT 1 FROM contact_reveals)"
            )
        )
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete retained enquiries or contact reveal history.")
    op.execute("DROP TABLE contact_reveals")
    op.execute("DROP TABLE enquiry_messages")
    op.execute("DROP TABLE listing_enquiries")
