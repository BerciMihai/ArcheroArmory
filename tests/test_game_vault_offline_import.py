from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import socket

import pytest
from sqlalchemy import func, select

from app.catalog.game_vault_offline import (
    OfflineCatalogValidationError,
    apply_offline_import,
    database_catalog_counts,
    normalize_offline_report,
    plan_offline_import,
)
from app.catalog.service import write_catalog
from app.models import (
    AccountProfile,
    AccountRune,
    Build,
    BuildRune,
    Hero,
    RuneDefinition,
)


ROOT = Path(__file__).parents[1]
CANDIDATES = ROOT / "catalog" / "bootstrap" / "game_vault_offline_candidates_1848.json"
MINIMAL = ROOT / "tests" / "fixtures" / "catalog" / "game_vault_offline_candidates.json"
INVALID = ROOT / "tests" / "fixtures" / "catalog" / "game_vault_offline_invalid.json"
EXPECTED = {"Etched": 13, "Blessing": 7, "Enhancement": 13, "Ability": 13}


def test_minimal_sanitized_fixture_covers_required_shapes():
    normalized = normalize_offline_report(MINIMAL, strict_complete=False)
    assert Counter(item["category"] for item in normalized["definitions"]) == Counter({key: 1 for key in EXPECTED})
    assert normalized["tiers"][3]["structured_effect"]["effects"][0]["text"]
    assert len(normalized["base_stats"]) == 1
    assert len(normalized["enchantments"]) == 1
    assert sum(item["status"] == "available" for item in normalized["icons"]) == 3
    assert [item["rune_slug"] for item in normalized["icons"] if item["status"] != "available"] == ["echo-scythe"]


def test_complete_candidate_report_normalizes_exact_counts_and_aliases():
    normalized = normalize_offline_report(CANDIDATES)
    assert len(normalized["definitions"]) == 46
    assert Counter(item["category"] for item in normalized["definitions"]) == Counter(EXPECTED)
    assert len(normalized["tiers"]) == 295
    assert len(normalized["base_stats"]) == 40
    assert len(normalized["enchantments"]) == 216
    assert sum(len(item["aliases"]) for item in normalized["definitions"]) == 7
    assert len({item["slug"] for item in normalized["definitions"]}) == 46
    assert sum(item["status"] == "available" for item in normalized["icons"]) == 45
    assert [item["rune_slug"] for item in normalized["icons"] if item["status"] != "available"] == ["echo-scythe"]


def test_invalid_candidate_report_rolls_back_before_database_changes(db_session):
    before = db_session.scalar(select(func.count(RuneDefinition.id)))
    with pytest.raises(OfflineCatalogValidationError):
        normalize_offline_report(INVALID, strict_complete=False)
    assert db_session.scalar(select(func.count(RuneDefinition.id))) == before


def test_dry_run_first_apply_and_idempotent_second_apply(db_session):
    normalized = normalize_offline_report(CANDIDATES)
    dry_run = plan_offline_import(db_session, normalized)
    assert dry_run.definitions_added == 46
    assert dry_run.tier_records_added == 295
    assert dry_run.base_stats_added == 40
    assert dry_run.enchantments_added == 216
    assert dry_run.icon_mappings_added == 45
    assert db_session.scalar(select(func.count(RuneDefinition.id))) == 0

    first = apply_offline_import(db_session, normalized)
    assert first.definitions_added == 46
    assert database_catalog_counts(db_session) == {
        "definitions": 46,
        "category_counts": EXPECTED,
        "source_effect_cells": 295,
        "base_stats": 40,
        "enchantments": 216,
        "aliases": 7,
        "icons_mapped": 45,
        "icons_missing": 1,
        "open_conflicts": 0,
    }

    second = apply_offline_import(db_session, normalized)
    assert second.definitions_unchanged == 46
    assert second.tier_records_unchanged == 295
    assert second.base_stats_unchanged == 40
    assert second.enchantments_unchanged == 216
    assert second.icon_mappings_unchanged == 45
    assert not any((second.definitions_added, second.definitions_changed, second.tier_records_added, second.tier_records_changed))


def test_account_inventory_and_build_association_are_preserved(db_session):
    account = db_session.scalar(select(AccountProfile))
    hero = db_session.scalar(select(Hero).where(Hero.name == "Thor"))
    legacy = RuneDefinition(canonical_name="Rotating SPD Up", slug="rotating-spd-up", category="Enhancement")
    db_session.add(legacy)
    db_session.flush()
    owned = AccountRune(
        account_id=account.id,
        rune_definition_id=legacy.id,
        rarity="Epic",
        enhancement_level=1,
        quantity=2,
        equipped=True,
        equipped_slot="Enhancement 1",
        verified=True,
        notes="Keep all fields",
    )
    build = Build(name="Offline preservation", purpose="Test", hero_id=hero.id)
    db_session.add_all([owned, build])
    db_session.flush()
    db_session.add(BuildRune(build_id=build.id, account_rune_id=owned.id, slot_label="Primary"))
    db_session.commit()
    original = (legacy.id, owned.id, build.id)

    report = apply_offline_import(db_session, normalize_offline_report(CANDIDATES))
    db_session.refresh(owned)
    db_session.refresh(build)
    assert (owned.rune_definition_id, owned.id, build.id) == original
    assert owned.rune_definition.slug == "spin-spd-up"
    assert (owned.rarity, owned.enhancement_level, owned.quantity, owned.equipped, owned.equipped_slot, owned.verified, owned.notes) == (
        "Epic", 1, 2, True, "Enhancement 1", True, "Keep all fields"
    )
    assert build.rune_links[0].account_rune_id == owned.id
    assert report.matched_account_runes == [f"{owned.id}:spin-spd-up"]
    assert report.unmatched_account_runes == []


def test_deterministic_public_export_contains_no_local_or_raw_assets(db_session, tmp_path):
    apply_offline_import(db_session, normalize_offline_report(CANDIDATES))
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    assert write_catalog(db_session, first)
    assert write_catalog(db_session, second)
    assert first.read_bytes() == second.read_bytes()
    document = json.loads(first.read_text(encoding="utf-8"))
    assert len(document["runes"]) == 46
    assert sum(len(item["tiers"]) for item in document["runes"]) == 295
    assert len(document["base_stats"]) == 40
    assert len(document["enchantments"]) == 216
    text = first.read_text(encoding="utf-8")
    for forbidden in ("<html", "<script", ".png", ".jpg", "catalog/manual_sources", "C:\\", "Users\\"):
        assert forbidden.casefold() not in text.casefold()


def test_offline_import_does_not_open_network_socket(db_session, monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", blocked)
    normalized = normalize_offline_report(CANDIDATES)
    apply_offline_import(db_session, normalized)


def test_catalog_detail_separates_tiers_base_stats_and_enchantments(client, db_session):
    apply_offline_import(db_session, normalize_offline_report(CANDIDATES))
    definition = db_session.scalar(select(RuneDefinition).where(RuneDefinition.slug == "flamenox-seal"))
    response = client.get(f"/rune-catalog/{definition.id}")
    assert response.status_code == 200
    assert "Evolution timeline" in response.text
    assert "Base stats by evolution stage" in response.text
    assert "Available enchantments" in response.text
    assert "Add to My Runes" in response.text


def test_numeric_conflict_fixture_is_not_silently_resolved():
    fixture = json.loads(INVALID.read_text(encoding="utf-8"))["numeric_conflict_fixture"]
    assert fixture["existing"] != fixture["incoming"]
