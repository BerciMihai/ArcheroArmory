from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.evolution import STAGE_BY_KEY, ensure_evolution_stages, legacy_stage_key
from app.models import (
    AccountProfile,
    AccountRune,
    AccountRuneSlotConfig,
    Build,
    BuildRune,
    BuildUnknownRuneSlot,
    Hero,
    RuneDefinition,
    RuneEvolutionStage,
    RUNE_CATEGORIES,
)


SCHEMA_VERSION = 3
MANIFEST_KEYS = {
    "schema_version",
    "account_display_name",
    "observed_power",
    "active_hero",
    "observation_date",
    "verification_method",
    "catalog_source_revision",
    "slot_configuration",
    "observed_equipped_snapshot",
    "runes",
}
RUNE_KEYS = {
    "slug",
    "evolution_stage_key",
    "evolution_level",
    "quantity",
    "equipped",
    "equipped_slot",
    "verified",
    "notes",
}
SLOT_CONFIG_KEYS = {
    "category", "unlocked_slots", "game_max_slots", "unlock_notes", "unlock_requirements"
}
OBSERVED_KEYS = {
    "name",
    "status",
    "confidence",
    "occupied_slots",
    "completeness",
    "consistency_warning",
    "identified_rune_slugs",
    "unidentified_slots",
}
UNKNOWN_SLOT_KEYS = {"category", "slot_index", "label"}


class ManifestValidationError(ValueError):
    """Raised when a public account manifest is invalid or ambiguous."""


def load_manifest(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestValidationError(f"Cannot read a valid manifest: {exc}") from exc
    return validate_manifest(payload)


def _upgrade_legacy_manifest(payload: dict[str, Any]) -> dict[str, Any]:
    """Convert schema 2's two-axis progression into the canonical stage."""
    if payload.get("schema_version") != 2:
        return payload
    upgraded = json.loads(json.dumps(payload))
    upgraded["schema_version"] = SCHEMA_VERSION
    for item in upgraded.get("runes", []):
        key = legacy_stage_key(item.pop("rarity"), item.pop("enhancement_level", 0))
        stage = STAGE_BY_KEY[key]
        item["evolution_stage_key"] = key
        item["evolution_level"] = stage["evolution_level"]
    for config in upgraded.get("slot_configuration", []):
        config["unlock_requirements"] = None
    return upgraded


def validate_manifest(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict):
        payload = _upgrade_legacy_manifest(payload)
    if not isinstance(payload, dict) or set(payload) != MANIFEST_KEYS:
        raise ManifestValidationError(f"Manifest keys must be exactly: {sorted(MANIFEST_KEYS)}")
    if payload["schema_version"] != SCHEMA_VERSION:
        raise ManifestValidationError(f"Unsupported manifest schema version: {payload['schema_version']}")
    if not isinstance(payload["account_display_name"], str) or not payload["account_display_name"].strip():
        raise ManifestValidationError("account_display_name is required.")
    if not isinstance(payload["observed_power"], int) or payload["observed_power"] < 0:
        raise ManifestValidationError("observed_power must be a non-negative integer.")
    if not isinstance(payload["active_hero"], str) or not payload["active_hero"].strip():
        raise ManifestValidationError("active_hero is required.")
    try:
        date.fromisoformat(payload["observation_date"])
    except (TypeError, ValueError) as exc:
        raise ManifestValidationError("observation_date must use YYYY-MM-DD.") from exc
    for key in ("verification_method", "catalog_source_revision"):
        if not isinstance(payload[key], str) or not payload[key].strip():
            raise ManifestValidationError(f"{key} is required.")
    if not isinstance(payload["runes"], list) or not payload["runes"]:
        raise ManifestValidationError("runes must be a non-empty array.")

    seen: set[str] = set()
    for index, item in enumerate(payload["runes"], start=1):
        if not isinstance(item, dict) or set(item) != RUNE_KEYS:
            raise ManifestValidationError(f"Rune {index} must contain exactly: {sorted(RUNE_KEYS)}")
        slug = item["slug"]
        if not isinstance(slug, str) or not slug or slug != slug.lower() or " " in slug:
            raise ManifestValidationError(f"Rune {index} has an invalid stable slug.")
        if slug in seen:
            raise ManifestValidationError(f"Duplicate rune slug in manifest: {slug}")
        seen.add(slug)
        stage = STAGE_BY_KEY.get(item["evolution_stage_key"])
        if stage is None or item["evolution_level"] != stage["evolution_level"]:
            raise ManifestValidationError(f"Rune {slug} has an invalid or inconsistent evolution stage.")
        if not isinstance(item["quantity"], int) or item["quantity"] < 1:
            raise ManifestValidationError(f"Rune {slug} has an invalid quantity.")
        if not isinstance(item["equipped"], bool) or not isinstance(item["verified"], bool):
            raise ManifestValidationError(f"Rune {slug} equipped and verified values must be booleans.")
        if item["equipped_slot"] is not None and not isinstance(item["equipped_slot"], str):
            raise ManifestValidationError(f"Rune {slug} has an invalid equipped_slot.")
        if item["notes"] is not None and not isinstance(item["notes"], str):
            raise ManifestValidationError(f"Rune {slug} has invalid notes.")

    configurations = payload["slot_configuration"]
    if not isinstance(configurations, list) or len(configurations) != len(RUNE_CATEGORIES):
        raise ManifestValidationError("slot_configuration must contain all four rune categories.")
    config_by_category = {}
    for item in configurations:
        if not isinstance(item, dict) or set(item) != SLOT_CONFIG_KEYS:
            raise ManifestValidationError(f"Slot configuration fields must be exactly: {sorted(SLOT_CONFIG_KEYS)}")
        category = item["category"]
        if category not in RUNE_CATEGORIES or category in config_by_category:
            raise ManifestValidationError(f"Invalid or duplicate slot category: {category}")
        if (
            not isinstance(item["unlocked_slots"], int)
            or not isinstance(item["game_max_slots"], int)
            or item["unlocked_slots"] < 0
            or item["game_max_slots"] < item["unlocked_slots"]
        ):
            raise ManifestValidationError(f"Invalid slot capacity for {category}.")
        if item["unlock_notes"] is not None and not isinstance(item["unlock_notes"], str):
            raise ManifestValidationError(f"Invalid slot notes for {category}.")
        if item["unlock_requirements"] is not None and not isinstance(item["unlock_requirements"], list):
            raise ManifestValidationError(f"Invalid slot unlock requirements for {category}.")
        config_by_category[category] = item
    if set(config_by_category) != set(RUNE_CATEGORIES):
        raise ManifestValidationError("slot_configuration categories are incomplete.")

    observed = payload["observed_equipped_snapshot"]
    if not isinstance(observed, dict) or set(observed) != OBSERVED_KEYS:
        raise ManifestValidationError(f"Observed snapshot fields must be exactly: {sorted(OBSERVED_KEYS)}")
    if observed["status"] not in {"draft", "validated"} or observed["confidence"] not in {
        "low",
        "medium",
        "high",
    }:
        raise ManifestValidationError("Observed snapshot status or confidence is invalid.")
    if not isinstance(observed["occupied_slots"], int) or observed["occupied_slots"] < 0:
        raise ManifestValidationError("Observed occupied_slots must be a non-negative integer.")
    identified = observed["identified_rune_slugs"]
    if not isinstance(identified, list) or len(identified) != len(set(identified)):
        raise ManifestValidationError("Observed identified_rune_slugs must be a unique array.")
    manifest_slugs = {item["slug"] for item in payload["runes"]}
    equipped_slugs = {item["slug"] for item in payload["runes"] if item["equipped"]}
    if set(identified) != equipped_slugs or not set(identified).issubset(manifest_slugs):
        raise ManifestValidationError("Observed identified runes must exactly match equipped manifest runes.")
    unknown = observed["unidentified_slots"]
    if not isinstance(unknown, list):
        raise ManifestValidationError("Observed unidentified_slots must be an array.")
    unknown_identities = set()
    for item in unknown:
        if not isinstance(item, dict) or set(item) != UNKNOWN_SLOT_KEYS:
            raise ManifestValidationError(f"Unknown slot fields must be exactly: {sorted(UNKNOWN_SLOT_KEYS)}")
        identity = (item["category"], item["slot_index"])
        if (
            item["category"] not in config_by_category
            or not isinstance(item["slot_index"], int)
            or item["slot_index"] < 1
            or item["slot_index"] > config_by_category[item["category"]]["unlocked_slots"]
            or identity in unknown_identities
            or not isinstance(item["label"], str)
            or not item["label"].strip()
        ):
            raise ManifestValidationError(f"Invalid unidentified slot: {item}")
        unknown_identities.add(identity)
    if len(identified) + len(unknown) != observed["occupied_slots"]:
        raise ManifestValidationError("Observed identified and unidentified slots do not match occupied_slots.")
    if observed["occupied_slots"] != sum(item["unlocked_slots"] for item in configurations):
        raise ManifestValidationError("Observed occupancy must match the account's currently unlocked slot capacity.")
    return payload


def _report(payload: dict[str, Any], definitions: dict[str, RuneDefinition], dry_run: bool) -> dict[str, Any]:
    category_counts = Counter(definitions[item["slug"]].category for item in payload["runes"])
    stage_counts = Counter(STAGE_BY_KEY[item["evolution_stage_key"]]["display_name"] for item in payload["runes"])
    return {
        "dry_run": dry_run,
        "manifest_runes": len(payload["runes"]),
        "matched_catalog_definitions": len(definitions),
        "category_counts": dict(sorted(category_counts.items())),
        "evolution_stage_counts": dict(sorted(stage_counts.items())),
        "highest_evolution_level": max(item["evolution_level"] for item in payload["runes"]),
        "runes_above_epic": sum(item["evolution_level"] > 4 for item in payload["runes"]),
        "runes_legendary_or_higher": sum(item["evolution_level"] >= 7 for item in payload["runes"]),
        "equipped_count": sum(bool(item["equipped"]) for item in payload["runes"]),
        "unknown_slugs": [],
        "conflicts": [],
        "runes_added": 0,
        "runes_updated": 0,
        "runes_unchanged": 0,
        "profile_added": 0,
        "profile_updated": 0,
        "profile_unchanged": 0,
        "hero_added": 0,
        "hero_updated": 0,
        "hero_unchanged": 0,
        "slot_configurations_added": 0,
        "slot_configurations_updated": 0,
        "slot_configurations_unchanged": 0,
        "current_build_added": 0,
        "current_build_updated": 0,
        "current_build_unchanged": 0,
        "identified_equipped_slots": len(payload["observed_equipped_snapshot"]["identified_rune_slugs"]),
        "unidentified_equipped_slots": len(payload["observed_equipped_snapshot"]["unidentified_slots"]),
        "observed_occupied_slots": payload["observed_equipped_snapshot"]["occupied_slots"],
        "consistency_warning": payload["observed_equipped_snapshot"]["consistency_warning"],
    }


def import_manifest(db: Session, payload: dict[str, Any], *, dry_run: bool = True) -> dict[str, Any]:
    payload = validate_manifest(payload)
    stages = ensure_evolution_stages(db)
    slugs = [item["slug"] for item in payload["runes"]]
    definitions = {
        item.slug: item for item in db.scalars(select(RuneDefinition).where(RuneDefinition.slug.in_(slugs))).all()
    }
    unknown = sorted(set(slugs) - set(definitions))
    if unknown:
        raise ManifestValidationError(f"Unknown catalog rune slugs: {', '.join(unknown)}")

    profiles = db.scalars(select(AccountProfile).order_by(AccountProfile.id)).all()
    if len(profiles) > 1:
        raise ManifestValidationError("Multiple account profiles exist; the manifest account is ambiguous.")
    profile = profiles[0] if profiles else None
    existing_by_definition: dict[int, list[AccountRune]] = defaultdict(list)
    if profile:
        for rune in db.scalars(select(AccountRune).where(AccountRune.account_id == profile.id)).all():
            existing_by_definition[rune.rune_definition_id].append(rune)
    duplicate_slugs = sorted(
        definition.slug
        for definition in definitions.values()
        if len(existing_by_definition[definition.id]) > 1
    )
    if duplicate_slugs:
        raise ManifestValidationError(
            "Ambiguous duplicate AccountRune records for: " + ", ".join(duplicate_slugs)
        )

    report = _report(payload, definitions, dry_run)
    profile_values = {
        "display_name": payload["account_display_name"].strip(),
        "power": payload["observed_power"],
    }
    if profile is None:
        report["profile_added"] = 1
    elif any(getattr(profile, key) != value for key, value in profile_values.items()):
        report["profile_updated"] = 1
    else:
        report["profile_unchanged"] = 1

    hero = db.scalar(select(Hero).where(Hero.name == payload["active_hero"]))
    other_active = db.scalars(
        select(Hero).where(Hero.active.is_(True), Hero.name != payload["active_hero"])
    ).all()
    if hero is None:
        report["hero_added"] = 1
    elif not hero.active or other_active:
        report["hero_updated"] = 1
    else:
        report["hero_unchanged"] = 1

    existing_configs = {
        item.category: item
        for item in (
            db.scalars(select(AccountRuneSlotConfig).where(AccountRuneSlotConfig.account_id == profile.id)).all()
            if profile
            else []
        )
    }
    for item in payload["slot_configuration"]:
        existing = existing_configs.get(item["category"])
        if existing is None:
            report["slot_configurations_added"] += 1
        elif any(
            getattr(existing, key) != item[key]
            for key in ("unlocked_slots", "game_max_slots", "unlock_notes")
        ) or existing.unlock_requirements_json != (
            json.dumps(item["unlock_requirements"], sort_keys=True) if item["unlock_requirements"] is not None else None
        ):
            report["slot_configurations_updated"] += 1
        else:
            report["slot_configurations_unchanged"] += 1

    desired_fields = ("equipped", "equipped_slot")
    for item in payload["runes"]:
        definition = definitions[item["slug"]]
        stage = stages[item["evolution_stage_key"]]
        existing = existing_by_definition.get(definition.id, [])
        if not existing:
            report["runes_added"] += 1
        elif existing[0].evolution_stage_id != stage.id or any(
            getattr(existing[0], key) != item[key] for key in desired_fields
        ) or (item["notes"] is not None and existing[0].notes != item["notes"]):
            report["runes_updated"] += 1
        else:
            report["runes_unchanged"] += 1

    observed = payload["observed_equipped_snapshot"]
    current_builds = db.scalars(
        select(Build).where(Build.name.in_((observed["name"], "Current Equipped")))
    ).all()
    if len(current_builds) > 1:
        raise ManifestValidationError("Multiple Current Equipped builds exist; rename must be resolved manually.")
    current_build = current_builds[0] if current_builds else None
    desired_slugs = set(observed["identified_rune_slugs"])
    manifest_by_slug = {item["slug"]: item for item in payload["runes"]}
    desired_rune_slots = {
        slug: f"{definitions[slug].category} {manifest_by_slug[slug]['equipped_slot']}"
        for slug in desired_slugs
    }
    desired_unknown = {
        (item["category"], item["slot_index"], item["label"])
        for item in observed["unidentified_slots"]
    }
    existing_rune_slots = (
        {link.account_rune.rune_definition.slug: link.slot_label for link in current_build.rune_links}
        if current_build
        else {}
    )
    existing_unknown = (
        {(item.category, item.slot_index, item.label) for item in current_build.unknown_rune_slots}
        if current_build
        else set()
    )
    desired_build_values = {
        "name": observed["name"],
        "purpose": "Observed account state",
        "status": observed["status"],
        "confidence": observed["confidence"],
        "notes": observed["consistency_warning"],
    }
    if current_build is None:
        report["current_build_added"] = 1
    elif (
        any(getattr(current_build, key) != value for key, value in desired_build_values.items())
        or existing_rune_slots != desired_rune_slots
        or existing_unknown != desired_unknown
        or (hero and current_build.hero_id != hero.id)
    ):
        report["current_build_updated"] = 1
    else:
        report["current_build_unchanged"] = 1

    if dry_run:
        return report

    try:
        if profile is None:
            profile = AccountProfile(**profile_values)
            db.add(profile)
            db.flush()
        else:
            for key, value in profile_values.items():
                setattr(profile, key, value)

        if hero is None:
            hero = Hero(name=payload["active_hero"], active=True)
            db.add(hero)
        else:
            hero.active = True
        for item in other_active:
            item.active = False

        db.flush()
        for item in payload["slot_configuration"]:
            config = existing_configs.get(item["category"])
            if config is None:
                config = AccountRuneSlotConfig(account_id=profile.id, category=item["category"])
                db.add(config)
            for key in ("unlocked_slots", "game_max_slots", "unlock_notes"):
                setattr(config, key, item[key])
            config.unlock_requirements_json = (
                json.dumps(item["unlock_requirements"], sort_keys=True)
                if item["unlock_requirements"] is not None else None
            )

        account_runes_by_slug: dict[str, AccountRune] = {}
        for item in payload["runes"]:
            definition = definitions[item["slug"]]
            stage: RuneEvolutionStage = stages[item["evolution_stage_key"]]
            existing = existing_by_definition.get(definition.id, [])
            if existing:
                account_rune = existing[0]
            else:
                account_rune = AccountRune(
                    account_id=profile.id,
                    rune_definition_id=definition.id,
                    quantity=item["quantity"],
                    verified=item["verified"],
                    notes=item["notes"],
                )
                db.add(account_rune)
            for key in desired_fields:
                setattr(account_rune, key, item[key])
            if item["notes"] is not None:
                account_rune.notes = item["notes"]
            account_rune.evolution_stage_id = stage.id
            account_rune.rarity = stage.rarity_family
            account_rune.enhancement_level = stage.plus_rank or 0
            account_runes_by_slug[item["slug"]] = account_rune
        db.flush()

        if current_build is None:
            current_build = Build(name=observed["name"], hero_id=hero.id)
            db.add(current_build)
        current_build.hero_id = hero.id
        for key, value in desired_build_values.items():
            setattr(current_build, key, value)
        target_links = {
            account_runes_by_slug[slug].id: desired_rune_slots[slug]
            for slug in observed["identified_rune_slugs"]
        }
        if {link.account_rune_id: link.slot_label for link in current_build.rune_links} != target_links:
            current_build.rune_links = [
                BuildRune(account_rune_id=item_id, slot_label=target_links[item_id])
                for item_id in sorted(target_links)
            ]
        if {(item.category, item.slot_index, item.label) for item in current_build.unknown_rune_slots} != desired_unknown:
            current_build.unknown_rune_slots = [
                BuildUnknownRuneSlot(
                    category=item["category"],
                    slot_index=item["slot_index"],
                    label=item["label"],
                    notes="Identity not yet matched to a catalog inventory record.",
                )
                for item in observed["unidentified_slots"]
            ]
        db.commit()
    except Exception:
        db.rollback()
        raise
    return report
