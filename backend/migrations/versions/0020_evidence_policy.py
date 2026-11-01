"""Retained evidence operating metadata, with no intake/access activation.

Revision ID: 0020_evidence_policy
Revises: 0019_pilot_decisions
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0020_evidence_policy"
down_revision = "0019_pilot_decisions"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "evidence_policy_revisions",
        sa.Column("version", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("previous_version", sa.Integer(), nullable=True),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("version", name=op.f("pk_evidence_policy_revisions")),
        sa.ForeignKeyConstraint(
            ["previous_version"],
            ["evidence_policy_revisions.version"],
            ondelete="RESTRICT",
            name=op.f("fk_evidence_policy_revisions_previous_version_evidence_policy_revisions"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_evidence_policy_revisions_actor_user_id_users"),
        ),
        sa.CheckConstraint(
            "version BETWEEN 1 AND 1000 AND ((version = 1 AND previous_version IS NULL) OR "
            "(version > 1 AND previous_version IS NOT NULL AND previous_version = version - 1))",
            name=op.f("ck_evidence_policy_revisions_revision_chain"),
        ),
        sa.CheckConstraint(
            "jsonb_typeof(content) = 'object' AND octet_length(content::text) <= 8192",
            name=op.f("ck_evidence_policy_revisions_bounded_content"),
        ),
        sa.CheckConstraint(
            "digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_evidence_policy_revisions_valid_digest")
        ),
    )
    op.create_table(
        "evidence_policy_head",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence_policy_head")),
        sa.ForeignKeyConstraint(
            ["version"],
            ["evidence_policy_revisions.version"],
            ondelete="RESTRICT",
            name=op.f("fk_evidence_policy_head_version_evidence_policy_revisions"),
        ),
        sa.CheckConstraint(
            "id = 1 AND version > 0", name=op.f("ck_evidence_policy_head_single_head")
        ),
    )


def downgrade():
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM evidence_policy_revisions) "
            "OR EXISTS (SELECT 1 FROM evidence_policy_head)"
        )
    ):
        raise RuntimeError("Refusing to discard retained evidence policy history.")
    op.drop_table("evidence_policy_head")
    op.drop_table("evidence_policy_revisions")
