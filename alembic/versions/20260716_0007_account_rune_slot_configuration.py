"""Add account rune slot configuration and observed unknown build slots.

Revision ID: 20260716_0007
Revises: 20260715_0006
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260716_0007"
down_revision: str | None = "20260715_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
    ]


def upgrade() -> None:
    with op.batch_alter_table("builds") as batch:
        batch.add_column(sa.Column("status", sa.String(20), server_default="draft", nullable=False))
        batch.add_column(sa.Column("confidence", sa.String(20), nullable=True))
        batch.create_check_constraint("ck_builds_status", "status IN ('draft', 'validated')")
        batch.create_check_constraint(
            "ck_builds_confidence",
            "confidence IS NULL OR confidence IN ('low', 'medium', 'high')",
        )
        batch.create_index("ix_builds_status", ["status"])

    op.create_table(
        "account_rune_slot_configurations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("account_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("unlocked_slots", sa.Integer(), nullable=False),
        sa.Column("game_max_slots", sa.Integer(), nullable=False),
        sa.Column("unlock_notes", sa.Text(), nullable=True),
        *timestamps(),
        sa.CheckConstraint(
            "category IN ('Enhancement', 'Ability', 'Blessing', 'Etched')",
            name="ck_account_rune_slot_configurations_category",
        ),
        sa.CheckConstraint(
            "unlocked_slots >= 0",
            name="ck_account_rune_slot_configurations_unlocked_nonnegative",
        ),
        sa.CheckConstraint(
            "game_max_slots >= unlocked_slots",
            name="ck_account_rune_slot_configurations_max_gte_unlocked",
        ),
        sa.UniqueConstraint(
            "account_id",
            "category",
            name="uq_account_rune_slot_configurations_account_category",
        ),
    )
    op.create_index(
        "ix_account_rune_slot_configurations_account_id",
        "account_rune_slot_configurations",
        ["account_id"],
    )
    op.create_index(
        "ix_account_rune_slot_configurations_category",
        "account_rune_slot_configurations",
        ["category"],
    )

    op.create_table(
        "build_unknown_rune_slots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("build_id", sa.Integer(), sa.ForeignKey("builds.id", ondelete="CASCADE"), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("slot_index", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        *timestamps(),
        sa.CheckConstraint(
            "category IN ('Enhancement', 'Ability', 'Blessing', 'Etched')",
            name="ck_build_unknown_rune_slots_category",
        ),
        sa.CheckConstraint("slot_index > 0", name="ck_build_unknown_rune_slots_index_positive"),
        sa.UniqueConstraint(
            "build_id",
            "category",
            "slot_index",
            name="uq_build_unknown_rune_slots_identity",
        ),
    )
    op.create_index("ix_build_unknown_rune_slots_build_id", "build_unknown_rune_slots", ["build_id"])
    op.create_index("ix_build_unknown_rune_slots_category", "build_unknown_rune_slots", ["category"])


def downgrade() -> None:
    op.drop_index("ix_build_unknown_rune_slots_category", table_name="build_unknown_rune_slots")
    op.drop_index("ix_build_unknown_rune_slots_build_id", table_name="build_unknown_rune_slots")
    op.drop_table("build_unknown_rune_slots")
    op.drop_index(
        "ix_account_rune_slot_configurations_category",
        table_name="account_rune_slot_configurations",
    )
    op.drop_index(
        "ix_account_rune_slot_configurations_account_id",
        table_name="account_rune_slot_configurations",
    )
    op.drop_table("account_rune_slot_configurations")
    with op.batch_alter_table("builds") as batch:
        batch.drop_index("ix_builds_status")
        batch.drop_constraint("ck_builds_confidence", type_="check")
        batch.drop_constraint("ck_builds_status", type_="check")
        batch.drop_column("confidence")
        batch.drop_column("status")
