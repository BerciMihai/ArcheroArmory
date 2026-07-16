from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    AccountProfile,
    AccountRune,
    CatalogSourceRecord,
    Hero,
    RuneBaseStat,
    RuneDefinition,
    RuneEnchantment,
    RuneTier,
    RUNE_CATEGORIES,
)


SCHEMA_VERSION = 1
DEFAULT_BUILD_CONTEXT_PATH = Path("shared/build_context.json")
FORBIDDEN_PATTERNS = (
    re.compile(r"[A-Za-z]:\\"),
    re.compile(r"/(?:Users|home|var|tmp)/", re.IGNORECASE),
    re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    re.compile(r"\b(?:DATABASE_URL|API_KEY|TOKEN|PASSWORD|SECRET)\s*=", re.IGNORECASE),
    re.compile(r"\b(?:github_pat_|gh[pousr]_|sk-)[A-Za-z0-9_-]{10,}"),
)


class BuildContextValidationError(ValueError):
    """Raised when an export could expose local or secret data."""


def _json_value(value: str | None) -> Any:
    if not value:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return None


def _effect_entries(tier: RuneTier | None) -> list[dict[str, Any]]:
    if tier is None:
        return []
    structured = _json_value(tier.structured_effect_json)
    if isinstance(structured, dict) and isinstance(structured.get("effects"), list):
        return structured["effects"]
    if tier.effect_text:
        return [
            {
                "text": tier.effect_text,
                "stat": None,
                "operation": None,
                "value": None,
                "unit": None,
                "condition": None,
            }
        ]
    return []


def _enchantment_payload(item: RuneEnchantment) -> dict[str, Any]:
    return {
        "scope": "rune" if item.rune_definition_id is not None else "category",
        "tier_label": item.tier_label,
        "effect_text": item.effect_text,
        "structured_effect": _json_value(item.structured_effect_json),
        "source_name": item.source_name,
    }


def _catalog_revision(definitions: list[RuneDefinition]) -> str | None:
    revisions = sorted(
        {
            record.source_revision
            for definition in definitions
            for record in definition.source_records
            if record.observed and record.source_revision
        }
    )
    if not revisions:
        return None
    return revisions[-1]


def create_build_context(db: Session) -> dict[str, Any]:
    profile = db.scalar(select(AccountProfile).order_by(AccountProfile.id).limit(1))
    active_hero = db.scalar(select(Hero).where(Hero.active.is_(True)).order_by(Hero.id).limit(1))
    definitions = db.scalars(
        select(RuneDefinition)
        .options(
            joinedload(RuneDefinition.aliases),
            joinedload(RuneDefinition.tiers),
            joinedload(RuneDefinition.source_records).joinedload(CatalogSourceRecord.catalog_source),
        )
        .order_by(RuneDefinition.category, RuneDefinition.slug)
    ).unique().all()
    definition_by_id = {item.id: item for item in definitions}
    owned = db.scalars(
        select(AccountRune)
        .options(joinedload(AccountRune.rune_definition))
        .order_by(AccountRune.rune_definition_id, AccountRune.rarity, AccountRune.enhancement_level)
    ).all()
    base_stats: dict[tuple[str, str], list[RuneBaseStat]] = defaultdict(list)
    for item in db.scalars(
        select(RuneBaseStat).order_by(RuneBaseStat.category, RuneBaseStat.rarity, RuneBaseStat.stat_name)
    ).all():
        base_stats[(item.category, item.rarity)].append(item)
    enchantments: dict[tuple[str, int | None], list[RuneEnchantment]] = defaultdict(list)
    for item in db.scalars(
        select(RuneEnchantment).order_by(
            RuneEnchantment.category,
            RuneEnchantment.rune_definition_id,
            RuneEnchantment.tier_label,
            RuneEnchantment.source_cell_id,
        )
    ).all():
        enchantments[(item.category, item.rune_definition_id)].append(item)

    category_rank = {category: index for index, category in enumerate(RUNE_CATEGORIES)}
    owned.sort(
        key=lambda item: (
            category_rank.get(definition_by_id[item.rune_definition_id].category, 99),
            definition_by_id[item.rune_definition_id].slug,
            item.rarity,
            item.enhancement_level,
        )
    )
    owned_payload = []
    for item in owned:
        definition = definition_by_id[item.rune_definition_id]
        tier = next((tier for tier in definition.tiers if tier.rarity == item.rarity), None)
        available_enchantments = enchantments[(definition.category, None)] + enchantments[
            (definition.category, definition.id)
        ]
        attribution = sorted(
            {
                record.catalog_source.attribution_text
                for record in definition.source_records
                if record.observed and record.catalog_source
            }
        )
        owned_payload.append(
            {
                "slug": definition.slug,
                "canonical_name": definition.canonical_name,
                "category": definition.category,
                "rarity": item.rarity,
                "enhancement_level": item.enhancement_level,
                "quantity": item.quantity,
                "equipped": item.equipped,
                "verified": item.verified,
                "notes": item.notes,
                "base_stats": [
                    {
                        "stat_name": stat.stat_name,
                        "value": stat.value,
                        "unit": stat.unit,
                    }
                    for stat in base_stats[(definition.category, item.rarity)]
                ],
                "rune_tier": None
                if tier is None
                else {
                    "rarity": tier.rarity,
                    "effect_text": tier.effect_text,
                    "structured_effect": _json_value(tier.structured_effect_json),
                },
                "normalized_effects": _effect_entries(tier),
                "enchantments": [_enchantment_payload(entry) for entry in available_enchantments],
                "aliases": sorted(alias.alias for alias in definition.aliases),
                "verification_status": definition.verification_status,
                "source_attribution": attribution,
            }
        )

    equipped = [item for item in owned_payload if item["equipped"]]
    equipped_by_category = {
        category: [item["slug"] for item in equipped if item["category"] == category]
        for category in RUNE_CATEGORIES
        if any(item["category"] == category for item in equipped)
    }
    owned_slugs = {item["slug"] for item in owned_payload}
    alternatives = {
        category: [
            {
                "slug": definition.slug,
                "canonical_name": definition.canonical_name,
                "verification_status": definition.verification_status,
            }
            for definition in definitions
            if definition.category == category and definition.slug not in owned_slugs
        ]
        for category in RUNE_CATEGORIES
    }
    revision = _catalog_revision(definitions)
    return {
        "schema_version": SCHEMA_VERSION,
        "account": {
            "display_name": profile.display_name if profile else None,
            "power": profile.power if profile else None,
            "active_hero": active_hero.name if active_hero else None,
            "catalog_revision": revision,
        },
        "owned_runes": owned_payload,
        "current_equipped_summary": {
            "count": len(equipped),
            "runes": [item["slug"] for item in equipped],
            "by_category": equipped_by_category,
        },
        "catalog_alternatives": alternatives,
    }


def validate_build_context(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise BuildContextValidationError("Unsupported build-context schema version.")
    if set(payload) != {
        "schema_version",
        "account",
        "owned_runes",
        "current_equipped_summary",
        "catalog_alternatives",
    }:
        raise BuildContextValidationError("Unexpected build-context fields.")

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, nested in value.items():
                if key.lower() in {"id", "database_id", "local_path", "database_url", "ip_address"}:
                    raise BuildContextValidationError(f"Forbidden build-context key: {key}")
                walk(nested)
        elif isinstance(value, list):
            for nested in value:
                walk(nested)
        elif isinstance(value, str) and any(pattern.search(value) for pattern in FORBIDDEN_PATTERNS):
            raise BuildContextValidationError("Build context contains local, network, or credential-like data.")

    walk(payload)
    return payload


def write_build_context(db: Session, path: Path = DEFAULT_BUILD_CONTEXT_PATH) -> bool:
    payload = validate_build_context(create_build_context(db))
    if path.exists():
        try:
            if json.loads(path.read_text(encoding="utf-8")) == payload:
                return False
        except (OSError, json.JSONDecodeError):
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return True
