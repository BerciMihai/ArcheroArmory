from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import RuneEvolutionStage, RuneEvolutionTransition


SOURCE_REVISION = "1848"
VERIFICATION_STATUS = "single_source"
STAGE_DEFINITIONS: tuple[dict[str, Any], ...] = (
    {"evolution_level": 1, "stage_key": "normal", "display_name": "Normal", "rarity_family": "Normal", "plus_rank": 0, "next_stage_key": "fine"},
    {"evolution_level": 2, "stage_key": "fine", "display_name": "Fine", "rarity_family": "Fine", "plus_rank": 0, "next_stage_key": "rare"},
    {"evolution_level": 3, "stage_key": "rare", "display_name": "Rare", "rarity_family": "Rare", "plus_rank": 0, "next_stage_key": "epic"},
    {"evolution_level": 4, "stage_key": "epic", "display_name": "Epic", "rarity_family": "Epic", "plus_rank": 0, "next_stage_key": "epic-plus-1"},
    {"evolution_level": 5, "stage_key": "epic-plus-1", "display_name": "Epic +1", "rarity_family": "Epic", "plus_rank": 1, "next_stage_key": "epic-plus-2"},
    {"evolution_level": 6, "stage_key": "epic-plus-2", "display_name": "Epic +2", "rarity_family": "Epic", "plus_rank": 2, "next_stage_key": "legendary"},
    {"evolution_level": 7, "stage_key": "legendary", "display_name": "Legendary", "rarity_family": "Legendary", "plus_rank": 0, "next_stage_key": "legendary-plus-1"},
    {"evolution_level": 8, "stage_key": "legendary-plus-1", "display_name": "Legendary +1", "rarity_family": "Legendary", "plus_rank": 1, "next_stage_key": "legendary-plus-2"},
    {"evolution_level": 9, "stage_key": "legendary-plus-2", "display_name": "Legendary +2", "rarity_family": "Legendary", "plus_rank": 2, "next_stage_key": "legendary-plus-3"},
    {"evolution_level": 10, "stage_key": "legendary-plus-3", "display_name": "Legendary +3", "rarity_family": "Legendary", "plus_rank": 3, "next_stage_key": "mythic"},
    {"evolution_level": 11, "stage_key": "mythic", "display_name": "Mythic", "rarity_family": "Mythic", "plus_rank": 0, "next_stage_key": None},
)

STAGE_BY_KEY = {item["stage_key"]: item for item in STAGE_DEFINITIONS}
STAGE_BY_DISPLAY_NAME = {item["display_name"].casefold(): item for item in STAGE_DEFINITIONS}


def requirements_for(item: dict[str, Any]) -> str | None:
    if not item["next_stage_key"]:
        return None
    return json.dumps(
        {
            "fodder": {
                "quantity": 2,
                "match": "exact_duplicate",
                "stage_key": item["stage_key"],
            },
            "result_stage_key": item["next_stage_key"],
        },
        sort_keys=True,
    )


def ensure_evolution_stages(db: Session) -> dict[str, RuneEvolutionStage]:
    existing = {item.stage_key: item for item in db.scalars(select(RuneEvolutionStage)).all()}
    for definition in STAGE_DEFINITIONS:
        item = existing.get(definition["stage_key"])
        if item is None:
            item = RuneEvolutionStage(stage_key=definition["stage_key"])
            db.add(item)
            existing[definition["stage_key"]] = item
        item.evolution_level = definition["evolution_level"]
        item.display_name = definition["display_name"]
        item.rarity_family = definition["rarity_family"]
        item.plus_rank = definition["plus_rank"]
        item.sort_order = definition["evolution_level"]
        item.upgrade_cost_json = None
        item.upgrade_requirements_json = requirements_for(definition)
        item.source_revision = SOURCE_REVISION
        item.verification_status = VERIFICATION_STATUS
    db.flush()
    return existing


def ensure_evolution_transitions(db: Session) -> list[RuneEvolutionTransition]:
    stages = ensure_evolution_stages(db)
    existing = {
        (item.from_stage.stage_key, item.to_stage.stage_key): item
        for item in db.scalars(select(RuneEvolutionTransition)).all()
    }
    result: list[RuneEvolutionTransition] = []
    for definition in STAGE_DEFINITIONS:
        next_key = definition["next_stage_key"]
        if next_key is None:
            continue
        key = (definition["stage_key"], next_key)
        item = existing.get(key)
        if item is None:
            item = RuneEvolutionTransition(
                from_stage_id=stages[key[0]].id,
                to_stage_id=stages[key[1]].id,
            )
            db.add(item)
        item.required_copy_count = 2
        item.required_materials_json = None
        item.gold_cost = None
        item.other_costs_json = None
        item.requirements_text = "2 exact duplicate runes at the current evolution stage"
        item.source_section = "Rune Workshop"
        item.source_revision = SOURCE_REVISION
        item.verification_status = VERIFICATION_STATUS
        result.append(item)
    db.flush()
    return result


def next_stage(stage: RuneEvolutionStage, stages: dict[str, RuneEvolutionStage]) -> RuneEvolutionStage | None:
    definition = STAGE_BY_KEY[stage.stage_key]
    key = definition["next_stage_key"]
    return stages.get(key) if key else None


def legacy_stage_key(rarity: str, enhancement_level: int = 0) -> str:
    normalized = re.sub(r"\s+", " ", rarity.strip())
    normalized = re.sub(r"\s*\+\s*", " +", normalized)
    if enhancement_level:
        if re.search(r"\+\d+$", normalized):
            raise ValueError(f"Ambiguous legacy evolution values: {rarity} +{enhancement_level}")
        normalized = f"{normalized} +{enhancement_level}"
    definition = STAGE_BY_DISPLAY_NAME.get(normalized.casefold())
    if definition is None:
        raise ValueError(f"Unknown legacy evolution stage: {normalized}")
    return definition["stage_key"]
