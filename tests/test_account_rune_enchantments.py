from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import select

from app.account.enchantments_manifest import EnchantmentManifestError, import_manifest, load_manifest
from app.builds.context import create_build_context
from app.builds.library import create_build_library
from app.models import (
    AccountProfile,
    AccountRune,
    AccountRuneEnchantment,
    Build,
    BuildRune,
    Hero,
    RuneDefinition,
    RuneEnchantment,
)
from app.snapshot import create_snapshot, import_snapshot, validate_snapshot


ROOT = Path(__file__).parents[1]
PUBLIC_MANIFEST = ROOT / "shared" / "import_manifests" / "boszmeg-rune-enchantments.json"


def seed_owned_enchantments(db_session):
    account = db_session.scalar(select(AccountProfile))
    first = RuneDefinition(canonical_name="First Rune", slug="first-rune", category="Ability")
    second = RuneDefinition(canonical_name="Second Rune", slug="second-rune", category="Ability")
    db_session.add_all([first, second])
    db_session.flush()
    owned = AccountRune(account_id=account.id, rune_definition_id=first.id, rarity="Legendary")
    other_owned = AccountRune(account_id=account.id, rune_definition_id=second.id, rarity="Legendary")
    first_enchantment = RuneEnchantment(
        rune_definition_id=first.id,
        category="Ability",
        tier_label="Legendary",
        effect_text="First confirmed effect",
        source_name="First Rune",
        source_cell_id="ability:first-rune:legendary:1",
    )
    second_enchantment = RuneEnchantment(
        rune_definition_id=second.id,
        category="Ability",
        tier_label="Legendary",
        effect_text="Second effect",
        source_name="Second Rune",
        source_cell_id="ability:second-rune:legendary:1",
    )
    db_session.add_all([owned, other_owned, first_enchantment, second_enchantment])
    db_session.commit()
    return owned, other_owned, first_enchantment, second_enchantment


def manifest(*runes):
    return {"schema_version": 1, "account_display_name": "Test Account", "runes": list(runes)}


def test_default_status_is_unknown_and_public_manifest_has_38_unknown_runes(db_session):
    owned, _, _, _ = seed_owned_enchantments(db_session)
    assert owned.enchantment_inventory_status == "unknown"
    payload = load_manifest(PUBLIC_MANIFEST)
    assert len(payload["runes"]) == 38
    assert all(item["inventory_status"] == "unknown" and item["active_enchantments"] == [] for item in payload["runes"])


def test_valid_association_and_foreign_rune_enchantment_rejected(db_session):
    owned, _, first_enchantment, second_enchantment = seed_owned_enchantments(db_session)
    link = AccountRuneEnchantment(
        account_rune_id=owned.id,
        rune_enchantment_id=first_enchantment.id,
        active=True,
        verified=True,
        verification_source="user_confirmed",
    )
    db_session.add(link)
    db_session.commit()
    assert link.id is not None
    db_session.add(AccountRuneEnchantment(
        account_rune_id=owned.id,
        rune_enchantment_id=second_enchantment.id,
        active=True,
        verified=True,
        verification_source="manual_entry",
    ))
    with pytest.raises(ValueError, match="account rune or its category"):
        db_session.commit()
    db_session.rollback()


def test_manifest_dry_run_apply_and_idempotency_preserve_id(db_session):
    owned, _, first_enchantment, _ = seed_owned_enchantments(db_session)
    payload = manifest({
        "rune_slug": "first-rune",
        "inventory_status": "partially_recorded",
        "active_enchantments": [{
            "enchantment_key": first_enchantment.source_cell_id,
            "active": True,
            "verified": False,
            "verification_source": "imported_manifest",
            "slot_index": 1,
        }],
    })
    dry = import_manifest(db_session, payload, apply=False)
    assert (dry.enchantments_added, dry.statuses_changed) == (1, 1)
    assert db_session.scalar(select(AccountRuneEnchantment)) is None
    first = import_manifest(db_session, payload, apply=True)
    link = db_session.scalar(select(AccountRuneEnchantment))
    original_id = link.id
    assert (first.enchantments_added, link.verified, owned.enchantment_inventory_status) == (1, False, "partially_recorded")
    second = import_manifest(db_session, payload, apply=True)
    assert second.enchantments_unchanged == 1
    assert second.statuses_unchanged == 1
    assert db_session.scalar(select(AccountRuneEnchantment)).id == original_id


def test_manifest_rejects_unknown_and_incompatible_enchantments(db_session):
    owned, _, _, second_enchantment = seed_owned_enchantments(db_session)
    incompatible = manifest({
        "rune_slug": owned.rune_definition.slug,
        "inventory_status": "complete",
        "active_enchantments": [{"enchantment_key": second_enchantment.source_cell_id}],
    })
    with pytest.raises(EnchantmentManifestError, match="Incompatible"):
        import_manifest(db_session, incompatible)
    unknown = manifest({"rune_slug": "missing", "inventory_status": "unknown", "active_enchantments": []})
    with pytest.raises(EnchantmentManifestError, match="Unknown catalog rune slug"):
        import_manifest(db_session, unknown)


@pytest.mark.parametrize("status", ["partially_recorded", "complete", "confirmed_none"])
def test_inventory_status_ui_filters(client, db_session, status):
    owned, _, _, _ = seed_owned_enchantments(db_session)
    owned.enchantment_inventory_status = status
    db_session.commit()
    response = client.get(f"/rune-enchantments?status={status}")
    assert response.status_code == 200
    assert "First Rune" in response.text
    assert "Rune Enchantment Inventory" in response.text


def test_htmx_rejects_incompatible_and_records_verified_active(client, db_session):
    owned, _, first_enchantment, second_enchantment = seed_owned_enchantments(db_session)
    bad = client.post(
        f"/runes/{owned.id}/enchantments",
        data={"rune_enchantment_id": second_enchantment.id, "verification_source": "manual_entry", "active": "on"},
        headers={"HX-Request": "true"},
    )
    assert bad.status_code == 422
    good = client.post(
        f"/runes/{owned.id}/enchantments",
        data={"rune_enchantment_id": first_enchantment.id, "verification_source": "screenshot_confirmed", "active": "on", "verified": "on"},
        headers={"HX-Request": "true"},
    )
    assert good.status_code == 200
    link = db_session.scalar(select(AccountRuneEnchantment))
    assert link.active and link.verified
    assert owned.enchantment_inventory_status == "partially_recorded"


def test_build_exports_use_only_active_verified_and_warn_for_unknown(db_session):
    owned, _, first_enchantment, _ = seed_owned_enchantments(db_session)
    hero = db_session.scalar(select(Hero).where(Hero.name == "Thor"))
    db_session.add(Build(name="Enchantment build", purpose="Test", hero_id=hero.id, rune_links=[BuildRune(account_rune_id=owned.id)]))
    db_session.add_all([
        AccountRuneEnchantment(account_rune_id=owned.id, rune_enchantment_id=first_enchantment.id, active=True, verified=False, verification_source="manual_entry"),
    ])
    db_session.commit()
    context = create_build_context(db_session)
    exported = next(item for item in context["owned_runes"] if item["slug"] == "first-rune")
    assert exported["confirmed_active_enchantments"] == []
    assert len(exported["unverified_active_enchantments"]) == 1
    library = create_build_library(db_session)
    build = next(item for item in library["builds"] if item["name"] == "Enchantment build")
    assert build["enchantment_inventory_warning"] == (
        "1 equipped enchantable rune still has unknown enchantment status: First Rune."
    )


def test_snapshot_round_trip_and_v4_backwards_compatibility(db_session):
    owned, _, first_enchantment, _ = seed_owned_enchantments(db_session)
    owned.enchantment_inventory_status = "complete"
    db_session.add(AccountRuneEnchantment(
        account_rune_id=owned.id,
        rune_enchantment_id=first_enchantment.id,
        active=True,
        verified=True,
        verification_source="video_confirmed",
    ))
    db_session.commit()
    payload = create_snapshot(db_session)
    item = next(value for value in payload["account_runes"] if value["rune_slug"] == "first-rune")
    assert item["enchantment_inventory_status"] == "complete"
    assert item["confirmed_active_enchantments"][0]["enchantment_key"] == first_enchantment.source_cell_id
    rendered = json.dumps(payload)
    assert "C:\\\\Users\\\\" not in rendered
    assert "/Users/" not in rendered
    import_snapshot(db_session, payload)
    restored = db_session.scalar(select(AccountRuneEnchantment))
    assert restored.active and restored.verified
    old = json.loads(json.dumps(payload))
    old["schema_version"] = 4
    for rune in old["account_runes"]:
        for key in ("enchantment_inventory_status", "confirmed_active_enchantments", "unverified_active_enchantments"):
            rune.pop(key)
    upgraded = validate_snapshot(old)
    assert upgraded["schema_version"] == 6
    assert all(rune["enchantment_inventory_status"] == "unknown" for rune in upgraded["account_runes"])
