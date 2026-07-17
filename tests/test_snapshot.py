import json

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import AccountProfile, AccountRune, Build, BuildRune, Hero, RuneDefinition
from app.snapshot import create_snapshot, import_snapshot, load_snapshot, validate_snapshot, write_snapshot


def test_snapshot_export_import_round_trip(db_session, tmp_path):
    thor = db_session.scalar(select(Hero).where(Hero.name == "Thor"))
    account = db_session.scalar(select(AccountProfile))
    definition = RuneDefinition(canonical_name="Storm Mark", slug="storm-mark", category="Etched")
    db_session.add(definition)
    db_session.flush()
    rune = AccountRune(account_id=account.id, rune_definition_id=definition.id, rarity="Epic", enhancement_level=2, verified=True)
    db_session.add(rune)
    db_session.flush()
    db_session.add(Build(name="Storm", purpose="Testing", hero_id=thor.id, rune_links=[BuildRune(account_rune_id=rune.id, slot_label="Etched 1")]))
    db_session.commit()
    path = tmp_path / "snapshot.json"
    assert write_snapshot(db_session, path) is True
    assert write_snapshot(db_session, path) is False
    payload = load_snapshot(path)
    assert payload["account_runes"][0]["rune_slug"] == "storm-mark"
    assert "description" not in payload["account_runes"][0]

    target_engine = create_engine(f"sqlite:///{tmp_path / 'import.db'}")
    Base.metadata.create_all(target_engine)
    with Session(target_engine) as target:
        counts = import_snapshot(target, payload)
        assert counts["builds"] == 1
        assert create_snapshot(target) == payload
    target_engine.dispose()


def test_snapshot_import_dry_run_does_not_write(db_session, tmp_path):
    payload = create_snapshot(db_session)
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    before = db_session.scalar(select(Hero).where(Hero.name == "Thor"))
    counts = import_snapshot(db_session, load_snapshot(path), dry_run=True)
    assert counts["heroes"] == 1
    assert db_session.get(Hero, before.id) is before


def test_v1_snapshot_is_upgraded_backwards_compatibly():
    timestamp = "2026-01-01T00:00:00Z"
    old = {
        "schema_version": 1,
        "account_profile": None,
        "heroes": [{"id": 1, "name": "Thor", "level": None, "rarity": None, "stars": None, "active": True, "notes": None, "created_at": timestamp, "updated_at": timestamp}],
        "equipment": [],
        "runes": [{"id": 7, "name": "Storm Mark", "category": "Etched", "rarity": "Epic", "enhancement_level": 2, "quantity": 1, "equipped": True, "equipped_slot": "Etched 1", "effect_text": "Legacy effect", "notes": None, "verified": True, "created_at": timestamp, "updated_at": timestamp}],
        "relics": [],
        "pets": [],
        "builds": [{"id": 3, "name": "Legacy", "purpose": "Test", "hero_id": 1, "notes": None, "runes": [{"rune_id": 7, "slot_label": "Etched 1"}], "equipment": [], "relics": [], "pets": [], "created_at": timestamp, "updated_at": timestamp}],
    }
    upgraded = validate_snapshot(old)
    assert upgraded["schema_version"] == 6
    assert upgraded["account_runes"][0]["enchantment_inventory_status"] == "unknown"
    assert upgraded["account_runes"][0]["rune_slug"] == "storm-mark"
    assert upgraded["account_runes"][0]["evolution_stage_key"] == "epic-plus-2"
    assert upgraded["account_runes"][0]["evolution_level"] == 6
    assert upgraded["builds"][0]["runes"] == [{"account_rune_id": 7, "slot_label": "Etched 1"}]
    assert upgraded["builds"][0]["status"] == "draft"
    assert upgraded["builds"][0]["unknown_rune_slots"] == []
