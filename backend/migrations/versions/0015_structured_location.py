"""Provisional geography and versioned private location selection.

Revision ID: 0015_structured_location
Revises: 0014_preliminary_triage
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015_structured_location"
down_revision: str | Sequence[str] | None = "0014_preliminary_triage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "geography_nodes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("parent_kind", sa.String(24), nullable=True),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("label", sa.String(80), nullable=False),
        sa.Column("label_key", sa.String(160), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(kind = 'country' AND parent_id IS NULL AND parent_kind IS NULL) OR "
            "(parent_id IS NOT NULL AND parent_kind IS NOT NULL AND ("
            "(kind = 'region' AND parent_kind = 'country') OR "
            "(kind = 'administrative_unit' AND parent_kind = 'region') OR "
            "(kind = 'neighborhood' AND parent_kind IN ('region','administrative_unit')) OR "
            "(kind = 'locality' AND parent_kind = 'neighborhood')))",
            name=op.f("ck_geography_nodes_valid_hierarchy"),
        ),
        sa.CheckConstraint(
            "length(label) BETWEEN 2 AND 80 AND length(label_key) BETWEEN 2 AND 160",
            name=op.f("ck_geography_nodes_bounded_labels"),
        ),
        sa.ForeignKeyConstraint(
            ["parent_id", "parent_kind"],
            ["geography_nodes.id", "geography_nodes.kind"],
            ondelete="RESTRICT",
            name=op.f("fk_geography_nodes_parent_id_geography_nodes"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_geography_nodes_actor_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_geography_nodes")),
        sa.UniqueConstraint("id", "kind", name=op.f("uq_geography_nodes_id")),
        sa.UniqueConstraint(
            "parent_id",
            "label_key",
            postgresql_nulls_not_distinct=True,
            name=op.f("uq_geography_nodes_parent_id"),
        ),
    )
    op.create_index("ix_geography_nodes_parent_id", "geography_nodes", ["parent_id"])
    op.create_table(
        "property_locations",
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("node_id", sa.Uuid(), nullable=True),
        sa.Column("node_kind", sa.String(24), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("version > 0", name=op.f("ck_property_locations_positive_version")),
        sa.CheckConstraint(
            "(node_id IS NULL AND node_kind IS NULL) OR "
            "(node_id IS NOT NULL AND node_kind IS NOT NULL "
            "AND node_kind IN ('neighborhood','locality'))",
            name=op.f("ck_property_locations_selectable_area"),
        ),
        sa.ForeignKeyConstraint(
            ["property_id"],
            ["properties.id"],
            ondelete="RESTRICT",
            name=op.f("fk_property_locations_property_id_properties"),
        ),
        sa.ForeignKeyConstraint(
            ["node_id", "node_kind"],
            ["geography_nodes.id", "geography_nodes.kind"],
            ondelete="RESTRICT",
            name=op.f("fk_property_locations_node_id_geography_nodes"),
        ),
        sa.PrimaryKeyConstraint("property_id", name=op.f("pk_property_locations")),
    )
    op.create_table(
        "property_location_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("property_version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "version > 0 AND property_version > 0",
            name=op.f("ck_property_location_events_positive_versions"),
        ),
        sa.ForeignKeyConstraint(
            ["property_id"],
            ["property_locations.property_id"],
            ondelete="RESTRICT",
            name=op.f("fk_property_location_events_property_id_property_locations"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_property_location_events_actor_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_property_location_events")),
        sa.UniqueConstraint(
            "property_id", "version", name=op.f("uq_property_location_events_property_id")
        ),
    )
    op.create_index(
        "ix_property_location_events_property_id", "property_location_events", ["property_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_property_location_events_property_id", table_name="property_location_events")
    op.drop_table("property_location_events")
    op.drop_table("property_locations")
    op.drop_index("ix_geography_nodes_parent_id", table_name="geography_nodes")
    op.drop_table("geography_nodes")
