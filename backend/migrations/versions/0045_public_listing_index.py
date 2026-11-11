"""Checked public listing index with change marks kept by triggers (F31, decision 177).

Revision ID: 0045_public_listing_index
Revises: 0044_retention_records

``public_listings`` holds the result of the full publication check (apart from pilot
coverage, which reads apply live). Every change to data that feeds the check or the
public text marks the listing in ``public_listing_changes`` in the same transaction;
reads hide marked listings until they are checked again. Both tables are derived data
that can be rebuilt from the rest of the database, so downgrading may drop them.
"""

from alembic import op

revision = "0045_public_listing_index"
down_revision = "0044_retention_records"
branch_labels = None
depends_on = None

# Tables with a property_id column whose rows feed the publication check or the public
# listing text. The other property tables (enquiries, contact reveals, saved listings,
# viewings, reports and rental outcomes) are read by neither and change often.
DIRECT = (
    "evidence_access_grants",
    "evidence_documents",
    "field_visit_events",
    "field_visit_schedules",
    "listing_details",
    "listing_details_events",
    "listing_publication_events",
    "listing_publications",
    "listing_reviews",
    "property_events",
    "property_location_events",
    "property_locations",
    "property_photos",
    "property_retirements",
    "rental_offers",
    "review_change_requests",
    "review_events",
    "review_rejections",
    "verification_assignment_events",
    "verification_assignments",
    "verification_compensation_events",
    "verification_compensations",
    "verification_finding_events",
    "verification_findings",
    "visit_photo_access_grants",
    "visit_photo_consent_events",
    "visit_photo_consents",
    "visit_photos",
)
# (table, its column, parent table, parent key, parent's property column)
VIA = (
    ("properties", "id", "properties", "id", "id"),
    ("rental_availability", "offer_id", "rental_offers", "id", "property_id"),
    ("rental_charges", "offer_id", "rental_offers", "id", "property_id"),
    ("rental_events", "offer_id", "rental_offers", "id", "property_id"),
    ("availability_events", "offer_id", "rental_offers", "id", "property_id"),
    ("media_jobs", "photo_id", "property_photos", "id", "property_id"),
    ("photo_events", "photo_id", "property_photos", "id", "property_id"),
    ("evidence_access_events", "grant_id", "evidence_access_grants", "id", "property_id"),
    ("visit_photo_access_events", "grant_id", "visit_photo_access_grants", "id", "property_id"),
)
# Owner account fields the check and the public text read.
OWNER_COLUMNS = "status, email_verified_at, phone_verified_at, verified_phone"
# Catalogue and policy rows are never edited in place; if one is, hide every listing.
EVERYTHING = ("geography_nodes", "evidence_policy_revisions")


def upgrade():
    op.execute("""
CREATE TABLE public_listings (
    property_id UUID NOT NULL,
    publication_version INTEGER NOT NULL,
    location_node_id UUID NOT NULL,
    location_kind VARCHAR(24) NOT NULL,
    location_parent_id UUID,
    property_type VARCHAR(20),
    bedrooms INTEGER,
    furnishing VARCHAR(20),
    annual_rent_kobo BIGINT,
    move_in_kobo BIGINT,
    available_from DATE,
    approved_at TIMESTAMP WITH TIME ZONE NOT NULL,
    listing JSONB NOT NULL,
    checked_at TIMESTAMP WITH TIME ZONE NOT NULL,
    valid_until TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_public_listings PRIMARY KEY (property_id),
    CONSTRAINT fk_public_listings_property_id_properties FOREIGN KEY(property_id)
        REFERENCES properties (id) ON DELETE CASCADE,
    CONSTRAINT ck_public_listings_versions CHECK (publication_version BETWEEN 1 AND 1000),
    CONSTRAINT ck_public_listings_amounts CHECK (
        (annual_rent_kobo IS NULL OR annual_rent_kobo >= 0) AND
        (move_in_kobo IS NULL OR move_in_kobo >= 0))
)
""")
    for name, columns in (
        ("approved", "approved_at, property_id"),
        ("move_in", "move_in_kobo, property_id"),
        ("checked_at", "checked_at"),
    ):
        op.execute(f"CREATE INDEX ix_public_listings_{name} ON public_listings ({columns})")
    op.execute("""
CREATE TABLE public_listing_changes (
    id BIGINT GENERATED ALWAYS AS IDENTITY,
    property_id UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_public_listing_changes PRIMARY KEY (id)
)
""")
    op.execute(
        "CREATE INDEX ix_public_listing_changes_property_id ON public_listing_changes (property_id)"
    )
    op.execute("""
CREATE FUNCTION public_listing_mark_row() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    old_id uuid;
    new_id uuid;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        old_id := (to_jsonb(OLD) ->> TG_ARGV[0])::uuid;
    END IF;
    IF TG_OP <> 'DELETE' THEN
        new_id := (to_jsonb(NEW) ->> TG_ARGV[0])::uuid;
    END IF;
    IF old_id IS NOT NULL THEN
        INSERT INTO public_listing_changes (property_id) VALUES (old_id);
    END IF;
    IF new_id IS NOT NULL AND new_id IS DISTINCT FROM old_id THEN
        INSERT INTO public_listing_changes (property_id) VALUES (new_id);
    END IF;
    RETURN NULL;
END
$$
""")
    # TG_ARGV: own column, parent table, parent key column, parent's property column.
    op.execute("""
CREATE FUNCTION public_listing_mark_via() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    mark_query text;
    old_key uuid;
    new_key uuid;
BEGIN
    mark_query := format(
        'INSERT INTO public_listing_changes (property_id) SELECT %I FROM %I WHERE %I = $1',
        TG_ARGV[3], TG_ARGV[1], TG_ARGV[2]);
    IF TG_OP <> 'INSERT' THEN
        old_key := (to_jsonb(OLD) ->> TG_ARGV[0])::uuid;
    END IF;
    IF TG_OP <> 'DELETE' THEN
        new_key := (to_jsonb(NEW) ->> TG_ARGV[0])::uuid;
    END IF;
    IF old_key IS NOT NULL THEN
        EXECUTE mark_query USING old_key;
    END IF;
    IF new_key IS NOT NULL AND new_key IS DISTINCT FROM old_key THEN
        EXECUTE mark_query USING new_key;
    END IF;
    RETURN NULL;
END
$$
""")
    op.execute("""
CREATE FUNCTION public_listing_mark_everything() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO public_listing_changes (property_id) SELECT property_id FROM public_listings;
    RETURN NULL;
END
$$
""")
    for table in DIRECT:
        op.execute(
            f"CREATE TRIGGER public_listing_mark AFTER INSERT OR UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION public_listing_mark_row('property_id')"
        )
    for table, column, parent, key, owner in VIA:
        if table == parent:
            op.execute(
                f"CREATE TRIGGER public_listing_mark AFTER INSERT OR UPDATE OR DELETE ON {table} "
                f"FOR EACH ROW EXECUTE FUNCTION public_listing_mark_row('{column}')"
            )
        else:
            op.execute(
                f"CREATE TRIGGER public_listing_mark AFTER INSERT OR UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION "
                f"public_listing_mark_via('{column}', '{parent}', '{key}', '{owner}')"
            )
    op.execute(
        f"CREATE TRIGGER public_listing_mark AFTER UPDATE OF {OWNER_COLUMNS} OR DELETE ON users "
        "FOR EACH ROW EXECUTE FUNCTION "
        "public_listing_mark_via('id', 'properties', 'owner_id', 'id')"
    )
    for table in EVERYTHING:
        op.execute(
            f"CREATE TRIGGER public_listing_mark AFTER UPDATE OR DELETE OR TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION public_listing_mark_everything()"
        )
    # Listings decided before this migration are checked by the API on its first pass.
    op.execute(
        "INSERT INTO public_listing_changes (property_id) "
        "SELECT property_id FROM listing_publications"
    )


def downgrade():
    # Both tables are derived data rebuilt by checking listings again; nothing is lost.
    for table in (*DIRECT, *(row[0] for row in VIA), "users", *EVERYTHING):
        op.execute(f"DROP TRIGGER IF EXISTS public_listing_mark ON {table}")
    for function in (
        "public_listing_mark_row",
        "public_listing_mark_via",
        "public_listing_mark_everything",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {function}()")
    op.drop_table("public_listing_changes")
    op.drop_table("public_listings")
