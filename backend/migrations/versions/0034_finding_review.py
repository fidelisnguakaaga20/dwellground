"""Independent administrator review results for verifier findings.
Revision ID: 0034_finding_review
Revises: 0033_visit_findings
"""

import sqlalchemy as sa
from alembic import op

revision = "0034_finding_review"
down_revision = "0033_visit_findings"
branch_labels = None
depends_on = None

TABLE = "verification_finding_events"
EVIDENCE_KEY = "fk_verification_finding_events_review_grant_id_evidence_95af"
VISIT_KEY = "fk_verification_finding_events_review_visit_grant_id_vi_ab61"
ACTION = "ck_verification_finding_events_action"
ACTORS = "ck_verification_finding_events_actors"
SHAPE = "ck_verification_finding_events_review_shape"
OLD_ACTION = "action IN ('draft','submitted','withdrawn','cancelled')"
NEW_ACTION = "action IN ('draft','submitted','withdrawn','cancelled','accepted','returned')"
OLD_ACTORS = "owner_id <> verifier_id AND (action='cancelled' OR actor_id=verifier_id)"
NEW_ACTORS = """owner_id <> verifier_id AND (action IN ('cancelled','accepted','returned') OR
actor_id=verifier_id) AND (action NOT IN ('accepted','returned') OR (actor_id <> verifier_id AND
actor_id <> owner_id))"""
REVIEW_SHAPE = """(action='returned' AND return_reason IN
('source_unclear','wrong_source','outcome_unsupported','new_visit_needed') AND review_grant_id IS
NULL AND review_visit_grant_id IS NULL) OR (action='accepted' AND return_reason IS NULL AND
(review_grant_id IS NULL OR grant_id IS NOT NULL) AND (review_visit_grant_id IS NULL OR
visit_grant_id IS NOT NULL) AND ((outcome='not_established' AND review_grant_id IS NULL AND
review_visit_grant_id IS NULL) OR (outcome<>'not_established' AND (review_grant_id IS NULL) <>
(review_visit_grant_id IS NULL)))) OR (action NOT IN ('accepted','returned') AND return_reason IS
NULL AND review_grant_id IS NULL AND review_visit_grant_id IS NULL)"""


def replace(name, condition):
    op.execute(f"ALTER TABLE {TABLE} DROP CONSTRAINT {name}")
    op.execute(f"ALTER TABLE {TABLE} ADD CONSTRAINT {name} CHECK ({condition})")


def upgrade():
    op.add_column(TABLE, sa.Column("review_grant_id", sa.Uuid(), nullable=True))
    op.add_column(TABLE, sa.Column("review_visit_grant_id", sa.Uuid(), nullable=True))
    op.add_column(TABLE, sa.Column("return_reason", sa.String(24), nullable=True))
    op.create_foreign_key(
        EVIDENCE_KEY,
        TABLE,
        "evidence_access_grants",
        ["review_grant_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        VISIT_KEY,
        TABLE,
        "visit_photo_access_grants",
        ["review_visit_grant_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    replace(ACTION, NEW_ACTION)
    replace(ACTORS, NEW_ACTORS)
    op.execute(f"ALTER TABLE {TABLE} ADD CONSTRAINT {SHAPE} CHECK ({REVIEW_SHAPE})")


def downgrade():
    retained = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM verification_finding_events "
                "WHERE action IN ('accepted','returned'))"
            )
        )
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete retained finding review history.")
    op.execute(f"ALTER TABLE {TABLE} DROP CONSTRAINT {SHAPE}")
    replace(ACTORS, OLD_ACTORS)
    replace(ACTION, OLD_ACTION)
    op.drop_constraint(VISIT_KEY, TABLE, type_="foreignkey")
    op.drop_constraint(EVIDENCE_KEY, TABLE, type_="foreignkey")
    op.drop_column(TABLE, "return_reason")
    op.drop_column(TABLE, "review_visit_grant_id")
    op.drop_column(TABLE, "review_grant_id")
