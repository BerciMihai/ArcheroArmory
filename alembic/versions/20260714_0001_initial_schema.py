"""Initial ArcheroArmory schema."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20260714_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table("heroes", sa.Column("id", sa.Integer(), nullable=False), sa.Column("name", sa.String(80), nullable=False), sa.Column("level", sa.Integer(), nullable=False), sa.Column("rarity", sa.String(30), nullable=False), sa.Column("element", sa.String(30), nullable=False), sa.Column("active", sa.Boolean(), nullable=False), sa.PrimaryKeyConstraint("id"))
    op.create_index(op.f("ix_heroes_name"), "heroes", ["name"], unique=True)
    op.create_table("collection_items", sa.Column("id", sa.Integer(), nullable=False), sa.Column("category", sa.String(30), nullable=False), sa.Column("name", sa.String(100), nullable=False), sa.Column("rarity", sa.String(30), nullable=False), sa.Column("level", sa.Integer(), nullable=False), sa.Column("equipped", sa.Boolean(), nullable=False), sa.Column("notes", sa.Text(), nullable=True), sa.PrimaryKeyConstraint("id"))
    op.create_index(op.f("ix_collection_items_category"), "collection_items", ["category"], unique=False)
    op.create_index(op.f("ix_collection_items_name"), "collection_items", ["name"], unique=False)
    op.create_table("builds", sa.Column("id", sa.Integer(), nullable=False), sa.Column("name", sa.String(100), nullable=False), sa.Column("hero_id", sa.Integer(), nullable=False), sa.Column("purpose", sa.String(100), nullable=False), sa.Column("notes", sa.Text(), nullable=True), sa.Column("updated_at", sa.DateTime(), nullable=False), sa.ForeignKeyConstraint(["hero_id"], ["heroes.id"]), sa.PrimaryKeyConstraint("id"), sa.UniqueConstraint("name"))


def downgrade() -> None:
    op.drop_table("builds")
    op.drop_index(op.f("ix_collection_items_name"), table_name="collection_items")
    op.drop_index(op.f("ix_collection_items_category"), table_name="collection_items")
    op.drop_table("collection_items")
    op.drop_index(op.f("ix_heroes_name"), table_name="heroes")
    op.drop_table("heroes")
