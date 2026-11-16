"""Optional short-stay question answers (Stays Stage 0, SRS-A-001, decision 180).

Revision ID: 0046_stay_demand
Revises: 0045_public_listing_index
"""

import sqlalchemy as sa
from alembic import op

revision = "0046_stay_demand"
down_revision = "0045_public_listing_index"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE stay_demand_answers (
    user_id UUID NOT NULL,
    answer VARCHAR(8) NOT NULL,
    answered_at TIMESTAMP WITH TIME ZONE NOT NULL,
    changed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_stay_demand_answers PRIMARY KEY (user_id),
    CONSTRAINT ck_stay_demand_answers_answer
        CHECK (answer IN ('need_now','needed','no','private')),
    CONSTRAINT ck_stay_demand_answers_times CHECK (changed_at >= answered_at),
    CONSTRAINT fk_stay_demand_answers_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
        ON DELETE RESTRICT
)
""")
    op.execute("CREATE INDEX ix_stay_demand_answers_changed ON stay_demand_answers (changed_at)")


def downgrade():
    retained = (
        op.get_bind().execute(sa.text("SELECT EXISTS (SELECT 1 FROM stay_demand_answers)")).scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete people's short-stay answers.")
    op.execute("DROP TABLE stay_demand_answers")
