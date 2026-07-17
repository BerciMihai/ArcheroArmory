from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import select

from app.account.enchantments_manifest import EnchantmentManifestError
from app.account.enchantments_manifest import import_manifest as import_enchantments
from app.account.enchantments_manifest import load_manifest as load_enchantments
from app.account.manifest import import_manifest as import_account
from app.account.manifest import load_manifest as load_account
from app.builds.context import create_build_context
from app.catalog.game_vault_offline import apply_offline_import, normalize_offline_report
from app.models import AccountRune, AccountRuneEnchantment, RuneDefinition, RuneEnchantment


ROOT = Path(__file__).parents[1]
CATALOG = ROOT / "catalog" / "bootstrap" / "game_vault_offline_candidates_1848.json"
ACCOUNT = ROOT / "shared" / "import_manifests" / "boszmeg-runes-2026-07-16.json"
ENCHANTMENTS = ROOT / "shared" / "import_manifests" / "boszmeg-rune-enchantments-2026-07-14.json"
EXPECTED_EFFECTS = {
    "spin-spd-up": "ATK PWR+20",
    "sharp-arrow": "Main Weapon DMG+80",
    "giant-meteor": "Meteor DMG+160",
    "frostshock-seal": "Elemental DMG+160",
    "arrow-rain": "Main Weapon CRIT DMG+2%",
    "frostshock-touch": "Minion DMG REDUC+2%",
    "ring-of-agony": "Circle CRIT DMG+2%",
    "revive": "Max HP+160",
    "guardian": "ATK PWR+20",
}


def seed_verified_account(db_session):
    apply_offline_import(db_session, normalize_offline_report(CATALOG))
    import_account(db_session, load_account(ACCOUNT), dry_run=False)


def test_verified_manifest_dry_run_apply_idempotency_and_totals(db_session):
    seed_verified_account(db_session)
    payload = load_enchantments(ENCHANTMENTS)
    before = db_session.query(AccountRuneEnchantment).count()
    dry = import_enchantments(db_session, payload, apply=False)
    assert db_session.query(AccountRuneEnchantment).count() == before == 0
    assert dry.runes_matched == 38
    assert dry.enchantments_added == 9
    assert dry.status_totals == {
        "unknown": 6,
        "partially_recorded": 0,
        "complete": 9,
        "confirmed_none": 18,
        "not_applicable": 5,
    }

    first = import_enchantments(db_session, payload, apply=True)
    assert first.enchantments_added == 9
    links = db_session.scalars(
        select(AccountRuneEnchantment).where(
            AccountRuneEnchantment.active.is_(True),
            AccountRuneEnchantment.verified.is_(True),
        )
    ).all()
    assert len(links) == 9
    assert {
        link.account_rune.rune_definition.slug: link.observed_effect_text for link in links
    } == EXPECTED_EFFECTS
    assert all(link.verification_source == "video_confirmed" for link in links)
    assert all(link.source_capture_reference == "screen-recording-2026-07-14" for link in links)
    statuses = Counter(
        db_session.scalars(select(AccountRune.enchantment_inventory_status)).all()
    )
    assert statuses == Counter({"confirmed_none": 18, "complete": 9, "unknown": 6, "not_applicable": 5})
    assert db_session.query(AccountRune).count() == 38

    ids = {link.rune_enchantment_id: link.id for link in links}
    second = import_enchantments(db_session, payload, apply=True)
    assert second.enchantments_added == second.enchantments_changed == 0
    assert second.enchantments_unchanged == 9
    assert {link.rune_enchantment_id: link.id for link in db_session.query(AccountRuneEnchantment)} == ids


def test_etched_not_applicable_and_current_build_warning(db_session):
    seed_verified_account(db_session)
    import_enchantments(db_session, load_enchantments(ENCHANTMENTS), apply=True)
    etched = db_session.scalars(
        select(AccountRune).join(AccountRune.rune_definition).where(RuneDefinition.category == "Etched")
    ).all()
    assert len(etched) == 5
    assert all(item.enchantment_inventory_status == "not_applicable" for item in etched)
    assert all(not item.rune_definition.enchantments for item in etched)
    context = create_build_context(db_session)
    assert context["current_equipped_summary"]["enchantment_inventory_warning"] == (
        "1 equipped enchantable rune still has unknown enchantment status: Star of Fury."
    )
    assert len(
        [
            link
            for rune in context["owned_runes"]
            for link in rune["confirmed_active_enchantments"]
        ]
    ) == 9


def test_strict_effect_matching_rejects_wrong_rune_and_ambiguous_match(db_session):
    seed_verified_account(db_session)
    payload = load_enchantments(ENCHANTMENTS)
    wrong = json.loads(json.dumps(payload))
    spin = next(item for item in wrong["runes"] if item["rune_slug"] == "spin-spd-up")
    spin["active_enchantments"][0]["enchantment_key"] = "enchantment:Ability:1:Epic"
    with pytest.raises(EnchantmentManifestError, match="resolves to"):
        import_enchantments(db_session, wrong, apply=False)
    assert db_session.query(AccountRuneEnchantment).count() == 0

    generic = db_session.scalar(
        select(RuneEnchantment).where(RuneEnchantment.source_cell_id == "enchantment:Enhancement:1:Fine")
    )
    duplicate = RuneEnchantment(
        rune_definition_id=None,
        category="Enhancement",
        tier_label="Fine duplicate",
        effect_text=generic.effect_text,
        structured_effect_json=generic.structured_effect_json,
        source_name="Synthetic test duplicate",
        source_cell_id="test:duplicate:enhancement:fine",
    )
    db_session.add(duplicate)
    db_session.commit()
    with pytest.raises(EnchantmentManifestError, match="expected one compatible match, found 2"):
        import_enchantments(db_session, payload, apply=False)
    assert db_session.query(AccountRuneEnchantment).count() == 0
