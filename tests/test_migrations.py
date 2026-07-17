import os
import sqlite3
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def run_alembic(database: Path, *args: str):
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{database.as_posix()}"
    result = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stderr


def test_alembic_upgrade_on_clean_database(tmp_path):
    database = tmp_path / "alembic-clean.db"
    run_alembic(database, "upgrade", "head")
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT name FROM heroes").fetchall() == [("Thor",)]
        assert connection.execute("SELECT display_name FROM account_profiles").fetchall() == [("Local Account",)]
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "20260717_0010"
        assert connection.execute("SELECT evolution_level, display_name FROM rune_evolution_stages ORDER BY evolution_level LIMIT 7").fetchall() == [(1, "Normal"), (2, "Fine"), (3, "Rare"), (4, "Epic"), (5, "Epic +1"), (6, "Epic +2"), (7, "Legendary")]
        assert connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='rune_base_stats'").fetchone()
        assert connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='rune_enchantments'").fetchone()
        assert connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='rune_icon_metadata'").fetchone()
        assert connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='account_rune_slot_configurations'").fetchone()
        assert connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='build_unknown_rune_slots'").fetchone()
        assert connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='account_rune_enchantments'").fetchone()
        assert connection.execute("SELECT enchantment_inventory_status FROM account_runes").fetchall() == []


def test_existing_rune_and_build_association_migration_round_trip(tmp_path):
    database = tmp_path / "alembic-existing.db"
    run_alembic(database, "upgrade", "20260714_0002")
    with sqlite3.connect(database) as connection:
        thor_id = connection.execute("SELECT id FROM heroes WHERE name='Thor'").fetchone()[0]
        connection.execute("INSERT INTO account_profiles (display_name, created_at, updated_at) VALUES ('Migrated Account', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
        connection.execute("INSERT INTO runes (id, name, category, rarity, enhancement_level, quantity, equipped, equipped_slot, effect_text, notes, verified, created_at, updated_at) VALUES (42, 'Legacy Bolt', 'Ability', 'Epic', 2, 2, 1, 'Ability 1', 'Legacy effect', 'Keep me', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
        connection.execute("INSERT INTO builds (id, name, purpose, hero_id, notes, created_at, updated_at) VALUES (17, 'Legacy Build', 'Migration test', ?, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)", (thor_id,))
        connection.execute("INSERT INTO build_runes (build_id, rune_id, slot_label) VALUES (17, 42, 'Primary')")
        connection.commit()

    run_alembic(database, "upgrade", "head")
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT canonical_name, slug, category FROM rune_definitions").fetchall() == [("Legacy Bolt", "legacy-bolt", "Ability")]
        assert connection.execute("SELECT a.id, s.evolution_level, s.display_name, a.quantity, a.equipped, a.equipped_slot, a.verified, a.notes FROM account_runes a JOIN rune_evolution_stages s ON s.id=a.evolution_stage_id").fetchall() == [(42, 6, "Epic +2", 2, 1, "Ability 1", 1, "Keep me")]
        assert connection.execute("SELECT build_id, account_rune_id, slot_label FROM build_runes").fetchall() == [(17, 42, "Primary")]
        assert connection.execute("SELECT status, confidence FROM builds WHERE id=17").fetchone() == ("draft", None)

    run_alembic(database, "downgrade", "20260714_0002")
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT name, category, rarity FROM runes WHERE id=42").fetchone() == ("Legacy Bolt", "Ability", "Epic")
        assert connection.execute("SELECT build_id, rune_id, slot_label FROM build_runes").fetchall() == [(17, 42, "Primary")]
    run_alembic(database, "upgrade", "head")
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM account_runes").fetchone()[0] == 1
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "20260717_0010"
