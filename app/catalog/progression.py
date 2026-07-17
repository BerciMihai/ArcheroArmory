from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    AccountRune,
    AccountRuneEnchantment,
    BuildRune,
    RuneBaseStat,
    RuneDefinition,
    RuneEnchantment,
    RuneEvolutionStage,
    RuneEvolutionTransition,
    RuneTier,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROGRESSION_CONTEXT_PATH = PROJECT_ROOT / "shared" / "rune_progression_context.json"


def decode_effects(value: str | None) -> list[dict]:
    if not value:
        return []
    try:
        payload = json.loads(value)
    except json.JSONDecodeError:
        return []
    return payload.get("effects", []) if isinstance(payload, dict) else []


def progression_rows(db: Session, definition: RuneDefinition, owned: AccountRune | None = None) -> list[dict]:
    stages = db.scalars(select(RuneEvolutionStage).order_by(RuneEvolutionStage.evolution_level)).all()
    stats = db.scalars(
        select(RuneBaseStat)
        .where(RuneBaseStat.category == definition.category)
        .options(joinedload(RuneBaseStat.evolution_stage))
    ).all()
    tiers = {item.evolution_stage_id: item for item in definition.tiers}
    transitions = {
        item.from_stage_id: item
        for item in db.scalars(
            select(RuneEvolutionTransition).options(
                joinedload(RuneEvolutionTransition.from_stage), joinedload(RuneEvolutionTransition.to_stage)
            )
        ).all()
    }
    result = []
    for stage in stages:
        tier = tiers.get(stage.id)
        transition = transitions.get(stage.id)
        result.append({
            "evolution_level": stage.evolution_level,
            "stage_key": stage.stage_key,
            "stage_name": stage.display_name,
            "rarity_family": stage.rarity_family,
            "plus_rank": stage.plus_rank or 0,
            "base_stats": [
                {"stat_key": item.stat_key, "display_name": item.display_name, "value": item.value, "unit": item.unit, "source_value_text": item.source_value_text}
                for item in sorted((value for value in stats if value.evolution_stage_id == stage.id), key=lambda value: value.stat_key)
            ],
            "rune_effect": None if tier is None else {
                "text": tier.effect_text,
                "source_effect_text": tier.source_effect_text,
                "effects": decode_effects(tier.structured_effect_json),
                "effect_semantics": tier.effect_semantics,
                "parsing_confidence": tier.parsing_confidence,
            },
            "transition_to_next": None if transition is None else {
                "next_stage_key": transition.to_stage.stage_key,
                "next_stage_name": transition.to_stage.display_name,
                "required_copy_count": transition.required_copy_count,
                "required_materials": json.loads(transition.required_materials_json) if transition.required_materials_json else None,
                "gold_cost": transition.gold_cost,
                "other_costs": json.loads(transition.other_costs_json) if transition.other_costs_json else None,
                "requirements_text": transition.requirements_text,
            },
            "owned": bool(owned and owned.evolution_stage.evolution_level >= stage.evolution_level),
            "current": bool(owned and owned.evolution_stage_id == stage.id),
        })
    return result


def _stage_payload(stage: RuneEvolutionStage) -> dict:
    return {
        "evolution_level": stage.evolution_level,
        "stage_key": stage.stage_key,
        "display_name": stage.display_name,
        "rarity_family": stage.rarity_family,
        "plus_rank": stage.plus_rank or 0,
        "source_revision": stage.source_revision,
        "verification_status": stage.verification_status,
    }


def progression_context(db: Session) -> dict:
    stages = db.scalars(select(RuneEvolutionStage).order_by(RuneEvolutionStage.evolution_level)).all()
    transitions = db.scalars(
        select(RuneEvolutionTransition)
        .options(joinedload(RuneEvolutionTransition.from_stage), joinedload(RuneEvolutionTransition.to_stage))
        .join(RuneEvolutionTransition.from_stage)
        .order_by(RuneEvolutionStage.evolution_level)
    ).all()
    stats = db.scalars(
        select(RuneBaseStat).options(joinedload(RuneBaseStat.evolution_stage)).order_by(RuneBaseStat.category, RuneBaseStat.stat_key)
    ).all()
    tiers = db.scalars(
        select(RuneTier)
        .options(joinedload(RuneTier.rune_definition), joinedload(RuneTier.evolution_stage))
        .join(RuneTier.rune_definition).join(RuneTier.evolution_stage)
        .order_by(RuneDefinition.slug, RuneEvolutionStage.evolution_level)
    ).all()
    enchantments = db.scalars(
        select(RuneEnchantment).options(joinedload(RuneEnchantment.rune_definition)).order_by(RuneEnchantment.category, RuneEnchantment.source_cell_id)
    ).all()
    owned = db.scalars(
        select(AccountRune)
        .options(
            joinedload(AccountRune.rune_definition).joinedload(RuneDefinition.tiers),
            joinedload(AccountRune.evolution_stage),
            joinedload(AccountRune.enchantment_links).joinedload(AccountRuneEnchantment.rune_enchantment),
        )
        .join(AccountRune.rune_definition).order_by(RuneDefinition.slug)
    ).unique().all()
    usage = dict(db.execute(select(BuildRune.account_rune_id, func.count(BuildRune.build_id)).group_by(BuildRune.account_rune_id)).all())
    icon_manifest_path = PROJECT_ROOT / "catalog" / "rune_icons_manifest.json"
    icon_map = {}
    if icon_manifest_path.exists():
        icon_map = {item["rune_slug"]: item["availability"] for item in json.loads(icon_manifest_path.read_text(encoding="utf-8"))["icons"]}
    owned_payload = []
    for rune in owned:
        rows = progression_rows(db, rune.rune_definition, rune)
        current_index = rune.evolution_stage.evolution_level - 1
        current = rows[current_index]
        next_row = rows[current_index + 1] if current_index + 1 < len(rows) else None
        current_stats = {item["stat_key"]: item for item in current["base_stats"]}
        next_gains = []
        if next_row:
            for item in next_row["base_stats"]:
                previous = current_stats.get(item["stat_key"])
                next_gains.append({**item, "delta": item["value"] - (previous["value"] if previous else 0)})
        owned_payload.append({
            "slug": rune.rune_definition.slug,
            "canonical_name": rune.rune_definition.canonical_name,
            "category": rune.rune_definition.category,
            "current_stage": _stage_payload(rune.evolution_stage),
            "equipped": rune.equipped,
            "equipped_slot": rune.equipped_slot,
            "build_usage_count": usage.get(rune.id, 0),
            "current_base_stats": current["base_stats"],
            "current_rune_effect": current["rune_effect"],
            "next_stage": None if next_row is None else {key: next_row[key] for key in ("evolution_level", "stage_key", "stage_name")},
            "next_stage_stat_gains": next_gains,
            "next_stage_rune_effect_gain": None if next_row is None else next_row["rune_effect"],
            "upgrade_requirements": current["transition_to_next"],
            "icon_availability": icon_map.get(rune.rune_definition.slug, "missing"),
            "enchantment_inventory_status": rune.enchantment_inventory_status,
            "enchantment_inventory_verification_source": rune.enchantment_inventory_verification_source,
            "enchantment_inventory_source_capture_reference": rune.enchantment_inventory_source_capture_reference,
            "enchantment_inventory_observed_at": (
                rune.enchantment_inventory_observed_at.isoformat() + "Z"
                if rune.enchantment_inventory_observed_at
                else None
            ),
            "confirmed_active_enchantments": [
                {
                    "enchantment_key": item.rune_enchantment.source_cell_id,
                    "tier_label": item.rune_enchantment.tier_label,
                    "effect_text": item.observed_effect_text,
                    "verification_source": item.verification_source,
                    "source_capture_reference": item.source_capture_reference,
                    "observed_at": item.observed_at.isoformat() + "Z" if item.observed_at else None,
                }
                for item in sorted(rune.enchantment_links, key=lambda value: value.rune_enchantment.source_cell_id)
                if item.active and item.verified
            ],
            "unverified_active_enchantments": [
                {"enchantment_key": item.rune_enchantment.source_cell_id, "tier_label": item.rune_enchantment.tier_label}
                for item in sorted(rune.enchantment_links, key=lambda value: value.rune_enchantment.source_cell_id)
                if item.active and not item.verified
            ],
            "available_enchantment_references": sorted(
                item.source_cell_id
                for item in enchantments
                if item.rune_definition_id == rune.rune_definition_id
            ),
        })
    return {
        "schema_version": 3,
        "catalog_revision": "1848",
        "evolution_stages": [_stage_payload(item) for item in stages],
        "transitions": [{
            "from_stage_key": item.from_stage.stage_key,
            "to_stage_key": item.to_stage.stage_key,
            "required_copy_count": item.required_copy_count,
            "required_materials": json.loads(item.required_materials_json) if item.required_materials_json else None,
            "gold_cost": item.gold_cost,
            "other_costs": json.loads(item.other_costs_json) if item.other_costs_json else None,
            "requirements_text": item.requirements_text,
            "source_section": item.source_section,
            "source_revision": item.source_revision,
            "verification_status": item.verification_status,
        } for item in transitions],
        "base_stats": [{
            "category": item.category, "evolution_stage_key": item.evolution_stage.stage_key,
            "evolution_level": item.evolution_stage.evolution_level, "stat_key": item.stat_key,
            "display_name": item.display_name, "value": item.value, "unit": item.unit,
            "source_value_text": item.source_value_text, "verification_status": item.verification_status,
        } for item in stats],
        "rune_tiers": [{
            "rune_slug": item.rune_definition.slug, "evolution_stage_key": item.evolution_stage.stage_key,
            "evolution_level": item.evolution_stage.evolution_level, "effect_text": item.effect_text,
            "source_effect_text": item.source_effect_text, "effects": decode_effects(item.structured_effect_json),
            "effect_semantics": item.effect_semantics, "parsing_confidence": item.parsing_confidence,
            "source_revision": item.source_revision, "verification_status": item.verification_status,
        } for item in tiers],
        "effect_semantics_summary": dict(sorted(Counter(item.effect_semantics for item in tiers).items())),
        "owned_rune_progression": owned_payload,
        "available_enchantments": [{
            "rune_slug": item.rune_definition.slug if item.rune_definition else None,
            "category": item.category, "tier_label": item.tier_label, "effect_text": item.effect_text,
            "effects": decode_effects(item.structured_effect_json), "status": "available_not_owned_active",
        } for item in enchantments],
    }


def write_progression_context(db: Session, path: Path = DEFAULT_PROGRESSION_CONTEXT_PATH) -> bool:
    rendered = json.dumps(progression_context(db), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if path.exists() and path.read_text(encoding="utf-8") == rendered:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered, encoding="utf-8")
    return True
