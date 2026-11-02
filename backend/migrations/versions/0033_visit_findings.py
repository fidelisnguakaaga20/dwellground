"""Source-backed positive visit findings through retained visit-photo grants.
Revision ID: 0033_visit_findings
Revises: 0032_area_corrections
"""

import sqlalchemy as sa
from alembic import op

revision = "0033_visit_findings"
down_revision = "0032_area_corrections"
branch_labels = None
depends_on = None

TABLE = "verification_finding_events"
FOREIGN_KEY = "fk_verification_finding_events_visit_grant_id_visit_pho_fddb"
OUTCOME = "ck_verification_finding_events_outcome_source"
VISIT = "ck_verification_finding_events_visit_boundary"
OLD_OUTCOME = """(outcome='not_established' AND grant_id IS NULL AND binding_digest IS NULL AND NOT
attested AND reason IN ('evidence_missing','unable_to_review','visit_pending')) OR (outcome IN
('supports_review','inconsistent') AND grant_id IS NOT NULL AND binding_digest IS NOT NULL AND
binding_digest ~ '^[0-9a-f]{64}$' AND attested AND ((outcome='supports_review' AND
reason='review_observation') OR (outcome='inconsistent' AND reason='evidence_conflict')))"""
NEW_OUTCOME = """(outcome='not_established' AND grant_id IS NULL AND visit_grant_id IS NULL AND
binding_digest IS NULL AND NOT attested AND reason IN
('evidence_missing','unable_to_review','visit_pending')) OR (outcome IN
('supports_review','inconsistent') AND (grant_id IS NULL) <> (visit_grant_id IS NULL) AND
binding_digest IS NOT NULL AND binding_digest ~ '^[0-9a-f]{64}$' AND attested AND
((outcome='supports_review' AND reason='review_observation') OR (outcome='inconsistent' AND
reason='evidence_conflict')))"""
OLD_VISIT = """(category='property_visit' AND outcome='not_established') OR
(category<>'property_visit' AND reason<>'visit_pending')"""
NEW_VISIT = """(category='property_visit' AND grant_id IS NULL) OR (category<>'property_visit'
AND reason<>'visit_pending' AND visit_grant_id IS NULL)"""


def replace(name, condition):
    op.execute(f"ALTER TABLE {TABLE} DROP CONSTRAINT {name}")
    op.execute(f"ALTER TABLE {TABLE} ADD CONSTRAINT {name} CHECK ({condition})")


def upgrade():
    op.add_column(TABLE, sa.Column("visit_grant_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        FOREIGN_KEY,
        TABLE,
        "visit_photo_access_grants",
        ["visit_grant_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    replace(OUTCOME, NEW_OUTCOME)
    replace(VISIT, NEW_VISIT)


def downgrade():
    retained = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM verification_finding_events "
                "WHERE visit_grant_id IS NOT NULL OR (category = 'property_visit' "
                "AND outcome <> 'not_established'))"
            )
        )
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete retained visit finding history.")
    replace(VISIT, OLD_VISIT)
    replace(OUTCOME, OLD_OUTCOME)
    op.drop_constraint(FOREIGN_KEY, TABLE, type_="foreignkey")
    op.drop_column(TABLE, "visit_grant_id")
