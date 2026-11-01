"""Reviewed written area observations and retained hash-linked history.
Revision ID: 0031_area_observations
Revises: 0030_visit_photo_access
"""

import sqlalchemy as sa
from alembic import op

revision = "0031_area_observations"
down_revision = "0030_visit_photo_access"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE area_observations (
    id UUID NOT NULL,
    node_id UUID NOT NULL,
    node_kind VARCHAR(24) NOT NULL,
    category VARCHAR(16) NOT NULL,
    source_type VARCHAR(24) NOT NULL,
    method VARCHAR(24) NOT NULL,
    scope VARCHAR(16) NOT NULL,
    body TEXT NOT NULL,
    observed_on DATE NOT NULL,
    review_due_on DATE NOT NULL,
    state VARCHAR(12) NOT NULL,
    version INTEGER NOT NULL,
    replaces_id UUID,
    submitter_id UUID NOT NULL,
    reviewer_id UUID,
    decision_reason VARCHAR(24),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    decided_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_area_observations PRIMARY KEY (id),
CONSTRAINT fk_area_observations_node_id_geography_nodes FOREIGN KEY(node_id, node_kind)
REFERENCES geography_nodes (id, kind) ON DELETE RESTRICT,
CONSTRAINT ck_area_observations_selectable_area CHECK (node_kind IN ('neighborhood','locality')),
CONSTRAINT ck_area_observations_category CHECK (category IN
('road_access','transport','amenities','water','electricity','drainage','commuting')),
CONSTRAINT ck_area_observations_source_type CHECK (source_type IN
('founder','reporter','landlord','resident','published_source')),
CONSTRAINT ck_area_observations_method CHECK (method IN
('site_visit','phone_call','document_review','journey_observation','published_source')),
CONSTRAINT ck_area_observations_scope CHECK (scope IN ('whole_area','part_of_area','main_road')),
    CONSTRAINT ck_area_observations_bounded_body CHECK (char_length(body) BETWEEN 20 AND 1000),
    CONSTRAINT ck_area_observations_review_deadline CHECK (review_due_on > observed_on),
CONSTRAINT ck_area_observations_state_shape CHECK ((state = 'pending' AND version = 1
AND reviewer_id IS NULL AND decided_at IS NULL AND decision_reason IS NULL) OR (state =
'withdrawn' AND version = 2 AND reviewer_id IS NULL AND decided_at IS NULL AND
decision_reason IS NULL) OR (state = 'rejected' AND version = 2 AND reviewer_id IS NOT
NULL AND decided_at IS NOT NULL AND decision_reason IS NOT NULL) OR (state = 'approved'
AND version = 2 AND reviewer_id IS NOT NULL AND decided_at IS NOT NULL AND
decision_reason IS NULL) OR (state = 'replaced' AND version = 3 AND reviewer_id IS NOT
NULL AND decided_at IS NOT NULL AND decision_reason IS NULL)),
CONSTRAINT ck_area_observations_independent_review CHECK (reviewer_id IS NULL OR
reviewer_id <> submitter_id),
CONSTRAINT ck_area_observations_distinct_replacement CHECK (replaces_id IS NULL OR
replaces_id <> id),
CONSTRAINT fk_area_observations_replaces_id_area_observations FOREIGN KEY(replaces_id)
REFERENCES area_observations (id) ON DELETE RESTRICT,
CONSTRAINT fk_area_observations_submitter_id_users FOREIGN KEY(submitter_id) REFERENCES
users (id) ON DELETE RESTRICT,
CONSTRAINT fk_area_observations_reviewer_id_users FOREIGN KEY(reviewer_id) REFERENCES
users (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_area_observations_public ON area_observations (node_id, state, category)
""")
    op.execute("""
CREATE INDEX ix_area_observations_queue ON area_observations (state, created_at)
""")
    op.execute("""
CREATE INDEX ix_area_observations_submitter_id ON area_observations (submitter_id)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_area_observations_live_replacement ON area_observations
(replaces_id) WHERE state IN ('pending','approved')
""")
    op.execute("""
CREATE TABLE area_observation_events (
    id UUID NOT NULL,
    observation_id UUID NOT NULL,
    sequence INTEGER NOT NULL,
    action VARCHAR(12) NOT NULL,
    actor_id UUID NOT NULL,
    reason VARCHAR(24),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    digest VARCHAR(64) NOT NULL,
    CONSTRAINT pk_area_observation_events PRIMARY KEY (id),
    CONSTRAINT uq_area_observation_events_observation_id UNIQUE (observation_id, sequence),
    CONSTRAINT ck_area_observation_events_sequence CHECK (sequence BETWEEN 1 AND 3),
CONSTRAINT ck_area_observation_events_action CHECK (action IN
('submitted','approved','rejected','withdrawn','replaced')),
    CONSTRAINT ck_area_observation_events_digest CHECK (digest ~ '^[a-f0-9]{64}$'),
CONSTRAINT fk_area_observation_events_observation_id_area_observations FOREIGN
KEY(observation_id) REFERENCES area_observations (id) ON DELETE RESTRICT,
CONSTRAINT fk_area_observation_events_actor_id_users FOREIGN KEY(actor_id) REFERENCES
users (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_area_observation_events_observation_id ON area_observation_events (observation_id)
""")


def downgrade():
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT EXISTS (SELECT 1 FROM area_observations)")).scalar():
        raise RuntimeError("Refusing to delete retained area observation history.")
    op.drop_table("area_observation_events")
    op.drop_table("area_observations")
