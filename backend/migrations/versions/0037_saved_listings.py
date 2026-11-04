"""Tenant saved listings.
Revision ID: 0037_saved_listings
Revises: 0036_publication
"""

import sqlalchemy as sa
from alembic import op

revision = "0037_saved_listings"
down_revision = "0036_publication"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE saved_listings (
    user_id UUID NOT NULL,
    property_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_saved_listings PRIMARY KEY (user_id, property_id),
CONSTRAINT fk_saved_listings_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE
RESTRICT,
CONSTRAINT fk_saved_listings_property_id_properties FOREIGN KEY(property_id) REFERENCES
properties (id) ON DELETE RESTRICT
)
""")


def downgrade():
    retained = (
        op.get_bind().execute(sa.text("SELECT EXISTS (SELECT 1 FROM saved_listings)")).scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete tenants' saved listings.")
    op.execute("DROP TABLE saved_listings")
