"""Replace the Archero 1 demo schema with real Archero 2 inventory models.

Revision ID: 20260714_0002
Revises: 20260714_0001
"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20260714_0002"
down_revision: str | None = "20260714_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEMO_HEROES = "'Helix', 'Melinda', 'Wukong', 'Meowgik'"
DEMO_BUILDS = "'Boss Melter', 'Expedition'"
DEMO_ITEMS = (
    "'Antiquated Sword', 'Bright Robe', 'Dragon Ring', "
    "'Power Rune', 'Courage Rune', 'Luck Rune', "
    "'Holy Grail', 'Ancient Coin', 'Laser Bat', 'Flaming Ghost', 'Elf'"
)


def timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
    ]


def upgrade() -> None:
    # Keep the published v1 schema intact for recovery/downgrade, while the
    # application moves to clean domain tables. Known automatic demo records
    # are deliberately not copied into the new live schema.
    op.rename_table("heroes", "legacy_heroes")
    op.rename_table("collection_items", "legacy_collection_items")
    op.rename_table("builds", "legacy_builds")
    op.drop_index("ix_heroes_name", table_name="legacy_heroes")
    op.drop_index("ix_collection_items_category", table_name="legacy_collection_items")
    op.drop_index("ix_collection_items_name", table_name="legacy_collection_items")

    op.create_table(
        "account_profiles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("power", sa.Integer(), nullable=True),
        sa.Column("current_goal", sa.String(200), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        *timestamps(),
    )
    op.create_table(
        "heroes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("level", sa.Integer(), nullable=True),
        sa.Column("rarity", sa.String(50), nullable=True),
        sa.Column("stars", sa.Integer(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        *timestamps(),
    )
    op.create_index("ix_heroes_name", "heroes", ["name"], unique=True)
    op.create_table(
        "runes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("rarity", sa.String(50), nullable=False),
        sa.Column("enhancement_level", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("equipped", sa.Boolean(), nullable=False),
        sa.Column("equipped_slot", sa.String(80), nullable=True),
        sa.Column("effect_text", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False),
        *timestamps(),
        sa.CheckConstraint(
            "category IN ('Enhancement', 'Ability', 'Blessing', 'Etched')",
            name="ck_runes_category",
        ),
        sa.UniqueConstraint("category", "name", name="uq_runes_category_name"),
    )
    op.create_index("ix_runes_name", "runes", ["name"])
    op.create_index("ix_runes_category", "runes", ["category"])
    op.create_index("ix_runes_rarity", "runes", ["rarity"])
    op.create_table(
        "equipment",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("slot", sa.String(80), nullable=False),
        sa.Column("set_name", sa.String(100), nullable=True),
        sa.Column("rarity", sa.String(50), nullable=False),
        sa.Column("enhancement_level", sa.Integer(), nullable=False),
        sa.Column("item_level", sa.Integer(), nullable=True),
        sa.Column("equipped", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False),
        *timestamps(),
    )
    op.create_index("ix_equipment_name", "equipment", ["name"])
    op.create_index("ix_equipment_slot", "equipment", ["slot"])
    op.create_index("ix_equipment_rarity", "equipment", ["rarity"])
    op.create_table(
        "relics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("rarity", sa.String(50), nullable=True),
        sa.Column("level", sa.Integer(), nullable=True),
        sa.Column("equipped", sa.Boolean(), nullable=False),
        sa.Column("effect_text", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False),
        *timestamps(),
    )
    op.create_index("ix_relics_name", "relics", ["name"], unique=True)
    op.create_table(
        "pets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("species", sa.String(80), nullable=True),
        sa.Column("rarity", sa.String(50), nullable=True),
        sa.Column("level", sa.Integer(), nullable=True),
        sa.Column("equipped", sa.Boolean(), nullable=False),
        sa.Column("effect_text", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False),
        *timestamps(),
    )
    op.create_index("ix_pets_name", "pets", ["name"], unique=True)
    op.create_table(
        "builds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("purpose", sa.String(100), nullable=False),
        sa.Column("hero_id", sa.Integer(), sa.ForeignKey("heroes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        *timestamps(),
    )
    op.create_index("ix_builds_hero_id", "builds", ["hero_id"])
    op.create_table(
        "build_runes",
        sa.Column("build_id", sa.Integer(), sa.ForeignKey("builds.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("rune_id", sa.Integer(), sa.ForeignKey("runes.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("slot_label", sa.String(80), nullable=True),
    )
    op.create_table(
        "build_equipment",
        sa.Column("build_id", sa.Integer(), sa.ForeignKey("builds.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("equipment_id", sa.Integer(), sa.ForeignKey("equipment.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("slot_label", sa.String(80), nullable=True),
    )
    op.create_table(
        "build_relics",
        sa.Column("build_id", sa.Integer(), sa.ForeignKey("builds.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("relic_id", sa.Integer(), sa.ForeignKey("relics.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("slot_label", sa.String(80), nullable=True),
    )
    op.create_table(
        "build_pets",
        sa.Column("build_id", sa.Integer(), sa.ForeignKey("builds.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("pet_id", sa.Integer(), sa.ForeignKey("pets.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("slot_label", sa.String(80), nullable=True),
    )

    op.execute(
        sa.text(
            f"""INSERT INTO heroes
                (id, name, level, rarity, stars, active, notes, created_at, updated_at)
                SELECT id, name, level, rarity, NULL, 0, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                FROM legacy_heroes WHERE name NOT IN ({DEMO_HEROES})"""
        )
    )
    op.execute(
        sa.text(
            """INSERT INTO heroes
                (name, level, rarity, stars, active, notes, created_at, updated_at)
                SELECT 'Thor', NULL, NULL, NULL, 1, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                WHERE NOT EXISTS (SELECT 1 FROM heroes WHERE name = 'Thor')"""
        )
    )
    op.execute(sa.text("UPDATE heroes SET active = CASE WHEN name = 'Thor' THEN 1 ELSE 0 END"))
    op.execute(
        sa.text(
            f"""INSERT INTO equipment
                (id, name, slot, set_name, rarity, enhancement_level, item_level, equipped, notes, verified, created_at, updated_at)
                SELECT id, name, 'Unknown (migrated)', NULL, rarity, 0, level, equipped, notes, 0,
                       CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                FROM legacy_collection_items
                WHERE category = 'equipment' AND name NOT IN ({DEMO_ITEMS})"""
        )
    )
    op.execute(
        sa.text(
            f"""INSERT INTO relics
                (id, name, rarity, level, equipped, effect_text, notes, verified, created_at, updated_at)
                SELECT id, name, rarity, level, equipped, NULL, notes, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                FROM legacy_collection_items
                WHERE category = 'relics' AND name NOT IN ({DEMO_ITEMS})"""
        )
    )
    op.execute(
        sa.text(
            f"""INSERT INTO pets
                (id, name, species, rarity, level, equipped, effect_text, notes, verified, created_at, updated_at)
                SELECT id, name, NULL, rarity, level, equipped, NULL, notes, 0, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
                FROM legacy_collection_items
                WHERE category = 'pets' AND name NOT IN ({DEMO_ITEMS})"""
        )
    )
    op.execute(
        sa.text(
            f"""INSERT INTO builds
                (id, name, purpose, hero_id, notes, created_at, updated_at)
                SELECT b.id, b.name, b.purpose, b.hero_id, b.notes, CURRENT_TIMESTAMP, b.updated_at
                FROM legacy_builds b JOIN heroes h ON h.id = b.hero_id
                WHERE b.name NOT IN ({DEMO_BUILDS})"""
        )
    )


def downgrade() -> None:
    op.drop_table("build_pets")
    op.drop_table("build_relics")
    op.drop_table("build_equipment")
    op.drop_table("build_runes")
    op.drop_index("ix_builds_hero_id", table_name="builds")
    op.drop_table("builds")
    op.drop_index("ix_pets_name", table_name="pets")
    op.drop_table("pets")
    op.drop_index("ix_relics_name", table_name="relics")
    op.drop_table("relics")
    op.drop_index("ix_equipment_rarity", table_name="equipment")
    op.drop_index("ix_equipment_slot", table_name="equipment")
    op.drop_index("ix_equipment_name", table_name="equipment")
    op.drop_table("equipment")
    op.drop_index("ix_runes_rarity", table_name="runes")
    op.drop_index("ix_runes_category", table_name="runes")
    op.drop_index("ix_runes_name", table_name="runes")
    op.drop_table("runes")
    op.drop_index("ix_heroes_name", table_name="heroes")
    op.drop_table("heroes")
    op.drop_table("account_profiles")

    op.rename_table("legacy_heroes", "heroes")
    op.rename_table("legacy_collection_items", "collection_items")
    op.rename_table("legacy_builds", "builds")
    op.create_index("ix_heroes_name", "heroes", ["name"], unique=True)
    op.create_index("ix_collection_items_category", "collection_items", ["category"])
    op.create_index("ix_collection_items_name", "collection_items", ["name"])
