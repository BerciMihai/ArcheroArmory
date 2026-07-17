"""Add verified enchantment inventory provenance and not-applicable status.

Revision ID: 20260717_0011
Revises: 20260717_0010
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260717_0011"
down_revision: str | None = "20260717_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("account_runes") as batch:
        batch.drop_constraint("ck_account_runes_enchantment_inventory_status", type_="check")
        batch.create_check_constraint(
            "ck_account_runes_enchantment_inventory_status",
            "enchantment_inventory_status IN ('unknown', 'partially_recorded', 'complete', "
            "'confirmed_none', 'not_applicable')",
        )
        batch.add_column(sa.Column("enchantment_inventory_verification_source", sa.String(30), nullable=True))
        batch.add_column(sa.Column("enchantment_inventory_source_capture_reference", sa.String(160), nullable=True))
        batch.add_column(sa.Column("enchantment_inventory_observed_at", sa.DateTime(), nullable=True))
        batch.create_check_constraint(
            "ck_account_runes_enchantment_inventory_verification_source",
            "enchantment_inventory_verification_source IS NULL OR "
            "enchantment_inventory_verification_source IN ('user_confirmed', 'screenshot_confirmed', "
            "'video_confirmed', 'manual_entry', 'imported_manifest')",
        )
    with op.batch_alter_table("account_rune_enchantments") as batch:
        batch.add_column(sa.Column("observed_effect_text", sa.Text(), nullable=True))
    connection = op.get_bind()
    connection.execute(
        sa.text(
            "UPDATE account_rune_enchantments SET observed_effect_text = "
            "(SELECT effect_text FROM rune_enchantments WHERE rune_enchantments.id = "
            "account_rune_enchantments.rune_enchantment_id)"
        )
    )
    with op.batch_alter_table("account_rune_enchantments") as batch:
        batch.alter_column("observed_effect_text", existing_type=sa.Text(), nullable=False)


def downgrade() -> None:
    with op.batch_alter_table("account_rune_enchantments") as batch:
        batch.drop_column("observed_effect_text")
    with op.batch_alter_table("account_runes") as batch:
        batch.drop_constraint(
            "ck_account_runes_enchantment_inventory_verification_source", type_="check"
        )
        batch.drop_column("enchantment_inventory_observed_at")
        batch.drop_column("enchantment_inventory_source_capture_reference")
        batch.drop_column("enchantment_inventory_verification_source")
        batch.drop_constraint("ck_account_runes_enchantment_inventory_status", type_="check")
        batch.create_check_constraint(
            "ck_account_runes_enchantment_inventory_status",
            "enchantment_inventory_status IN ('unknown', 'partially_recorded', 'complete', 'confirmed_none')",
        )
