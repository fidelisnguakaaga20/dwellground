"""Tenant viewing requests, retained history and logged address releases.
Revision ID: 0039_viewings
Revises: 0038_enquiries
"""

import sqlalchemy as sa
from alembic import op

revision = "0039_viewings"
down_revision = "0038_enquiries"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE viewings (
    id UUID NOT NULL,
    property_id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    owner_id UUID NOT NULL,
    request_id UUID NOT NULL,
    state VARCHAR(9) NOT NULL,
    starts_at TIMESTAMP WITH TIME ZONE NOT NULL,
    proposed_by VARCHAR(6) NOT NULL,
    closed_by VARCHAR(6),
    version INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_viewings PRIMARY KEY (id),
    CONSTRAINT uq_viewings_tenant_id UNIQUE (tenant_id, request_id),
    CONSTRAINT ck_viewings_participants CHECK (tenant_id <> owner_id),
    CONSTRAINT ck_viewings_state CHECK (state IN ('requested', 'proposed', 'confirmed',
        'declined', 'cancelled', 'completed', 'no_show')),
    CONSTRAINT ck_viewings_proposed_by CHECK (proposed_by IN ('tenant','owner')),
    CONSTRAINT ck_viewings_closed_by CHECK ((state IN ('requested','proposed','confirmed') AND
        closed_by IS NULL) OR (state NOT IN ('requested','proposed','confirmed') AND closed_by IN
        ('tenant','owner'))),
    CONSTRAINT ck_viewings_requested CHECK (state <> 'requested' OR proposed_by = 'tenant'),
    CONSTRAINT ck_viewings_version CHECK (version BETWEEN 1 AND 200),
    CONSTRAINT fk_viewings_property_id_properties FOREIGN KEY(property_id) REFERENCES properties
        (id) ON DELETE RESTRICT,
    CONSTRAINT fk_viewings_tenant_id_users FOREIGN KEY(tenant_id) REFERENCES users (id) ON
        DELETE RESTRICT,
    CONSTRAINT fk_viewings_owner_id_users FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE
        RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_viewings_owner_id ON viewings (owner_id)
""")
    op.execute("""
CREATE INDEX ix_viewings_property_id ON viewings (property_id)
""")
    op.execute("""
CREATE INDEX ix_viewings_tenant_time ON viewings (tenant_id, created_at)
""")
    op.execute("""
CREATE TABLE viewing_events (
    id UUID NOT NULL,
    viewing_id UUID NOT NULL,
    sequence INTEGER NOT NULL,
    actor VARCHAR(6) NOT NULL,
    action VARCHAR(12) NOT NULL,
    starts_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_viewing_events PRIMARY KEY (id),
    CONSTRAINT uq_viewing_events_sequence UNIQUE (viewing_id, sequence),
    CONSTRAINT ck_viewing_events_sequence CHECK (sequence BETWEEN 1 AND 200),
    CONSTRAINT ck_viewing_events_actor CHECK (actor IN ('tenant','owner')),
    CONSTRAINT ck_viewing_events_action CHECK (action IN ('request', 'propose', 'confirm',
        'decline', 'cancel', 'attended', 'not_attended')),
    CONSTRAINT fk_viewing_events_viewing_id_viewings FOREIGN KEY(viewing_id) REFERENCES viewings
        (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE TABLE viewing_address_reveals (
    id UUID NOT NULL,
    viewing_id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_viewing_address_reveals PRIMARY KEY (id),
    CONSTRAINT fk_viewing_address_reveals_viewing_id_viewings FOREIGN KEY(viewing_id) REFERENCES
        viewings (id) ON DELETE RESTRICT,
    CONSTRAINT fk_viewing_address_reveals_tenant_id_users FOREIGN KEY(tenant_id) REFERENCES
        users (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_viewing_address_reveals_viewing ON viewing_address_reveals (viewing_id, created_at)
""")


def downgrade():
    retained = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM viewings) "
                "OR EXISTS (SELECT 1 FROM viewing_address_reveals)"
            )
        )
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete retained viewings or address release history.")
    op.execute("DROP TABLE viewing_address_reveals")
    op.execute("DROP TABLE viewing_events")
    op.execute("DROP TABLE viewings")
