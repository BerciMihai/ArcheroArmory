from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, joinedload

from app.account.manifest import ManifestValidationError, import_manifest, load_manifest, validate_manifest
from app.builds.context import create_build_context, write_build_context
from app.catalog.game_vault_offline import apply_offline_import, normalize_offline_report
from app.database import Base
from app.models import (
    AccountProfile,
    AccountRune,
    Build,
    BuildRune,
    Hero,
    RuneDefinition,
)
from app.snapshot import create_snapshot, import_snapshot, load_snapshot, write_snapshot


ROOT = Path(__file__).parents[1]
MANIFEST = ROOT / "shared" / "import_manifests" / "boszmeg-runes-2026-07-16.json"
CATALOG = ROOT / "catalog" / "bootstrap" / "game_vault_offline_candidates_1848.json"
EXPECTED_CATEGORIES = {"Ability": 13, "Blessing": 7, "Enhancement": 13, "Etched": 5}
EXPECTED_STAGES = {"Epic": 1, "Epic +2": 5, "Legendary": 29, "Legendary +1": 1, "Rare": 2}


def seed_catalog(db_session: Session) -> None:
    apply_offline_import(db_session, normalize_offline_report(CATALOG))


def test_manifest_validation_and_verified_inventory_shape(db_session):
    seed_catalog(db_session)
    payload = load_manifest(MANIFEST)
    assert payload["schema_version"] == 3
    assert len(payload["runes"]) == 38
    assert len({item["slug"] for item in payload["runes"]}) == 38
    definitions = {
        item.slug: item
        for item in db_session.scalars(
            select(RuneDefinition).where(RuneDefinition.slug.in_([item["slug"] for item in payload["runes"]]))
        )
    }
    assert len(definitions) == 38
    assert Counter(definitions[item["slug"]].category for item in payload["runes"]) == Counter(EXPECTED_CATEGORIES)
    assert Counter(item["evolution_stage_key"] for item in payload["runes"]) == Counter({"epic": 1, "epic-plus-2": 5, "legendary": 29, "legendary-plus-1": 1, "rare": 2})
    assert sum(item["equipped"] for item in payload["runes"]) == 12
    assert {item["category"]: item["unlocked_slots"] for item in payload["slot_configuration"]} == {
        "Enhancement": 4,
        "Ability": 4,
        "Blessing": 2,
        "Etched": 2,
    }
    observed = payload["observed_equipped_snapshot"]
    assert observed["status"] == "validated"
    assert observed["confidence"] == "high"
    assert observed["completeness"] == "12/12"
    assert observed["unidentified_slots"] == []
    assert observed["consistency_warning"] is None
    assert {item["slug"] for item in payload["runes"] if item["slug"] in {"frostshock-seal", "sprite-link", "star-of-fury", "healing-sprite", "plant-summon"}} == {"frostshock-seal", "sprite-link", "star-of-fury", "healing-sprite", "plant-summon"}
    assert next(item for item in payload["runes"] if item["slug"] == "frostshock-seal")["equipped_slot"] == "4"
    assert next(item for item in payload["runes"] if item["slug"] == "star-of-fury")["equipped_slot"] == "1"
    revive = next(item for item in payload["runes"] if item["slug"] == "revive")
    assert (revive["evolution_level"], revive["equipped"], revive["equipped_slot"]) == (6, True, "2")
    assert next(item for item in payload["runes"] if item["slug"] == "rootguard")["evolution_level"] == 8
    pulsing = next(item for item in payload["runes"] if item["slug"] == "pulsing-orb")
    assert (pulsing["evolution_stage_key"], pulsing["evolution_level"]) == ("epic-plus-2", 6)


def test_manifest_rejects_duplicate_and_unknown_slugs_before_writing(db_session):
    seed_catalog(db_session)
    payload = load_manifest(MANIFEST)
    duplicate = json.loads(json.dumps(payload))
    duplicate["runes"].append(dict(duplicate["runes"][0]))
    with pytest.raises(ManifestValidationError, match="Duplicate rune slug"):
        validate_manifest(duplicate)

    unknown = json.loads(json.dumps(payload))
    unknown["runes"][-1]["slug"] = "not-in-the-catalog"
    before = db_session.scalar(select(func.count()).select_from(AccountRune))
    with pytest.raises(ManifestValidationError, match="Unknown catalog rune slugs"):
        import_manifest(db_session, unknown, dry_run=False)
    assert db_session.scalar(select(func.count()).select_from(AccountRune)) == before


def test_dry_run_first_apply_and_idempotent_second_apply(db_session):
    seed_catalog(db_session)
    payload = load_manifest(MANIFEST)
    before = db_session.scalar(select(func.count()).select_from(AccountRune))
    dry_run = import_manifest(db_session, payload, dry_run=True)
    assert dry_run["manifest_runes"] == 38
    assert dry_run["runes_added"] == 38
    assert dry_run["category_counts"] == EXPECTED_CATEGORIES
    assert dry_run["evolution_stage_counts"] == EXPECTED_STAGES
    assert db_session.scalar(select(func.count()).select_from(AccountRune)) == before

    first = import_manifest(db_session, payload, dry_run=False)
    assert first["runes_added"] == 38
    assert first["slot_configurations_added"] == 4
    assert first["current_build_added"] == 1
    assert db_session.scalar(select(func.count()).select_from(AccountRune)) == 38
    second = import_manifest(db_session, payload, dry_run=False)
    assert second["runes_added"] == 0
    assert second["runes_updated"] == 0
    assert second["runes_unchanged"] == 38
    assert second["profile_unchanged"] == 1
    assert second["hero_unchanged"] == 1
    assert second["slot_configurations_unchanged"] == 4
    assert second["current_build_unchanged"] == 1


def test_current_33_rune_state_adds_exactly_five_and_preserves_ids_and_build_links(db_session):
    seed_catalog(db_session)
    complete = load_manifest(MANIFEST)
    additions = {"frostshock-seal", "sprite-link", "star-of-fury", "healing-sprite", "plant-summon"}
    current = json.loads(json.dumps(complete))
    current["runes"] = [item for item in current["runes"] if item["slug"] not in additions]
    revive = next(item for item in current["runes"] if item["slug"] == "revive")
    revive.update(equipped=False, equipped_slot=None, notes=None)
    current["observed_equipped_snapshot"] = {
        "name": "Current Equipped",
        "status": "draft",
        "confidence": "medium",
        "occupied_slots": 12,
        "completeness": "9/12 identified",
        "consistency_warning": "Expected 12 equipped runes from observed slot occupancy, but only 9 inventory records are currently identified as equipped",
        "identified_rune_slugs": ["spin-spd-up", "sharp-arrow", "giant-meteor", "guardian", "arrow-rain", "frostshock-touch", "ring-of-agony", "arrow-of-echoes", "pulsing-orb"],
        "unidentified_slots": [
            {"category": "Enhancement", "slot_index": 4, "label": "Enhancement slot 4"},
            {"category": "Ability", "slot_index": 4, "label": "Ability slot 4"},
            {"category": "Blessing", "slot_index": 2, "label": "Blessing slot 2"},
        ],
    }
    import_manifest(db_session, current, dry_run=False)
    before = {
        item.rune_definition.slug: item.id
        for item in db_session.scalars(select(AccountRune).options(joinedload(AccountRune.rune_definition))).all()
    }
    arrow_id = before["arrow-of-echoes"]
    assert db_session.scalar(select(BuildRune).where(BuildRune.account_rune_id == arrow_id)) is not None

    report = import_manifest(db_session, complete, dry_run=False)
    after = {
        item.rune_definition.slug: item.id
        for item in db_session.scalars(select(AccountRune).options(joinedload(AccountRune.rune_definition))).all()
    }
    assert report["runes_added"] == 5
    assert additions == set(after) - set(before)
    assert all(after[slug] == rune_id for slug, rune_id in before.items())
    assert db_session.scalar(select(BuildRune).where(BuildRune.account_rune_id == arrow_id)) is not None
    build = db_session.scalar(select(Build).where(Build.name == "Current Equipped — 2026-07-14"))
    assert (build.status, build.confidence, len(build.rune_links), len(build.unknown_rune_slots)) == (
        "validated", "high", 12, 0
    )
    assert {link.slot_label for link in build.rune_links} == {
        "Enhancement 1", "Enhancement 2", "Enhancement 3", "Enhancement 4",
        "Ability 1", "Ability 2", "Ability 3", "Ability 4",
        "Blessing 1", "Blessing 2", "Etched 1", "Etched 2",
    }


def test_existing_rune_id_build_link_and_unlisted_inventory_are_preserved(db_session):
    seed_catalog(db_session)
    payload = load_manifest(MANIFEST)
    account = db_session.scalar(select(AccountProfile))
    hero = db_session.scalar(select(Hero).where(Hero.name == "Thor"))
    arrow = db_session.scalar(select(RuneDefinition).where(RuneDefinition.slug == "arrow-of-echoes"))
    extra_definition = db_session.scalar(select(RuneDefinition).where(RuneDefinition.slug == "elemental-domain"))
    owned = AccountRune(
        account_id=account.id,
        rune_definition_id=arrow.id,
        rarity="Rare",
        enhancement_level=0,
        quantity=3,
        equipped=False,
        verified=False,
    )
    extra = AccountRune(
        account_id=account.id,
        rune_definition_id=extra_definition.id,
        rarity="Epic",
        enhancement_level=0,
    )
    build = Build(name="Preserved build", purpose="Test", hero_id=hero.id)
    db_session.add_all([owned, extra, build])
    db_session.flush()
    original_id = owned.id
    db_session.add(BuildRune(build_id=build.id, account_rune_id=owned.id, slot_label="Etched"))
    db_session.commit()

    report = import_manifest(db_session, payload, dry_run=False)
    db_session.expire_all()
    updated = db_session.get(AccountRune, original_id)
    assert report["runes_updated"] == 1
    assert (updated.rarity, updated.enhancement_level, updated.quantity, updated.equipped, updated.verified) == (
        "Legendary",
        0,
        3,
        True,
        False,
    )
    assert db_session.scalar(select(BuildRune).where(BuildRune.account_rune_id == original_id)) is not None
    assert db_session.scalar(select(AccountRune).where(AccountRune.id == extra.id)) is not None
    assert db_session.scalar(select(func.count()).select_from(AccountRune)) == 39


def test_duplicate_account_runes_are_reported_as_ambiguous(db_session):
    seed_catalog(db_session)
    payload = load_manifest(MANIFEST)
    account = db_session.scalar(select(AccountProfile))
    definition = db_session.scalar(select(RuneDefinition).where(RuneDefinition.slug == "sharp-arrow"))
    db_session.add_all(
        [
            AccountRune(account_id=account.id, rune_definition_id=definition.id, rarity="Epic", enhancement_level=0),
            AccountRune(account_id=account.id, rune_definition_id=definition.id, rarity="Legendary", enhancement_level=0),
        ]
    )
    db_session.commit()
    with pytest.raises(ManifestValidationError, match="Ambiguous duplicate AccountRune"):
        import_manifest(db_session, payload, dry_run=False)
    assert db_session.scalar(select(func.count()).select_from(AccountRune)) == 2


def test_build_context_joins_catalog_data_and_is_deterministic(db_session, tmp_path):
    seed_catalog(db_session)
    import_manifest(db_session, load_manifest(MANIFEST), dry_run=False)
    payload = create_build_context(db_session)
    assert payload["account"] == {
        "display_name": "Boszmeg",
        "power": 1050000,
        "active_hero": "Thor",
        "catalog_revision": "1848",
    }
    assert len(payload["owned_runes"]) == 38
    current = payload["current_equipped_summary"]
    assert current["identified_count"] == 12
    assert current["observed_occupied_slots"] == 12
    assert current["current_capacity"] == 12
    assert current["completeness"] == "12/12 identified"
    assert current["status"] == "validated"
    assert current["confidence"] == "high"
    assert current["unidentified_slots"] == []
    assert current["consistency_warning"] is None
    assert current["slot_occupancy_by_category"] == {
        "Enhancement": {"identified": 4, "unidentified": 0, "occupied": 4, "unlocked_capacity": 4, "game_max_slots": 4},
        "Ability": {"identified": 4, "unidentified": 0, "occupied": 4, "unlocked_capacity": 4, "game_max_slots": 4},
        "Blessing": {"identified": 2, "unidentified": 0, "occupied": 2, "unlocked_capacity": 2, "game_max_slots": 2},
        "Etched": {"identified": 2, "unidentified": 0, "occupied": 2, "unlocked_capacity": 2, "game_max_slots": 3},
    }
    assert sum(len(items) for items in payload["catalog_alternatives"].values()) == 8
    assert all(not payload["catalog_alternatives"][category] for category in ("Enhancement", "Ability", "Blessing"))
    assert len(payload["catalog_alternatives"]["Etched"]) == 8
    arrow = next(item for item in payload["owned_runes"] if item["slug"] == "arrow-rain")
    assert arrow["rune_tier"]["evolution_stage_name"] == "Legendary"
    assert arrow["normalized_effects"]
    assert arrow["base_stats"]
    assert arrow["enchantments"]
    assert all(item["availability"] == "available" for item in arrow["enchantments"])
    assert arrow["source_attribution"] == ["Archero 2 Wiki and Guides — Game Vault community wiki"]

    output = tmp_path / "build-context.json"
    assert write_build_context(db_session, output) is True
    first = output.read_bytes()
    assert write_build_context(db_session, output) is False
    assert output.read_bytes() == first
    text = output.read_text(encoding="utf-8")
    for forbidden in ('"id"', "database_id", "C:\\", "/Users/", "100.67.", "tailscale", "DATABASE_URL"):
        assert forbidden not in text


def test_manifest_snapshot_round_trip_and_my_runes_ui(client, db_session, tmp_path, monkeypatch):
    seed_catalog(db_session)
    import_manifest(db_session, load_manifest(MANIFEST), dry_run=False)
    monkeypatch.setattr("app.main.DEFAULT_BUILD_CONTEXT_PATH", tmp_path / "ui-build-context.json")
    response = client.get("/runes")
    assert response.status_code == 200
    assert "38 / 46" in response.text
    assert "Equipped" in response.text
    assert "Arrow of Echoes" in response.text
    assert "Owned-stage effect" in response.text
    assert "Export build context" in response.text
    exported = client.post("/runes/export-build-context", headers={"HX-Request": "true"})
    assert exported.status_code == 200
    assert "Build context" in exported.text

    snapshot_path = tmp_path / "snapshot.json"
    assert write_snapshot(db_session, snapshot_path)
    payload = load_snapshot(snapshot_path)
    assert len(payload["account_runes"]) == 38
    assert len(payload["account_rune_slot_configurations"]) == 4
    assert payload["builds"][0]["status"] == "validated"
    assert payload["builds"][0]["confidence"] == "high"
    assert payload["builds"][0]["unknown_rune_slots"] == []
    assert {item["rune_slug"] for item in payload["account_runes"]} == {
        item["slug"] for item in load_manifest(MANIFEST)["runes"]
    }
    target_engine = create_engine(f"sqlite:///{tmp_path / 'round-trip.db'}")
    Base.metadata.create_all(target_engine)
    with Session(target_engine) as target:
        counts = import_snapshot(target, payload)
        assert counts["account_runes"] == 38
        assert create_snapshot(target) == payload
    target_engine.dispose()
