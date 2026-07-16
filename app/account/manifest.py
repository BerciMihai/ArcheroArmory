from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AccountProfile, AccountRune, Hero, RuneDefinition


SCHEMA_VERSION = 1
MANIFEST_KEYS = {
    "schema_version",
    "account_display_name",
    "observed_power",
    "active_hero",
    "observation_date",
    "verification_method",
    "catalog_source_revision",
    "runes",
}
RUNE_KEYS = {
    "slug",
    "rarity",
    "enhancement_level",
    "quantity",
    "equipped",
    "equipped_slot",
    "verified",
    "notes",
}


class ManifestValidationError(ValueError):
    """Raised when a public account manifest is invalid or ambiguous."""


def load_manifest(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestValidationError(f"Cannot read a valid manifest: {exc}") from exc
    return validate_manifest(payload)


def validate_manifest(payload: Any) -> dict[str, Any]:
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
        if not isinstance(item["rarity"], str) or not item["rarity"].strip():
            raise ManifestValidationError(f"Rune {slug} requires a rarity.")
        if not isinstance(item["enhancement_level"], int) or item["enhancement_level"] < 0:
            raise ManifestValidationError(f"Rune {slug} has an invalid enhancement_level.")
        if not isinstance(item["quantity"], int) or item["quantity"] < 1:
            raise ManifestValidationError(f"Rune {slug} has an invalid quantity.")
        if not isinstance(item["equipped"], bool) or not isinstance(item["verified"], bool):
            raise ManifestValidationError(f"Rune {slug} equipped and verified values must be booleans.")
        if item["equipped_slot"] is not None and not isinstance(item["equipped_slot"], str):
            raise ManifestValidationError(f"Rune {slug} has an invalid equipped_slot.")
        if item["notes"] is not None and not isinstance(item["notes"], str):
            raise ManifestValidationError(f"Rune {slug} has invalid notes.")
    return payload


def _report(payload: dict[str, Any], definitions: dict[str, RuneDefinition], dry_run: bool) -> dict[str, Any]:
    category_counts = Counter(definitions[item["slug"]].category for item in payload["runes"])
    rarity_counts = Counter(item["rarity"] for item in payload["runes"])
    return {
        "dry_run": dry_run,
        "manifest_runes": len(payload["runes"]),
        "matched_catalog_definitions": len(definitions),
        "category_counts": dict(sorted(category_counts.items())),
        "rarity_counts": dict(sorted(rarity_counts.items())),
        "equipped_count": sum(bool(item["equipped"]) for item in payload["runes"]),
        "enhanced_count": sum(item["enhancement_level"] > 0 for item in payload["runes"]),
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
    }


def import_manifest(db: Session, payload: dict[str, Any], *, dry_run: bool = True) -> dict[str, Any]:
    payload = validate_manifest(payload)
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

    desired_fields = (
        "rarity",
        "enhancement_level",
        "quantity",
        "equipped",
        "equipped_slot",
        "verified",
        "notes",
    )
    for item in payload["runes"]:
        definition = definitions[item["slug"]]
        existing = existing_by_definition.get(definition.id, [])
        if not existing:
            report["runes_added"] += 1
        elif any(getattr(existing[0], key) != item[key] for key in desired_fields):
            report["runes_updated"] += 1
        else:
            report["runes_unchanged"] += 1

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

        for item in payload["runes"]:
            definition = definitions[item["slug"]]
            existing = existing_by_definition.get(definition.id, [])
            if existing:
                account_rune = existing[0]
            else:
                account_rune = AccountRune(
                    account_id=profile.id,
                    rune_definition_id=definition.id,
                )
                db.add(account_rune)
            for key in desired_fields:
                setattr(account_rune, key, item[key])
        db.commit()
    except Exception:
        db.rollback()
        raise
    return report
