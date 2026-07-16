"""Track catalog effect completeness and source revisions.

Revision ID: 20260714_0005
Revises: 20260714_0004
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260714_0005"
down_revision: str | None = "20260714_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("rune_definitions") as batch:
        batch.add_column(
            sa.Column(
                "effect_data_status",
                sa.String(40),
                server_default="pending_detailed_import",
                nullable=False,
            )
        )
        batch.create_index("ix_rune_definitions_effect_data_status", ["effect_data_status"])
    with op.batch_alter_table("catalog_source_records") as batch:
        batch.add_column(sa.Column("source_revision", sa.String(100), nullable=True))
        batch.add_column(sa.Column("source_last_edited", sa.DateTime(), nullable=True))
        batch.create_index("ix_catalog_source_records_source_revision", ["source_revision"])


def downgrade() -> None:
    with op.batch_alter_table("catalog_source_records") as batch:
        batch.drop_index("ix_catalog_source_records_source_revision")
        batch.drop_column("source_last_edited")
        batch.drop_column("source_revision")
    with op.batch_alter_table("rune_definitions") as batch:
        batch.drop_index("ix_rune_definitions_effect_data_status")
        batch.drop_column("effect_data_status")
