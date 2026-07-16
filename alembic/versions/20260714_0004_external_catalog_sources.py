"""Add external catalog provenance, aliases, and conflict review.

Revision ID: 20260714_0004
Revises: 20260714_0003
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260714_0004"
down_revision: str | None = "20260714_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
    ]


def upgrade() -> None:
    with op.batch_alter_table("rune_definitions") as batch:
        batch.alter_column("description", new_column_name="concise_description")
        batch.add_column(sa.Column("verification_status", sa.String(30), server_default="unverified", nullable=False))
        batch.create_check_constraint(
            "ck_rune_definitions_verification_status",
            "verification_status IN ('unverified', 'single_source', 'corroborated', 'in_game_verified')",
        )
        batch.create_index("ix_rune_definitions_verification_status", ["verification_status"])
    with op.batch_alter_table("rune_tiers") as batch:
        batch.alter_column("effect_data_json", new_column_name="structured_effect_json")

    op.create_table(
        "rune_aliases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rune_definition_id", sa.Integer(), sa.ForeignKey("rune_definitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("alias", sa.String(160), nullable=False),
        sa.Column("normalized_alias", sa.String(160), nullable=False),
        sa.Column("alias_type", sa.String(30), nullable=False),
        sa.Column("language", sa.String(20), nullable=True),
        *timestamps(),
        sa.UniqueConstraint("rune_definition_id", "normalized_alias", name="uq_rune_aliases_definition_normalized"),
    )
    op.create_index("ix_rune_aliases_rune_definition_id", "rune_aliases", ["rune_definition_id"])
    op.create_index("ix_rune_aliases_normalized_alias", "rune_aliases", ["normalized_alias"])

    op.create_table(
        "catalog_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("slug", sa.String(140), nullable=False),
        sa.Column("base_url", sa.String(500), nullable=False),
        sa.Column("source_type", sa.String(30), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("attribution_text", sa.String(500), nullable=False),
        sa.Column("terms_notes", sa.Text(), nullable=True),
        sa.Column("robots_checked_at", sa.DateTime(), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(), nullable=True),
        sa.Column("last_successful_sync_at", sa.DateTime(), nullable=True),
        sa.Column("adapter_config_json", sa.Text(), nullable=True),
        *timestamps(),
        sa.CheckConstraint(
            "source_type IN ('official', 'fan_database', 'wiki', 'community', 'manual_json')",
            name="ck_catalog_sources_type",
        ),
        sa.UniqueConstraint("slug", name="uq_catalog_sources_slug"),
    )
    op.create_index("ix_catalog_sources_slug", "catalog_sources", ["slug"])
    op.create_index("ix_catalog_sources_source_type", "catalog_sources", ["source_type"])

    op.create_table(
        "catalog_source_records",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("catalog_source_id", sa.Integer(), sa.ForeignKey("catalog_sources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("external_id", sa.String(200), nullable=True),
        sa.Column("entity_type", sa.String(30), nullable=False),
        sa.Column("rune_definition_id", sa.Integer(), sa.ForeignKey("rune_definitions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rune_tier_id", sa.Integer(), sa.ForeignKey("rune_tiers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_url", sa.String(1000), nullable=False),
        sa.Column("source_name", sa.String(200), nullable=False),
        sa.Column("source_category", sa.String(80), nullable=True),
        sa.Column("source_rarity", sa.String(80), nullable=True),
        sa.Column("source_effect_text", sa.Text(), nullable=True),
        sa.Column("normalized_payload_json", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.Column("observed", sa.Boolean(), nullable=False),
        sa.Column("no_longer_observed_at", sa.DateTime(), nullable=True),
        *timestamps(),
        sa.UniqueConstraint("catalog_source_id", "entity_type", "content_hash", name="uq_catalog_source_records_content"),
    )
    for column in ("catalog_source_id", "entity_type", "rune_definition_id", "rune_tier_id", "content_hash"):
        op.create_index(f"ix_catalog_source_records_{column}", "catalog_source_records", [column])

    op.create_table(
        "catalog_conflicts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("entity_type", sa.String(30), nullable=False),
        sa.Column("rune_definition_id", sa.Integer(), sa.ForeignKey("rune_definitions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rune_tier_id", sa.Integer(), sa.ForeignKey("rune_tiers.id", ondelete="SET NULL"), nullable=True),
        sa.Column("field_name", sa.String(80), nullable=False),
        sa.Column("existing_value_json", sa.Text(), nullable=False),
        sa.Column("incoming_value_json", sa.Text(), nullable=False),
        sa.Column("existing_source_record_id", sa.Integer(), sa.ForeignKey("catalog_source_records.id", ondelete="SET NULL"), nullable=True),
        sa.Column("incoming_source_record_id", sa.Integer(), sa.ForeignKey("catalog_source_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("resolution", sa.String(30), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("status IN ('open', 'resolved', 'ignored')", name="ck_catalog_conflicts_status"),
        sa.CheckConstraint(
            "resolution IS NULL OR resolution IN ('keep_existing', 'accept_incoming', 'store_as_alias', 'manually_edited', 'deferred')",
            name="ck_catalog_conflicts_resolution",
        ),
    )
    for column in ("entity_type", "rune_definition_id", "rune_tier_id", "field_name", "status"):
        op.create_index(f"ix_catalog_conflicts_{column}", "catalog_conflicts", [column])


def downgrade() -> None:
    for column in ("status", "field_name", "rune_tier_id", "rune_definition_id", "entity_type"):
        op.drop_index(f"ix_catalog_conflicts_{column}", table_name="catalog_conflicts")
    op.drop_table("catalog_conflicts")
    for column in ("content_hash", "rune_tier_id", "rune_definition_id", "entity_type", "catalog_source_id"):
        op.drop_index(f"ix_catalog_source_records_{column}", table_name="catalog_source_records")
    op.drop_table("catalog_source_records")
    op.drop_index("ix_catalog_sources_source_type", table_name="catalog_sources")
    op.drop_index("ix_catalog_sources_slug", table_name="catalog_sources")
    op.drop_table("catalog_sources")
    op.drop_index("ix_rune_aliases_normalized_alias", table_name="rune_aliases")
    op.drop_index("ix_rune_aliases_rune_definition_id", table_name="rune_aliases")
    op.drop_table("rune_aliases")
    with op.batch_alter_table("rune_tiers") as batch:
        batch.alter_column("structured_effect_json", new_column_name="effect_data_json")
    with op.batch_alter_table("rune_definitions") as batch:
        batch.drop_index("ix_rune_definitions_verification_status")
        batch.drop_constraint("ck_rune_definitions_verification_status", type_="check")
        batch.drop_column("verification_status")
        batch.alter_column("concise_description", new_column_name="description")
