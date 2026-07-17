from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import AccountRune, AccountRuneEnchantment, AccountRuneSlotConfig, Build, BuildRune, RuneDefinition


SCHEMA_VERSION = 5
DEFAULT_BUILD_LIBRARY_PATH = Path("shared/build_library.json")


def _rune_payload(link: BuildRune) -> dict:
    rune = link.account_rune
    tier = next((item for item in rune.rune_definition.tiers if item.evolution_stage_id == rune.evolution_stage_id), None)
    return {
        "slug": rune.rune_definition.slug,
        "category": rune.rune_definition.category,
        "slot_label": link.slot_label,
        "evolution_level": rune.evolution_stage.evolution_level,
        "evolution_stage_key": rune.evolution_stage.stage_key,
        "evolution_stage_name": rune.evolution_stage.display_name,
        "rarity_family": rune.evolution_stage.rarity_family,
        "plus_rank": rune.evolution_stage.plus_rank or 0,
        "current_rune_effect": None if tier is None else {
            "effect_text": tier.effect_text,
            "effect_semantics": tier.effect_semantics,
        },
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
            {
                "enchantment_key": item.rune_enchantment.source_cell_id,
                "tier_label": item.rune_enchantment.tier_label,
            }
            for item in sorted(rune.enchantment_links, key=lambda value: value.rune_enchantment.source_cell_id)
            if item.active and not item.verified
        ],
        "icon": {"availability": "runtime_local_or_placeholder", "route": f"/catalog/runes/{rune.rune_definition.slug}/icon"},
    }


def create_build_library(db: Session) -> dict:
    configurations = db.scalars(
        select(AccountRuneSlotConfig).order_by(AccountRuneSlotConfig.category)
    ).all()
    builds = db.scalars(
        select(Build)
        .options(
            joinedload(Build.hero),
            joinedload(Build.rune_links).joinedload(BuildRune.account_rune).joinedload(AccountRune.rune_definition).joinedload(RuneDefinition.tiers),
            joinedload(Build.rune_links).joinedload(BuildRune.account_rune).joinedload(AccountRune.evolution_stage),
            joinedload(Build.rune_links).joinedload(BuildRune.account_rune).joinedload(AccountRune.enchantment_links).joinedload(AccountRuneEnchantment.rune_enchantment),
            joinedload(Build.unknown_rune_slots),
        )
        .order_by(Build.name)
    ).unique().all()
    capacity = {item.category: item.unlocked_slots for item in configurations}
    return {
        "schema_version": SCHEMA_VERSION,
        "slot_configuration": [
            {
                "category": item.category,
                "unlocked_slots": item.unlocked_slots,
                "game_max_slots": item.game_max_slots,
                "unlock_requirements": json.loads(item.unlock_requirements_json) if item.unlock_requirements_json else None,
            }
            for item in configurations
        ],
        "builds": [
            {
                "name": build.name,
                "purpose": build.purpose,
                "hero": build.hero.name,
                "status": build.status,
                "confidence": build.confidence,
                "notes": build.notes,
                "configured_slots": len(build.rune_links),
                "current_capacity": sum(capacity.values()),
                "available_slots": sum(capacity.values()),
                "completeness": f"{len(build.rune_links)}/{sum(capacity.values())}",
                "enchantment_inventory_warning": (
                    f"{len([link for link in build.rune_links if link.account_rune.enchantment_inventory_status in {'unknown', 'partially_recorded'}])} "
                    "equipped enchantable rune still has unknown enchantment status: "
                    + ", ".join(
                        link.account_rune.rune_definition.canonical_name
                        for link in build.rune_links
                        if link.account_rune.enchantment_inventory_status in {"unknown", "partially_recorded"}
                    )
                    + "."
                    if any(
                        link.account_rune.enchantment_inventory_status in {"unknown", "partially_recorded"}
                        for link in build.rune_links
                    )
                    else None
                ),
                "runes": [
                    _rune_payload(link)
                    for link in sorted(build.rune_links, key=lambda value: (value.slot_label or "", value.account_rune.rune_definition.slug))
                ],
                "unknown_rune_slots": [
                    {"category": item.category, "slot_index": item.slot_index, "label": item.label}
                    for item in sorted(build.unknown_rune_slots, key=lambda value: (value.category, value.slot_index))
                ],
            }
            for build in builds
        ],
    }


def write_build_library(db: Session, path: Path = DEFAULT_BUILD_LIBRARY_PATH) -> bool:
    payload = create_build_library(db)
    if path.exists():
        try:
            if json.loads(path.read_text(encoding="utf-8")) == payload:
                return False
        except (OSError, json.JSONDecodeError):
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return True
