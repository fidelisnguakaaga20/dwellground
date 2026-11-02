"""Reporter assignments, correction requests and corroboration links.
Revision ID: 0032_area_corrections
Revises: 0031_area_observations
"""

import sqlalchemy as sa
from alembic import op

revision = "0032_area_corrections"
down_revision = "0031_area_observations"
branch_labels = None
depends_on = None

STATE_SHAPE = """(state = 'pending' AND version = 1
AND reviewer_id IS NULL AND decided_at IS NULL AND decision_reason IS NULL) OR (state =
'withdrawn' AND version = 2 AND reviewer_id IS NULL AND decided_at IS NULL AND
decision_reason IS NULL) OR (state = 'rejected' AND version = 2 AND reviewer_id IS NOT
NULL AND decided_at IS NOT NULL AND decision_reason IS NOT NULL) OR (state = 'approved'
AND version = 2 AND reviewer_id IS NOT NULL AND decided_at IS NOT NULL AND
decision_reason IS NULL) OR (state {final} AND version = 3 AND reviewer_id IS NOT
NULL AND decided_at IS NOT NULL AND decision_reason IS NULL)"""
ACTIONS = "'submitted','approved','rejected','withdrawn','replaced'"


def upgrade():
    op.execute("""
CREATE TABLE area_assignments (
    id UUID NOT NULL,
    node_id UUID NOT NULL,
    node_kind VARCHAR(24) NOT NULL,
    category VARCHAR(16) NOT NULL,
    assignee_id UUID NOT NULL,
    assigned_by_id UUID NOT NULL,
    replaces_id UUID,
    due_on DATE NOT NULL,
    state VARCHAR(12) NOT NULL,
    version INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    closed_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_area_assignments PRIMARY KEY (id),
CONSTRAINT fk_area_assignments_node_id_geography_nodes FOREIGN KEY(node_id, node_kind)
REFERENCES geography_nodes (id, kind) ON DELETE RESTRICT,
CONSTRAINT ck_area_assignments_selectable_area CHECK (node_kind IN ('neighborhood','locality')),
CONSTRAINT ck_area_assignments_category CHECK (category IN
('road_access','transport','amenities','water','electricity','drainage','commuting')),
CONSTRAINT ck_area_assignments_state_shape CHECK ((state = 'open' AND version = 1 AND
closed_at IS NULL) OR (state IN ('completed','cancelled') AND version = 2 AND
closed_at IS NOT NULL)),
CONSTRAINT ck_area_assignments_separate_people CHECK (assignee_id <> assigned_by_id),
CONSTRAINT fk_area_assignments_assignee_id_users FOREIGN KEY(assignee_id) REFERENCES
users (id) ON DELETE RESTRICT,
CONSTRAINT fk_area_assignments_assigned_by_id_users FOREIGN KEY(assigned_by_id) REFERENCES
users (id) ON DELETE RESTRICT,
CONSTRAINT fk_area_assignments_replaces_id_area_observations FOREIGN KEY(replaces_id)
REFERENCES area_observations (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_area_assignments_assignee_id ON area_assignments (assignee_id)
""")
    op.execute("""
CREATE INDEX ix_area_assignments_queue ON area_assignments (state, created_at)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_area_assignments_open_duty ON area_assignments
(assignee_id, node_id, category) WHERE state = 'open'
""")
    op.execute("""
CREATE UNIQUE INDEX uq_area_assignments_open_replacement ON area_assignments
(replaces_id) WHERE state = 'open'
""")
    op.execute("""
CREATE TABLE area_assignment_events (
    id UUID NOT NULL,
    assignment_id UUID NOT NULL,
    sequence INTEGER NOT NULL,
    action VARCHAR(12) NOT NULL,
    actor_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    digest VARCHAR(64) NOT NULL,
    CONSTRAINT pk_area_assignment_events PRIMARY KEY (id),
    CONSTRAINT uq_area_assignment_events_assignment_id UNIQUE (assignment_id, sequence),
    CONSTRAINT ck_area_assignment_events_sequence CHECK (sequence BETWEEN 1 AND 2),
CONSTRAINT ck_area_assignment_events_action CHECK (action IN
('assigned','completed','cancelled')),
    CONSTRAINT ck_area_assignment_events_digest CHECK (digest ~ '^[a-f0-9]{64}$'),
CONSTRAINT fk_area_assignment_events_assignment_id_area_assignments FOREIGN
KEY(assignment_id) REFERENCES area_assignments (id) ON DELETE RESTRICT,
CONSTRAINT fk_area_assignment_events_actor_id_users FOREIGN KEY(actor_id) REFERENCES
users (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_area_assignment_events_assignment_id ON area_assignment_events (assignment_id)
""")
    op.execute("""
CREATE TABLE area_corrections (
    id UUID NOT NULL,
    observation_id UUID NOT NULL,
    requester_id UUID NOT NULL,
    reason VARCHAR(24) NOT NULL,
    body TEXT NOT NULL,
    state VARCHAR(12) NOT NULL,
    version INTEGER NOT NULL,
    handled_by_id UUID,
    dismissal_reason VARCHAR(24),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_area_corrections PRIMARY KEY (id),
CONSTRAINT ck_area_corrections_reason CHECK (reason IN
('incorrect','outdated','wrong_place','personal_details','unsupported_claim')),
    CONSTRAINT ck_area_corrections_bounded_body CHECK (char_length(body) BETWEEN 20 AND 1000),
CONSTRAINT ck_area_corrections_state_shape CHECK ((state = 'pending' AND version = 1 AND
handled_by_id IS NULL AND dismissal_reason IS NULL) OR (state = 'under_review' AND
version = 2 AND handled_by_id IS NOT NULL AND dismissal_reason IS NULL) OR (state IN
('upheld','superseded') AND version IN (2,3) AND handled_by_id IS NOT NULL AND
dismissal_reason IS NULL) OR (state = 'dismissed' AND version IN (2,3) AND handled_by_id
IS NOT NULL AND dismissal_reason IS NOT NULL)),
CONSTRAINT ck_area_corrections_independent_handling CHECK (handled_by_id IS NULL OR
handled_by_id <> requester_id),
CONSTRAINT fk_area_corrections_observation_id_area_observations FOREIGN KEY(observation_id)
REFERENCES area_observations (id) ON DELETE RESTRICT,
CONSTRAINT fk_area_corrections_requester_id_users FOREIGN KEY(requester_id) REFERENCES
users (id) ON DELETE RESTRICT,
CONSTRAINT fk_area_corrections_handled_by_id_users FOREIGN KEY(handled_by_id) REFERENCES
users (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_area_corrections_observation_id ON area_corrections (observation_id)
""")
    op.execute("""
CREATE INDEX ix_area_corrections_queue ON area_corrections (state, created_at)
""")
    op.execute("""
CREATE INDEX ix_area_corrections_requester_id ON area_corrections (requester_id)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_area_corrections_live_request ON area_corrections
(requester_id, observation_id) WHERE state IN ('pending','under_review')
""")
    op.execute("""
CREATE TABLE area_correction_events (
    id UUID NOT NULL,
    correction_id UUID NOT NULL,
    sequence INTEGER NOT NULL,
    action VARCHAR(12) NOT NULL,
    actor_id UUID NOT NULL,
    reason VARCHAR(24),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    digest VARCHAR(64) NOT NULL,
    CONSTRAINT pk_area_correction_events PRIMARY KEY (id),
    CONSTRAINT uq_area_correction_events_correction_id UNIQUE (correction_id, sequence),
    CONSTRAINT ck_area_correction_events_sequence CHECK (sequence BETWEEN 1 AND 3),
CONSTRAINT ck_area_correction_events_action CHECK (action IN
('submitted','under_review','upheld','dismissed','superseded')),
    CONSTRAINT ck_area_correction_events_digest CHECK (digest ~ '^[a-f0-9]{64}$'),
CONSTRAINT fk_area_correction_events_correction_id_area_corrections FOREIGN KEY(correction_id)
REFERENCES area_corrections (id) ON DELETE RESTRICT,
CONSTRAINT fk_area_correction_events_actor_id_users FOREIGN KEY(actor_id) REFERENCES
users (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_area_correction_events_correction_id ON area_correction_events (correction_id)
""")
    op.execute("""
ALTER TABLE area_observations
ADD COLUMN corroborates_id UUID,
ADD COLUMN assignment_id UUID,
ADD CONSTRAINT fk_area_observations_corroborates_id_area_observations FOREIGN KEY(corroborates_id)
REFERENCES area_observations (id) ON DELETE RESTRICT,
ADD CONSTRAINT fk_area_observations_assignment_id_area_assignments FOREIGN KEY(assignment_id)
REFERENCES area_assignments (id) ON DELETE RESTRICT,
ADD CONSTRAINT ck_area_observations_corroboration CHECK (corroborates_id IS NULL OR
(corroborates_id <> id AND state IN ('approved','replaced','retracted')))
""")
    op.execute("""
CREATE INDEX ix_area_observations_corroborates_id ON area_observations (corroborates_id)
""")
    op.execute("""
CREATE UNIQUE INDEX uq_area_observations_live_assignment ON area_observations
(assignment_id) WHERE state IN ('pending','approved')
""")
    op.execute("ALTER TABLE area_observations DROP CONSTRAINT ck_area_observations_state_shape")
    final = "IN ('replaced','retracted')"
    op.execute(
        "ALTER TABLE area_observations ADD CONSTRAINT ck_area_observations_state_shape CHECK (("
        + STATE_SHAPE.format(final=final)
        + "))"
    )
    op.execute(
        "ALTER TABLE area_observation_events DROP CONSTRAINT ck_area_observation_events_action"
    )
    op.execute(
        "ALTER TABLE area_observation_events ADD CONSTRAINT ck_area_observation_events_action "
        f"CHECK (action IN ({ACTIONS},'retracted'))"
    )


def downgrade():
    bind = op.get_bind()
    retained = bind.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM area_assignments) "
            "OR EXISTS (SELECT 1 FROM area_corrections) "
            "OR EXISTS (SELECT 1 FROM area_observations WHERE state = 'retracted' "
            "OR corroborates_id IS NOT NULL OR assignment_id IS NOT NULL)"
        )
    ).scalar()
    if retained:
        raise RuntimeError("Refusing to delete retained area correction history.")
    op.execute(
        "ALTER TABLE area_observation_events DROP CONSTRAINT ck_area_observation_events_action"
    )
    op.execute(
        "ALTER TABLE area_observation_events ADD CONSTRAINT ck_area_observation_events_action "
        f"CHECK (action IN ({ACTIONS}))"
    )
    op.execute("ALTER TABLE area_observations DROP CONSTRAINT ck_area_observations_state_shape")
    op.execute(
        "ALTER TABLE area_observations ADD CONSTRAINT ck_area_observations_state_shape CHECK (("
        + STATE_SHAPE.format(final="= 'replaced'")
        + "))"
    )
    op.drop_index("uq_area_observations_live_assignment", table_name="area_observations")
    op.drop_index("ix_area_observations_corroborates_id", table_name="area_observations")
    op.drop_column("area_observations", "assignment_id")
    op.drop_column("area_observations", "corroborates_id")
    op.drop_table("area_correction_events")
    op.drop_table("area_corrections")
    op.drop_table("area_assignment_events")
    op.drop_table("area_assignments")
