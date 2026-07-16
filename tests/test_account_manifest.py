from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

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
MANIFEST = ROOT / "shared" / "import_manifests" / "boszmeg-runes-2026-07-14.json"
CATALOG = ROOT / "catalog" / "bootstrap" / "game_vault_offline_candidates_1848.json"
EXPECTED_CATEGORIES = {"Ability": 10, "Blessing": 3, "Enhancement": 11, "Etched": 5}
EXPECTED_RARITIES = {"Epic": 2, "Legendary": 25, "Rare": 2}


def seed_catalog(db_session: Session) -> None:
    apply_offline_import(db_session, normalize_offline_report(CATALOG))


def test_manifest_validation_and_verified_inventory_shape(db_session):
    seed_catalog(db_session)
    payload = load_manifest(MANIFEST)
    assert payload["schema_version"] == 2
    assert len(payload["runes"]) == 29
    assert len({item["slug"] for item in payload["runes"]}) == 29
    definitions = {
        item.slug: item
        for item in db_session.scalars(
            select(RuneDefinition).where(RuneDefinition.slug.in_([item["slug"] for item in payload["runes"]]))
        )
    }
    assert len(definitions) == 29
    assert Counter(definitions[item["slug"]].category for item in payload["runes"]) == Counter(EXPECTED_CATEGORIES)
    assert Counter(item["rarity"] for item in payload["runes"]) == Counter(EXPECTED_RARITIES)
    assert sum(item["equipped"] for item in payload["runes"]) == 9
    assert sum(item["enhancement_level"] > 0 for item in payload["runes"]) == 2
    assert {item["category"]: item["unlocked_slots"] for item in payload["slot_configuration"]} == {
        "Enhancement": 4,
        "Ability": 4,
        "Blessing": 2,
        "Etched": 2,
    }
    observed = payload["observed_equipped_snapshot"]
    assert observed["status"] == "draft"
    assert observed["confidence"] == "medium"
    assert observed["completeness"] == "9/12 identified"
    assert [item["label"] for item in observed["unidentified_slots"]] == [
        "Enhancement slot 4",
        "Ability slot 4",
        "Blessing slot 2",
    ]
    assert next(item for item in payload["runes"] if item["slug"] == "rootguard")["enhancement_level"] == 1
    pulsing = next(item for item in payload["runes"] if item["slug"] == "pulsing-orb")
    assert (pulsing["rarity"], pulsing["enhancement_level"]) == ("Epic", 2)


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
    assert dry_run["manifest_runes"] == 29
    assert dry_run["runes_added"] == 29
    assert dry_run["category_counts"] == EXPECTED_CATEGORIES
    assert dry_run["rarity_counts"] == EXPECTED_RARITIES
    assert db_session.scalar(select(func.count()).select_from(AccountRune)) == before

    first = import_manifest(db_session, payload, dry_run=False)
    assert first["runes_added"] == 29
    assert first["slot_configurations_added"] == 4
    assert first["current_build_added"] == 1
    assert db_session.scalar(select(func.count()).select_from(AccountRune)) == 29
    second = import_manifest(db_session, payload, dry_run=False)
    assert second["runes_added"] == 0
    assert second["runes_updated"] == 0
    assert second["runes_unchanged"] == 29
    assert second["profile_unchanged"] == 1
    assert second["hero_unchanged"] == 1
    assert second["slot_configurations_unchanged"] == 4
    assert second["current_build_unchanged"] == 1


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
        enhancement_level=7,
        quantity=3,
        equipped=False,
        verified=False,
    )
    extra = AccountRune(
        account_id=account.id,
        rune_definition_id=extra_definition.id,
        rarity="Epic",
        enhancement_level=4,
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
        1,
        True,
        True,
    )
    assert db_session.scalar(select(BuildRune).where(BuildRune.account_rune_id == original_id)) is not None
    assert db_session.scalar(select(AccountRune).where(AccountRune.id == extra.id)) is not None
    assert db_session.scalar(select(func.count()).select_from(AccountRune)) == 30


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
    assert len(payload["owned_runes"]) == 29
    current = payload["current_equipped_summary"]
    assert current["identified_count"] == 9
    assert current["observed_occupied_slots"] == 12
    assert current["current_capacity"] == 12
    assert current["completeness"] == "9/12 identified"
    assert current["status"] == "draft"
    assert current["confidence"] == "medium"
    assert len(current["unidentified_slots"]) == 3
    assert "Expected 12 equipped runes" in current["consistency_warning"]
    assert current["slot_occupancy_by_category"] == {
        "Enhancement": {"identified": 3, "unidentified": 1, "occupied": 4, "unlocked_capacity": 4, "game_max_slots": 4},
        "Ability": {"identified": 3, "unidentified": 1, "occupied": 4, "unlocked_capacity": 4, "game_max_slots": 4},
        "Blessing": {"identified": 1, "unidentified": 1, "occupied": 2, "unlocked_capacity": 2, "game_max_slots": 2},
        "Etched": {"identified": 2, "unidentified": 0, "occupied": 2, "unlocked_capacity": 2, "game_max_slots": 3},
    }
    assert sum(len(items) for items in payload["catalog_alternatives"].values()) == 17
    arrow = next(item for item in payload["owned_runes"] if item["slug"] == "arrow-rain")
    assert arrow["rune_tier"]["rarity"] == "Legendary"
    assert arrow["normalized_effects"]
    assert arrow["base_stats"]
    assert arrow["enchantments"]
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
    assert "29 / 46" in response.text
    assert "Equipped" in response.text
    assert "Arrow of Echoes" in response.text
    assert "Owned rarity effect" in response.text
    assert "Export build context" in response.text
    exported = client.post("/runes/export-build-context", headers={"HX-Request": "true"})
    assert exported.status_code == 200
    assert "Build context" in exported.text

    snapshot_path = tmp_path / "snapshot.json"
    assert write_snapshot(db_session, snapshot_path)
    payload = load_snapshot(snapshot_path)
    assert len(payload["account_runes"]) == 29
    assert len(payload["account_rune_slot_configurations"]) == 4
    assert payload["builds"][0]["status"] == "draft"
    assert payload["builds"][0]["confidence"] == "medium"
    assert len(payload["builds"][0]["unknown_rune_slots"]) == 3
    assert {item["rune_slug"] for item in payload["account_runes"]} == {
        item["slug"] for item in load_manifest(MANIFEST)["runes"]
    }
    target_engine = create_engine(f"sqlite:///{tmp_path / 'round-trip.db'}")
    Base.metadata.create_all(target_engine)
    with Session(target_engine) as target:
        counts = import_snapshot(target, payload)
        assert counts["account_runes"] == 29
        assert create_snapshot(target) == payload
    target_engine.dispose()
