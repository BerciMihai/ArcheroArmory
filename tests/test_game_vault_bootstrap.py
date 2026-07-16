from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import socket

import pytest
from sqlalchemy import func, select

from app.catalog.normalization import normalize_name
from app.catalog.service import apply_catalog_import, content_hash, write_catalog
from app.catalog_sources import LocalJsonCatalogSource
from app.models import (
    AccountProfile,
    AccountRune,
    Build,
    BuildRune,
    CatalogConflict,
    CatalogSource,
    CatalogSourceRecord,
    Hero,
    RuneAlias,
    RuneDefinition,
)


BOOTSTRAP = Path(__file__).parents[1] / "catalog" / "bootstrap" / "game_vault_runes_1848.json"
EXPECTED_COUNTS = {"Etched": 13, "Blessing": 7, "Enhancement": 13, "Ability": 13}


def load_payload():
    return LocalJsonCatalogSource(BOOTSTRAP).load()


def test_bootstrap_manifest_is_deterministic_and_exact():
    raw = BOOTSTRAP.read_bytes()
    document = json.loads(raw)
    semantic_bytes = json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode()
    assert hashlib.sha256(semantic_bytes).hexdigest() == "839dfc86068531be69db48c4470a492f22df5b8388a4840720d1a7ce418ab51d"
    payload = load_payload()
    assert document["schema_version"] == 2
    assert document["source"]["automated_fetch_performed"] is False
    assert payload.source.slug == "game-vault"
    assert payload.source.revision_id == "1848"
    assert payload.source.last_modified == "2026-03-10T18:59:00"
    assert len(payload.runes) == 46
    assert Counter(item.category for item in payload.runes) == EXPECTED_COUNTS
    assert sum(len(item.aliases) for item in payload.runes) == 7
    assert len({item.slug for item in payload.runes}) == 46
    assert len({(item.category, normalize_name(item.canonical_name)) for item in payload.runes}) == 46
    assert all(item.effect_data_status == "pending_detailed_import" for item in payload.runes)
    assert all(not item.tiers for item in payload.runes)


def test_aliases_match_expected_canonical_definitions():
    payload = load_payload()
    aliases = {
        normalize_name(alias.alias): item.canonical_name
        for item in payload.runes
        for alias in item.aliases
    }
    assert aliases == {
        normalize_name("Flame-Poison Seal"): "Flamenox Seal",
        normalize_name("Frost-Thunder Seal"): "Frostshock Seal",
        normalize_name("Rotating SPD Up"): "Spin SPD Up",
        normalize_name("Ricocheting Strike"): "Ricochet Strike",
        normalize_name("Flame-Poison Touch"): "Flamenox Touch",
        normalize_name("Frost-Thunder Touch"): "Frostshock Touch",
        normalize_name("Arrow Of Echoes"): "Arrow of Echoes",
    }


def test_dry_run_is_isolated_and_reports_manifest_totals(db_session):
    report = apply_catalog_import(db_session, load_payload(), dry_run=True)
    assert len(report.additions) == 46
    assert report.category_counts == EXPECTED_COUNTS
    assert report.alias_count == 7
    assert report.tier_effect_count == 0
    assert report.conflicts == []
    assert report.invalid == []
    assert db_session.scalar(select(func.count(RuneDefinition.id))) == 0
    assert db_session.scalar(select(func.count(CatalogSource.id))) == 0


def test_first_apply_and_idempotent_second_apply(db_session):
    payload = load_payload()
    first = apply_catalog_import(db_session, payload)
    second = apply_catalog_import(db_session, payload)
    assert len(first.additions) == 46
    assert first.conflicts == []
    assert second.additions == []
    assert second.changes == []
    assert len(second.unchanged) == 46
    assert second.conflicts == []
    assert db_session.scalar(select(func.count(RuneDefinition.id))) == 46
    assert db_session.scalar(select(func.count(RuneAlias.id))) == 7
    assert db_session.scalar(select(func.count(CatalogSourceRecord.id))) == 46
    assert db_session.scalar(select(func.count(CatalogConflict.id))) == 0
    source = db_session.scalar(select(CatalogSource).where(CatalogSource.slug == "game-vault"))
    assert source.source_type == "fan_database"
    record = db_session.scalar(
        select(CatalogSourceRecord).join(CatalogSourceRecord.rune_definition).where(RuneDefinition.slug == "flamenox-seal")
    )
    assert record.source_name == "Flame-Poison Seal"
    assert record.source_revision == "1848"
    assert record.source_last_edited.isoformat() == "2026-03-10T18:59:00"
    assert record.content_hash == content_hash(json.loads(record.normalized_payload_json))


def test_alias_reconciliation_preserves_account_rune_and_build(db_session):
    account = db_session.scalar(select(AccountProfile))
    hero = db_session.scalar(select(Hero).where(Hero.name == "Thor"))
    legacy = RuneDefinition(
        canonical_name="Rotating SPD Up",
        slug="rotating-spd-up",
        category="Enhancement",
        effect_data_status="pending_detailed_import",
    )
    db_session.add(legacy)
    db_session.flush()
    owned = AccountRune(
        account_id=account.id,
        rune_definition_id=legacy.id,
        rarity="Epic",
        enhancement_level=8,
        quantity=2,
        equipped=True,
        equipped_slot="Enhancement 1",
        verified=True,
        notes="Preserve this",
    )
    build = Build(name="Alias preservation", purpose="Test", hero_id=hero.id)
    db_session.add_all([owned, build])
    db_session.flush()
    db_session.add(BuildRune(build_id=build.id, account_rune_id=owned.id, slot_label="Primary"))
    original_ids = (legacy.id, owned.id, build.id)
    db_session.commit()

    report = apply_catalog_import(db_session, load_payload())
    db_session.refresh(owned)
    db_session.refresh(build)
    definition = db_session.get(RuneDefinition, original_ids[0])
    assert definition.canonical_name == "Spin SPD Up"
    assert definition.slug == "spin-spd-up"
    assert db_session.scalar(select(func.count(RuneDefinition.id))) == 46
    assert (owned.id, owned.rune_definition_id, owned.rarity, owned.enhancement_level) == (
        original_ids[1],
        original_ids[0],
        "Epic",
        8,
    )
    assert owned.equipped is True and owned.verified is True
    assert owned.notes == "Preserve this"
    link = db_session.scalar(select(BuildRune).where(BuildRune.build_id == original_ids[2]))
    assert link.account_rune_id == owned.id
    assert link.slot_label == "Primary"
    assert len(report.matched_account_runes) == 1
    assert report.unmatched_account_runes == []
    assert report.conflicts == []


@pytest.mark.parametrize(
    ("existing_name", "existing_slug", "category", "canonical_name", "canonical_slug"),
    [
        ("Flamenox Seal", "flamenox-seal", "Enhancement", "Flamenox Seal", "flamenox-seal"),
        ("Frostshock Touch", "frostshock-touch", "Ability", "Frostshock Touch", "frostshock-touch"),
        ("Rotating SPD Up", "rotating-spd-up", "Enhancement", "Spin SPD Up", "spin-spd-up"),
        ("Ricocheting Strike", "ricocheting-strike", "Enhancement", "Ricochet Strike", "ricochet-strike"),
        ("Arrow Of Echoes", "arrow-of-echoes-old", "Etched", "Arrow of Echoes", "arrow-of-echoes"),
    ],
)
def test_required_existing_inventory_names_match(
    db_session,
    existing_name,
    existing_slug,
    category,
    canonical_name,
    canonical_slug,
):
    account = db_session.scalar(select(AccountProfile))
    definition = RuneDefinition(canonical_name=existing_name, slug=existing_slug, category=category)
    db_session.add(definition)
    db_session.flush()
    owned = AccountRune(account_id=account.id, rune_definition_id=definition.id, rarity="Rare", enhancement_level=3)
    db_session.add(owned)
    db_session.commit()
    original_ids = (definition.id, owned.id)

    report = apply_catalog_import(db_session, load_payload())
    matched = db_session.get(RuneDefinition, original_ids[0])
    assert matched.canonical_name == canonical_name
    assert matched.slug == canonical_slug
    assert db_session.get(AccountRune, original_ids[1]).rune_definition_id == original_ids[0]
    assert len(report.matched_account_runes) == 1
    assert report.unmatched_account_runes == []


def test_unmatched_account_rune_is_reported_and_preserved(db_session):
    account = db_session.scalar(select(AccountProfile))
    unknown = RuneDefinition(canonical_name="Locally Unknown Rune", slug="locally-unknown-rune", category="Etched")
    db_session.add(unknown)
    db_session.flush()
    owned = AccountRune(account_id=account.id, rune_definition_id=unknown.id, rarity="Unknown", notes="Do not delete")
    db_session.add(owned)
    db_session.commit()
    original_ids = (unknown.id, owned.id)

    report = apply_catalog_import(db_session, load_payload())
    assert report.matched_account_runes == []
    assert len(report.unmatched_account_runes) == 1
    assert db_session.get(RuneDefinition, original_ids[0]) is not None
    assert db_session.get(AccountRune, original_ids[1]).notes == "Do not delete"


def test_catalog_ui_shows_pending_effects_aliases_and_inventory_action(client, db_session):
    apply_catalog_import(db_session, load_payload())
    response = client.get("/rune-catalog")
    assert response.status_code == 200
    assert response.text.count("Effect details pending") == 46
    assert response.text.count("Add to My Runes") >= 46
    assert "Flame-Poison Seal" in response.text
    assert "Archero 2 Wiki and Guides" in response.text


def test_export_is_deterministic_safe_and_complete(db_session, tmp_path):
    apply_catalog_import(db_session, load_payload())
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    assert write_catalog(db_session, first) is True
    assert write_catalog(db_session, second) is True
    assert first.read_bytes() == second.read_bytes()
    exported = json.loads(first.read_text(encoding="utf-8"))
    assert len(exported["runes"]) == 46
    assert Counter(item["category"] for item in exported["runes"]) == EXPECTED_COUNTS
    assert sum(len(item["aliases"]) for item in exported["runes"]) == 7
    assert all(item["verification_status"] == "single_source" for item in exported["runes"])
    assert all(item["effect_data_status"] == "pending_detailed_import" for item in exported["runes"])
    assert all(item["source_revision"] == {"game-vault": "1848"} for item in exported["runes"])
    serialized = first.read_text(encoding="utf-8").casefold()
    for forbidden in ("database_url", "c:\\", "<html", "<img", ".png", ".jpg", "cookie", "credential"):
        assert forbidden not in serialized
    assert all("id" not in item for item in exported["runes"])


def test_import_performs_no_network_access(db_session, monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Network access attempted during local bootstrap import")

    monkeypatch.setattr(socket, "create_connection", blocked)
    payload = load_payload()
    report = apply_catalog_import(db_session, payload, dry_run=True)
    assert len(report.additions) == 46
