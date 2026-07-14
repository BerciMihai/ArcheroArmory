"""Separate the global rune catalog from account-owned runes.

Revision ID: 20260714_0003
Revises: 20260714_0002
"""
from collections.abc import Sequence
import re

from alembic import op
import sqlalchemy as sa


revision: str = "20260714_0003"
down_revision: str | None = "20260714_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "rune"


def timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
    ]


def upgrade() -> None:
    connection = op.get_bind()
    op.rename_table("runes", "legacy_runes_v2")
    op.rename_table("build_runes", "legacy_build_runes_v2")
    op.drop_index("ix_runes_name", table_name="legacy_runes_v2")
    op.drop_index("ix_runes_category", table_name="legacy_runes_v2")
    op.drop_index("ix_runes_rarity", table_name="legacy_runes_v2")

    op.create_table(
        "rune_definitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("canonical_name", sa.String(120), nullable=False),
        sa.Column("slug", sa.String(160), nullable=False),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("icon_key", sa.String(100), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("introduced_in_version", sa.String(50), nullable=True),
        sa.Column("deprecated_in_version", sa.String(50), nullable=True),
        *timestamps(),
        sa.CheckConstraint(
            "category IN ('Enhancement', 'Ability', 'Blessing', 'Etched')",
            name="ck_rune_definitions_category",
        ),
        sa.UniqueConstraint("category", "canonical_name", name="uq_rune_definitions_category_name"),
        sa.UniqueConstraint("slug", name="uq_rune_definitions_slug"),
    )
    op.create_index("ix_rune_definitions_canonical_name", "rune_definitions", ["canonical_name"])
    op.create_index("ix_rune_definitions_slug", "rune_definitions", ["slug"])
    op.create_index("ix_rune_definitions_category", "rune_definitions", ["category"])
    op.create_table(
        "rune_tiers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("rune_definition_id", sa.Integer(), sa.ForeignKey("rune_definitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rarity", sa.String(50), nullable=False),
        sa.Column("effect_text", sa.Text(), nullable=True),
        sa.Column("effect_data_json", sa.Text(), nullable=True),
        *timestamps(),
        sa.UniqueConstraint("rune_definition_id", "rarity", name="uq_rune_tiers_definition_rarity"),
    )
    op.create_index("ix_rune_tiers_rune_definition_id", "rune_tiers", ["rune_definition_id"])
    op.create_table(
        "account_runes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("account_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rune_definition_id", sa.Integer(), sa.ForeignKey("rune_definitions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("rarity", sa.String(50), nullable=False),
        sa.Column("enhancement_level", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("equipped", sa.Boolean(), nullable=False),
        sa.Column("equipped_slot", sa.String(80), nullable=True),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("detection_confidence", sa.Float(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        *timestamps(),
        sa.UniqueConstraint(
            "account_id",
            "rune_definition_id",
            "rarity",
            "enhancement_level",
            name="uq_account_runes_identity",
        ),
    )
    op.create_index("ix_account_runes_account_id", "account_runes", ["account_id"])
    op.create_index("ix_account_runes_rune_definition_id", "account_runes", ["rune_definition_id"])
    op.create_index("ix_account_runes_rarity", "account_runes", ["rarity"])
    op.create_table(
        "build_runes",
        sa.Column("build_id", sa.Integer(), sa.ForeignKey("builds.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("account_rune_id", sa.Integer(), sa.ForeignKey("account_runes.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("slot_label", sa.String(80), nullable=True),
    )
    op.create_table(
        "import_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("account_id", sa.Integer(), sa.ForeignKey("account_profiles.id", ondelete="CASCADE"), nullable=False),
        sa.Column("input_type", sa.String(50), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("file_hash", sa.String(128), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        *timestamps(),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'rejected', 'ambiguous')", name="ck_import_sessions_status"),
    )
    op.create_index("ix_import_sessions_account_id", "import_sessions", ["account_id"])
    op.create_index("ix_import_sessions_file_hash", "import_sessions", ["file_hash"])
    op.create_table(
        "import_candidates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("import_session_id", sa.Integer(), sa.ForeignKey("import_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rune_definition_id", sa.Integer(), sa.ForeignKey("rune_definitions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("detected_name", sa.String(120), nullable=True),
        sa.Column("detected_category", sa.String(30), nullable=True),
        sa.Column("detected_rarity", sa.String(50), nullable=True),
        sa.Column("detected_enhancement_level", sa.Integer(), nullable=True),
        sa.Column("detected_equipped", sa.Boolean(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("frame_timestamp_ms", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("reviewer_notes", sa.Text(), nullable=True),
        *timestamps(),
        sa.CheckConstraint("status IN ('pending', 'accepted', 'rejected', 'ambiguous')", name="ck_import_candidates_status"),
    )
    op.create_index("ix_import_candidates_import_session_id", "import_candidates", ["import_session_id"])
    op.create_index("ix_import_candidates_rune_definition_id", "import_candidates", ["rune_definition_id"])

    profile_id = connection.execute(sa.text("SELECT id FROM account_profiles ORDER BY id LIMIT 1")).scalar()
    if profile_id is None:
        connection.execute(
            sa.text(
                "INSERT INTO account_profiles (display_name, power, current_goal, notes, created_at, updated_at) "
                "VALUES ('Local Account', NULL, NULL, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            )
        )
        profile_id = connection.execute(sa.text("SELECT id FROM account_profiles ORDER BY id LIMIT 1")).scalar_one()

    old_runes = connection.execute(sa.text("SELECT * FROM legacy_runes_v2 ORDER BY id")).mappings().all()
    used_slugs: set[str] = set()
    definition_ids: dict[tuple[str, str], int] = {}
    for row in old_runes:
        key = (row["category"], row["name"])
        definition_id = definition_ids.get(key)
        if definition_id is None:
            base_slug = slugify(row["name"])
            slug = base_slug
            if slug in used_slugs:
                slug = f"{base_slug}-{slugify(row['category'])}"
            suffix = 2
            while slug in used_slugs:
                slug = f"{base_slug}-{suffix}"
                suffix += 1
            used_slugs.add(slug)
            result = connection.execute(
                sa.text(
                    "INSERT INTO rune_definitions "
                    "(canonical_name, slug, category, description, icon_key, active, introduced_in_version, deprecated_in_version, created_at, updated_at) "
                    "VALUES (:name, :slug, :category, NULL, NULL, 1, NULL, NULL, :created_at, :updated_at)"
                ),
                {"name": row["name"], "slug": slug, "category": row["category"], "created_at": row["created_at"], "updated_at": row["updated_at"]},
            )
            definition_id = result.lastrowid
            definition_ids[key] = definition_id
        connection.execute(
            sa.text(
                "INSERT OR IGNORE INTO rune_tiers "
                "(rune_definition_id, rarity, effect_text, effect_data_json, created_at, updated_at) "
                "VALUES (:definition_id, :rarity, :effect_text, NULL, :created_at, :updated_at)"
            ),
            {"definition_id": definition_id, "rarity": row["rarity"], "effect_text": row["effect_text"], "created_at": row["created_at"], "updated_at": row["updated_at"]},
        )
        connection.execute(
            sa.text(
                "INSERT INTO account_runes "
                "(id, account_id, rune_definition_id, rarity, enhancement_level, quantity, equipped, equipped_slot, verified, detection_confidence, notes, created_at, updated_at) "
                "VALUES (:id, :account_id, :definition_id, :rarity, :enhancement_level, :quantity, :equipped, :equipped_slot, :verified, NULL, :notes, :created_at, :updated_at)"
            ),
            {**dict(row), "account_id": profile_id, "definition_id": definition_id},
        )

    connection.execute(
        sa.text(
            "INSERT INTO build_runes (build_id, account_rune_id, slot_label) "
            "SELECT build_id, rune_id, slot_label FROM legacy_build_runes_v2"
        )
    )
    new_count = connection.execute(sa.text("SELECT COUNT(*) FROM account_runes")).scalar_one()
    old_count = len(old_runes)
    if new_count != old_count:
        raise RuntimeError(f"Rune migration count mismatch: source={old_count}, account_runes={new_count}")
    old_link_count = connection.execute(sa.text("SELECT COUNT(*) FROM legacy_build_runes_v2")).scalar_one()
    new_link_count = connection.execute(sa.text("SELECT COUNT(*) FROM build_runes")).scalar_one()
    if new_link_count != old_link_count:
        raise RuntimeError(f"Build rune migration count mismatch: source={old_link_count}, migrated={new_link_count}")


def downgrade() -> None:
    connection = op.get_bind()
    # Preserve catalog-created inventory entries where the old category/name
    # uniqueness permits it. Original v2 rows already remain in legacy tables.
    connection.execute(
        sa.text(
            """INSERT INTO legacy_runes_v2
            (name, category, rarity, enhancement_level, quantity, equipped, equipped_slot,
             effect_text, notes, verified, created_at, updated_at)
            SELECT d.canonical_name, d.category, ar.rarity, ar.enhancement_level, ar.quantity,
                   ar.equipped, ar.equipped_slot,
                   (SELECT rt.effect_text FROM rune_tiers rt
                    WHERE rt.rune_definition_id = d.id AND rt.rarity = ar.rarity LIMIT 1),
                   ar.notes, ar.verified, ar.created_at, ar.updated_at
            FROM account_runes ar JOIN rune_definitions d ON d.id = ar.rune_definition_id
            WHERE NOT EXISTS (
                SELECT 1 FROM legacy_runes_v2 lr
                WHERE lr.category = d.category AND lr.name = d.canonical_name
            )
            GROUP BY d.category, d.canonical_name"""
        )
    )
    connection.execute(
        sa.text(
            """INSERT OR IGNORE INTO legacy_build_runes_v2 (build_id, rune_id, slot_label)
            SELECT br.build_id, lr.id, br.slot_label
            FROM build_runes br
            JOIN account_runes ar ON ar.id = br.account_rune_id
            JOIN rune_definitions d ON d.id = ar.rune_definition_id
            JOIN legacy_runes_v2 lr ON lr.category = d.category AND lr.name = d.canonical_name"""
        )
    )

    op.drop_index("ix_import_candidates_rune_definition_id", table_name="import_candidates")
    op.drop_index("ix_import_candidates_import_session_id", table_name="import_candidates")
    op.drop_table("import_candidates")
    op.drop_index("ix_import_sessions_file_hash", table_name="import_sessions")
    op.drop_index("ix_import_sessions_account_id", table_name="import_sessions")
    op.drop_table("import_sessions")
    op.drop_table("build_runes")
    op.drop_index("ix_account_runes_rarity", table_name="account_runes")
    op.drop_index("ix_account_runes_rune_definition_id", table_name="account_runes")
    op.drop_index("ix_account_runes_account_id", table_name="account_runes")
    op.drop_table("account_runes")
    op.drop_index("ix_rune_tiers_rune_definition_id", table_name="rune_tiers")
    op.drop_table("rune_tiers")
    op.drop_index("ix_rune_definitions_category", table_name="rune_definitions")
    op.drop_index("ix_rune_definitions_slug", table_name="rune_definitions")
    op.drop_index("ix_rune_definitions_canonical_name", table_name="rune_definitions")
    op.drop_table("rune_definitions")

    op.rename_table("legacy_runes_v2", "runes")
    op.rename_table("legacy_build_runes_v2", "build_runes")
    op.create_index("ix_runes_name", "runes", ["name"])
    op.create_index("ix_runes_category", "runes", ["category"])
    op.create_index("ix_runes_rarity", "runes", ["rarity"])
