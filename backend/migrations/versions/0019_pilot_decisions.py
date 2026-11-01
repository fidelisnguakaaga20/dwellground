"""Versioned private pilot decisions; no seeded coverage or evidence.

Revision ID: 0019_pilot_decisions
Revises: 0018_preliminary_rejection
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0019_pilot_decisions"
down_revision = "0018_preliminary_rejection"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pilot_revisions",
        sa.Column("version", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("previous_version", sa.Integer(), nullable=True),
        sa.Column("region_id", sa.Uuid(), nullable=True),
        sa.Column("first_area_id", sa.Uuid(), nullable=True),
        sa.Column("second_area_id", sa.Uuid(), nullable=True),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("version", name=op.f("pk_pilot_revisions")),
        sa.ForeignKeyConstraint(
            ["previous_version"],
            ["pilot_revisions.version"],
            ondelete="RESTRICT",
            name=op.f("fk_pilot_revisions_previous_version_pilot_revisions"),
        ),
        sa.ForeignKeyConstraint(
            ["region_id"],
            ["geography_nodes.id"],
            ondelete="RESTRICT",
            name=op.f("fk_pilot_revisions_region_id_geography_nodes"),
        ),
        sa.ForeignKeyConstraint(
            ["first_area_id"],
            ["geography_nodes.id"],
            ondelete="RESTRICT",
            name=op.f("fk_pilot_revisions_first_area_id_geography_nodes"),
        ),
        sa.ForeignKeyConstraint(
            ["second_area_id"],
            ["geography_nodes.id"],
            ondelete="RESTRICT",
            name=op.f("fk_pilot_revisions_second_area_id_geography_nodes"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_pilot_revisions_actor_user_id_users"),
        ),
        sa.CheckConstraint(
            "version > 0 AND ((version = 1 AND previous_version IS NULL) OR "
            "(version > 1 AND previous_version IS NOT NULL "
            "AND previous_version = version - 1))",
            name=op.f("ck_pilot_revisions_revision_chain"),
        ),
        sa.CheckConstraint(
            "(second_area_id IS NULL OR first_area_id IS NOT NULL) "
            "AND (first_area_id IS NULL OR region_id IS NOT NULL)",
            name=op.f("ck_pilot_revisions_area_dependencies"),
        ),
        sa.CheckConstraint(
            "first_area_id IS NULL OR second_area_id IS NULL OR first_area_id <> second_area_id",
            name=op.f("ck_pilot_revisions_distinct_areas"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(content) = 'object' AND octet_length(content::text) <= 8192",
            name=op.f("ck_pilot_revisions_bounded_content"),
        ),
        sa.CheckConstraint(
            "digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_pilot_revisions_valid_digest")
        ),
    )
    op.create_table(
        "pilot_head",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pilot_head")),
        sa.ForeignKeyConstraint(
            ["version"],
            ["pilot_revisions.version"],
            ondelete="RESTRICT",
            name=op.f("fk_pilot_head_version_pilot_revisions"),
        ),
        sa.CheckConstraint("id = 1 AND version > 0", name=op.f("ck_pilot_head_single_head")),
    )


def downgrade():
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM pilot_revisions) OR EXISTS (SELECT 1 FROM pilot_head)"
        )
    ):
        raise RuntimeError(
            "Refusing to discard pilot decision history or revive an older eligibility context."
        )
    op.drop_table("pilot_head")
    op.drop_table("pilot_revisions")
