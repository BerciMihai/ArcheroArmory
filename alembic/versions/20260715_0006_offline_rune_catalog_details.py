"""Add offline rune catalog base stats, enchantments, and icon index.

Revision ID: 20260715_0006
Revises: 20260714_0005
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260715_0006"
down_revision: str | None = "20260714_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "rune_base_stats",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("rarity", sa.String(50), nullable=False),
        sa.Column("stat_name", sa.String(100), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(20), nullable=True),
        sa.Column("source_record_id", sa.Integer(), sa.ForeignKey("catalog_source_records.id", ondelete="SET NULL"), nullable=True),
        *timestamps(),
        sa.CheckConstraint("category IN ('Enhancement', 'Ability', 'Blessing', 'Etched')", name="ck_rune_base_stats_category"),
        sa.UniqueConstraint("category", "rarity", "stat_name", name="uq_rune_base_stats_identity"),
    )
    for column in ("category", "rarity", "source_record_id"):
        op.create_index(f"ix_rune_base_stats_{column}", "rune_base_stats", [column])

    op.create_table(
        "rune_enchantments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rune_definition_id", sa.Integer(), sa.ForeignKey("rune_definitions.id", ondelete="CASCADE"), nullable=True),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("tier_label", sa.String(50), nullable=False),
        sa.Column("effect_text", sa.Text(), nullable=False),
        sa.Column("structured_effect_json", sa.Text(), nullable=True),
        sa.Column("source_record_id", sa.Integer(), sa.ForeignKey("catalog_source_records.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source_name", sa.String(160), nullable=False),
        sa.Column("source_cell_id", sa.String(240), nullable=False),
        *timestamps(),
        sa.CheckConstraint("category IN ('Enhancement', 'Ability', 'Blessing', 'Etched')", name="ck_rune_enchantments_category"),
        sa.UniqueConstraint("source_cell_id", name="uq_rune_enchantments_source_cell"),
    )
    for column in ("rune_definition_id", "category", "tier_label", "source_record_id"):
        op.create_index(f"ix_rune_enchantments_{column}", "rune_enchantments", [column])

    op.create_table(
        "rune_icon_metadata",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rune_definition_id", sa.Integer(), sa.ForeignKey("rune_definitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(50), nullable=False),
        sa.Column("relative_filename", sa.String(300), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("perceptual_hash", sa.String(64), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("mime_type", sa.String(100), nullable=True),
        sa.Column("archive_sha256", sa.String(64), nullable=False),
        sa.Column("source_page_reference", sa.String(300), nullable=False),
        *timestamps(),
        sa.UniqueConstraint("rune_definition_id", name="uq_rune_icon_metadata_definition"),
    )
    op.create_index("ix_rune_icon_metadata_rune_definition_id", "rune_icon_metadata", ["rune_definition_id"])
    op.create_index("ix_rune_icon_metadata_sha256", "rune_icon_metadata", ["sha256"])


def downgrade() -> None:
    op.drop_index("ix_rune_icon_metadata_sha256", table_name="rune_icon_metadata")
    op.drop_index("ix_rune_icon_metadata_rune_definition_id", table_name="rune_icon_metadata")
    op.drop_table("rune_icon_metadata")
    for column in ("source_record_id", "tier_label", "category", "rune_definition_id"):
        op.drop_index(f"ix_rune_enchantments_{column}", table_name="rune_enchantments")
    op.drop_table("rune_enchantments")
    for column in ("source_record_id", "rarity", "category"):
        op.drop_index(f"ix_rune_base_stats_{column}", table_name="rune_base_stats")
    op.drop_table("rune_base_stats")
