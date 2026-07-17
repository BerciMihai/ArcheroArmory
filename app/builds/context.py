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
    AccountRuneEnchantment,
    AccountRuneSlotConfig,
    Build,
    BuildRune,
    CatalogSourceRecord,
    Hero,
    RuneBaseStat,
    RuneDefinition,
    RuneEnchantment,
    RuneEvolutionStage,
    RuneEvolutionTransition,
    RuneTier,
    RUNE_CATEGORIES,
)


SCHEMA_VERSION = 5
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
        "enchantment_key": item.source_cell_id,
        "availability": "available",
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
    slot_configurations = db.scalars(
        select(AccountRuneSlotConfig).order_by(AccountRuneSlotConfig.category)
    ).unique().all()
    current_build = db.scalars(
        select(Build)
        .options(
            joinedload(Build.rune_links).joinedload(BuildRune.account_rune).joinedload(AccountRune.rune_definition),
            joinedload(Build.rune_links).joinedload(BuildRune.account_rune).joinedload(AccountRune.evolution_stage),
            joinedload(Build.unknown_rune_slots),
        )
        .where(Build.name.like("Current Equipped%"))
        .order_by(Build.name.desc())
    ).unique().first()
    definitions = db.scalars(
        select(RuneDefinition)
        .options(
            joinedload(RuneDefinition.aliases),
            joinedload(RuneDefinition.tiers),
            joinedload(RuneDefinition.tiers).joinedload(RuneTier.evolution_stage),
            joinedload(RuneDefinition.source_records).joinedload(CatalogSourceRecord.catalog_source),
        )
        .order_by(RuneDefinition.category, RuneDefinition.slug)
    ).unique().all()
    definition_by_id = {item.id: item for item in definitions}
    owned = db.scalars(
        select(AccountRune)
        .options(
            joinedload(AccountRune.rune_definition),
            joinedload(AccountRune.evolution_stage),
            joinedload(AccountRune.enchantment_links).joinedload(AccountRuneEnchantment.rune_enchantment),
        )
        .join(AccountRune.evolution_stage)
        .order_by(AccountRune.rune_definition_id, RuneEvolutionStage.evolution_level)
    ).unique().all()
    base_stats: dict[tuple[str, int], list[RuneBaseStat]] = defaultdict(list)
    for item in db.scalars(
        select(RuneBaseStat).order_by(RuneBaseStat.category, RuneBaseStat.evolution_stage_id, RuneBaseStat.stat_key)
    ).all():
        base_stats[(item.category, item.evolution_stage_id)].append(item)
    transitions = {
        item.from_stage_id: item
        for item in db.scalars(
            select(RuneEvolutionTransition).options(joinedload(RuneEvolutionTransition.to_stage))
        ).all()
    }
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
            item.evolution_stage.evolution_level,
        )
    )
    owned_payload = []
    for item in owned:
        definition = definition_by_id[item.rune_definition_id]
        tier = next((tier for tier in definition.tiers if tier.evolution_stage_id == item.evolution_stage_id), None)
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
        transition = transitions.get(item.evolution_stage_id)
        next_tier = next(
            (candidate for candidate in definition.tiers if transition and candidate.evolution_stage_id == transition.to_stage_id),
            None,
        )
        owned_payload.append(
            {
                "slug": definition.slug,
                "canonical_name": definition.canonical_name,
                "category": definition.category,
                "evolution_level": item.evolution_stage.evolution_level,
                "evolution_stage_key": item.evolution_stage.stage_key,
                "evolution_stage_name": item.evolution_stage.display_name,
                "rarity_family": item.evolution_stage.rarity_family,
                "plus_rank": item.evolution_stage.plus_rank or 0,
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
                    for stat in base_stats[(definition.category, item.evolution_stage_id)]
                ],
                "rune_tier": None
                if tier is None
                else {
                    "evolution_level": tier.evolution_stage.evolution_level,
                    "evolution_stage_key": tier.evolution_stage.stage_key,
                    "evolution_stage_name": tier.evolution_stage.display_name,
                    "effect_text": tier.effect_text,
                    "structured_effect": _json_value(tier.structured_effect_json),
                    "effect_semantics": tier.effect_semantics,
                },
                "next_stage": None if transition is None else {
                    "evolution_level": transition.to_stage.evolution_level,
                    "evolution_stage_key": transition.to_stage.stage_key,
                    "evolution_stage_name": transition.to_stage.display_name,
                    "required_copy_count": transition.required_copy_count,
                    "gold_cost": transition.gold_cost,
                    "required_materials": _json_value(transition.required_materials_json),
                    "requirements_text": transition.requirements_text,
                },
                "next_stage_rune_effect": None if next_tier is None else {
                    "effect_text": next_tier.effect_text,
                    "effect_semantics": next_tier.effect_semantics,
                },
                "normalized_effects": _effect_entries(tier),
                "enchantments": [_enchantment_payload(entry) for entry in available_enchantments],
                "enchantment_inventory_status": item.enchantment_inventory_status,
                "enchantment_inventory_verification_source": item.enchantment_inventory_verification_source,
                "enchantment_inventory_source_capture_reference": item.enchantment_inventory_source_capture_reference,
                "enchantment_inventory_observed_at": (
                    item.enchantment_inventory_observed_at.isoformat() + "Z"
                    if item.enchantment_inventory_observed_at
                    else None
                ),
                "confirmed_active_enchantments": [
                    {
                        "enchantment_key": link.rune_enchantment.source_cell_id,
                        "tier_label": link.rune_enchantment.tier_label,
                        "effect_text": link.observed_effect_text,
                        "slot_index": link.slot_index,
                        "verification_source": link.verification_source,
                        "source_capture_reference": link.source_capture_reference,
                        "observed_at": link.observed_at.isoformat() + "Z" if link.observed_at else None,
                    }
                    for link in sorted(item.enchantment_links, key=lambda value: value.rune_enchantment.source_cell_id)
                    if link.active and link.verified
                ],
                "unverified_active_enchantments": [
                    {
                        "enchantment_key": link.rune_enchantment.source_cell_id,
                        "tier_label": link.rune_enchantment.tier_label,
                        "effect_text": link.observed_effect_text,
                        "slot_index": link.slot_index,
                        "verification_source": link.verification_source,
                        "source_capture_reference": link.source_capture_reference,
                        "observed_at": link.observed_at.isoformat() + "Z" if link.observed_at else None,
                    }
                    for link in sorted(item.enchantment_links, key=lambda value: value.rune_enchantment.source_cell_id)
                    if link.active and not link.verified
                ],
                "available_enchantment_references": [
                    {"enchantment_key": entry.source_cell_id, "tier_label": entry.tier_label}
                    for entry in available_enchantments
                ],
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
    total_capacity = sum(item.unlocked_slots for item in slot_configurations)
    unknown_slots = (
        [
            {
                "category": item.category,
                "slot_index": item.slot_index,
                "label": item.label,
            }
            for item in sorted(current_build.unknown_rune_slots, key=lambda item: (item.category, item.slot_index))
        ]
        if current_build
        else []
    )
    observed_occupied = len(equipped) + len(unknown_slots)
    configuration_by_category = {item.category: item for item in slot_configurations}
    slot_occupancy_by_category = {
        category: {
            "identified": len(equipped_by_category.get(category, [])),
            "unidentified": sum(item["category"] == category for item in unknown_slots),
            "occupied": len(equipped_by_category.get(category, []))
            + sum(item["category"] == category for item in unknown_slots),
            "unlocked_capacity": configuration_by_category[category].unlocked_slots,
            "game_max_slots": configuration_by_category[category].game_max_slots,
        }
        for category in RUNE_CATEGORIES
        if category in configuration_by_category
    }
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
        "rune_slot_configuration": [
            {
                "category": item.category,
                "unlocked_slots": item.unlocked_slots,
                "game_max_slots": item.game_max_slots,
                "unlock_notes": item.unlock_notes,
                "unlock_requirements": _json_value(item.unlock_requirements_json),
            }
            for item in slot_configurations
        ],
        "owned_runes": owned_payload,
        "current_equipped_summary": {
            "identified_count": len(equipped),
            "observed_occupied_slots": observed_occupied,
            "current_capacity": total_capacity,
            "completeness": f"{len(equipped)}/{total_capacity} identified" if total_capacity else None,
            "status": current_build.status if current_build else "draft",
            "confidence": current_build.confidence if current_build else None,
            "consistency_warning": current_build.notes if current_build and unknown_slots else None,
            "runes": [item["slug"] for item in equipped],
            "by_category": equipped_by_category,
            "slot_occupancy_by_category": slot_occupancy_by_category,
            "unidentified_slots": unknown_slots,
            "enchantment_inventory_warning": (
                f"{len([item for item in owned if item.equipped and item.enchantment_inventory_status in {'unknown', 'partially_recorded'}])} "
                "equipped enchantable rune still has unknown enchantment status: "
                + ", ".join(
                    item.rune_definition.canonical_name
                    for item in owned
                    if item.equipped and item.enchantment_inventory_status in {"unknown", "partially_recorded"}
                )
                + "."
                if any(
                    item.equipped and item.enchantment_inventory_status in {"unknown", "partially_recorded"}
                    for item in owned
                )
                else None
            ),
        },
        "catalog_alternatives": alternatives,
    }


def validate_build_context(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise BuildContextValidationError("Unsupported build-context schema version.")
    if set(payload) != {
        "schema_version",
        "account",
        "rune_slot_configuration",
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
