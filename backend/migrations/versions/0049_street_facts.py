"""Owners' street answers and renters' checks of them (SRS-A-004, decision 223).

Revision ID: 0049_street_facts
Revises: 0048_owner_listings

Both tables feed the public listing (the answers and how many renters agreed), so both get
the change-mark trigger.
"""

import sqlalchemy as sa
from alembic import op

revision = "0049_street_facts"
down_revision = "0048_owner_listings"
branch_labels = None
depends_on = None

MARKED = ("street_facts", "street_fact_checks")
# A frozen copy of app.models.street_facts.FACTS as of this revision.
FACTS = {
    "road": ("tarred_good", "tarred_bad", "untarred"),
    "car_access": ("all_year", "dry_season", "no"),
    "transport_stop": ("on_street", "short_walk", "far"),
    "market": ("short_walk", "far"),
    "water_source": ("borehole", "well", "public_tap", "vendor", "none"),
    "power": ("mostly_on", "on_and_off", "mostly_off"),
    "prepaid_meter": ("yes", "no"),
    "street_flooding": ("often", "sometimes", "not_seen"),
}


def allowed(name):
    return str(("unknown", *FACTS[name]))


def upgrade():
    columns = "".join(f"    {name} VARCHAR(12) NOT NULL,\n" for name in FACTS)
    checks = "".join(
        f",\n    CONSTRAINT ck_street_facts_{name} CHECK ({name} IN {allowed(name)})"
        for name in FACTS
    )
    op.execute(f"""
CREATE TABLE street_facts (
    property_id UUID NOT NULL,
    version INTEGER NOT NULL,
{columns}    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_street_facts PRIMARY KEY (property_id),
    CONSTRAINT ck_street_facts_version CHECK (version BETWEEN 1 AND 1000){checks},
    CONSTRAINT fk_street_facts_property_id_properties FOREIGN KEY(property_id)
        REFERENCES properties (id) ON DELETE RESTRICT
)
""")
    op.execute(f"""
CREATE TABLE street_fact_checks (
    id UUID NOT NULL,
    property_id UUID NOT NULL,
    viewing_id UUID NOT NULL,
    user_id UUID NOT NULL,
    fact VARCHAR(16) NOT NULL,
    answer VARCHAR(12) NOT NULL,
    agrees BOOLEAN NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_street_fact_checks PRIMARY KEY (id),
    CONSTRAINT uq_street_fact_checks_property_id UNIQUE (property_id, user_id, fact),
    CONSTRAINT ck_street_fact_checks_fact CHECK (fact IN {tuple(FACTS)}),
    CONSTRAINT ck_street_fact_checks_answer CHECK (answer <> 'unknown'),
    CONSTRAINT fk_street_fact_checks_property_id_properties FOREIGN KEY(property_id)
        REFERENCES properties (id) ON DELETE RESTRICT,
    CONSTRAINT fk_street_fact_checks_viewing_id_viewings FOREIGN KEY(viewing_id)
        REFERENCES viewings (id) ON DELETE RESTRICT,
    CONSTRAINT fk_street_fact_checks_user_id_users FOREIGN KEY(user_id)
        REFERENCES users (id) ON DELETE RESTRICT
)
""")
    op.execute("CREATE INDEX ix_street_fact_checks_viewing_id ON street_fact_checks (viewing_id)")
    op.execute("CREATE INDEX ix_street_fact_checks_user_id ON street_fact_checks (user_id)")
    for table in MARKED:
        op.execute(
            f"CREATE TRIGGER public_listing_mark AFTER INSERT OR UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION public_listing_mark_row('property_id')"
        )


def downgrade():
    retained = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM street_facts) "
                "OR EXISTS (SELECT 1 FROM street_fact_checks)"
            )
        )
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete owners' street answers or renters' checks.")
    for table in MARKED:
        op.execute(f"DROP TRIGGER IF EXISTS public_listing_mark ON {table}")
    op.execute("DROP TABLE street_fact_checks")
    op.execute("DROP TABLE street_facts")
