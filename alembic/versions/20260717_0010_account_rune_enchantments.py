"""Track enchantments observed on account runes.

Revision ID: 20260717_0010
Revises: 20260716_0009
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260717_0010"
down_revision: str | None = "20260716_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("account_runes") as batch:
        batch.add_column(
            sa.Column(
                "enchantment_inventory_status",
                sa.String(30),
                server_default="unknown",
                nullable=False,
            )
        )
        batch.create_check_constraint(
            "ck_account_runes_enchantment_inventory_status",
            "enchantment_inventory_status IN ('unknown', 'partially_recorded', 'complete', 'confirmed_none')",
        )
        batch.create_index(
            "ix_account_runes_enchantment_inventory_status", ["enchantment_inventory_status"]
        )

    op.create_table(
        "account_rune_enchantments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "account_rune_id",
            sa.Integer(),
            sa.ForeignKey("account_runes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "rune_enchantment_id",
            sa.Integer(),
            sa.ForeignKey("rune_enchantments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slot_index", sa.Integer(), nullable=True),
        sa.Column("active", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("verified", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("verification_source", sa.String(30), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("source_capture_reference", sa.String(160), nullable=True),
        sa.Column("observed_at", sa.DateTime(), nullable=True),
        sa.Column("reviewer_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "slot_index IS NULL OR slot_index > 0", name="ck_account_rune_enchantments_slot_positive"
        ),
        sa.CheckConstraint(
            "verification_source IN ('user_confirmed', 'screenshot_confirmed', 'video_confirmed', "
            "'manual_entry', 'imported_manifest')",
            name="ck_account_rune_enchantments_verification_source",
        ),
        sa.UniqueConstraint(
            "account_rune_id", "rune_enchantment_id", name="uq_account_rune_enchantments_identity"
        ),
    )
    op.create_index(
        "ix_account_rune_enchantments_account_rune_id",
        "account_rune_enchantments",
        ["account_rune_id"],
    )
    op.create_index(
        "ix_account_rune_enchantments_rune_enchantment_id",
        "account_rune_enchantments",
        ["rune_enchantment_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_account_rune_enchantments_rune_enchantment_id",
        table_name="account_rune_enchantments",
    )
    op.drop_index(
        "ix_account_rune_enchantments_account_rune_id",
        table_name="account_rune_enchantments",
    )
    op.drop_table("account_rune_enchantments")
    with op.batch_alter_table("account_runes") as batch:
        batch.drop_index("ix_account_runes_enchantment_inventory_status")
        batch.drop_constraint("ck_account_runes_enchantment_inventory_status", type_="check")
        batch.drop_column("enchantment_inventory_status")
