import json
from pathlib import Path

import pytest
from sqlalchemy import select

from app.account.manifest import load_manifest
from app.evolution import STAGE_DEFINITIONS, ensure_evolution_stages, legacy_stage_key
from app.models import RuneEvolutionStage
from app.snapshot import validate_snapshot


ROOT = Path(__file__).parents[1]


def test_offline_workshop_progression_is_exact_and_unique(db_session):
    expected = [
        (1, "Normal"), (2, "Fine"), (3, "Rare"), (4, "Epic"),
        (5, "Epic +1"), (6, "Epic +2"), (7, "Legendary"),
        (8, "Legendary +1"), (9, "Legendary +2"),
        (10, "Legendary +3"), (11, "Mythic"),
    ]
    assert [(item["evolution_level"], item["display_name"]) for item in STAGE_DEFINITIONS] == expected
    stages = ensure_evolution_stages(db_session)
    assert len(stages) == len({item["stage_key"] for item in STAGE_DEFINITIONS}) == 11
    assert len({item["evolution_level"] for item in STAGE_DEFINITIONS}) == 11
    assert db_session.scalars(select(RuneEvolutionStage).order_by(RuneEvolutionStage.evolution_level)).all()[7].stage_key == "legendary-plus-1"


def test_legacy_mapping_rejects_impossible_combinations():
    assert legacy_stage_key("Epic", 2) == "epic-plus-2"
    assert legacy_stage_key("Legendary", 0) == "legendary"
    assert legacy_stage_key("Legendary", 1) == "legendary-plus-1"
    with pytest.raises(ValueError, match="Unknown legacy evolution stage"):
        legacy_stage_key("Rare", 2)
    with pytest.raises(ValueError, match="Ambiguous"):
        legacy_stage_key("Epic +2", 2)


def test_canonical_manifest_and_slot_unlock_levels():
    payload = load_manifest(ROOT / "shared/import_manifests/boszmeg-runes-2026-07-16.json")
    rootguard = next(item for item in payload["runes"] if item["slug"] == "rootguard")
    assert (rootguard["evolution_stage_key"], rootguard["evolution_level"]) == ("legendary-plus-1", 8)
    etched = next(item for item in payload["slot_configuration"] if item["category"] == "Etched")
    assert [item.get("all_equipped_non_etched_min_evolution_level") for item in etched["unlock_requirements"][:2]] == [6, 7]
    assert etched["unlock_requirements"][2]["condition"] is None


def test_schema_three_snapshot_is_upgraded_to_canonical_evolution():
    source = json.loads((ROOT / "shared/account_snapshot.json").read_text(encoding="utf-8"))
    source["schema_version"] = 3
    for config in source["account_rune_slot_configurations"]:
        config.pop("unlock_requirements", None)
    for item in source["account_runes"]:
        item["rarity"] = item.pop("rarity_family")
        item["enhancement_level"] = item.pop("plus_rank")
        for key in ("evolution_level", "evolution_stage_key", "evolution_stage_name"):
            item.pop(key)
    upgraded = validate_snapshot(source)
    assert upgraded["schema_version"] == 6
    assert all("evolution_stage_key" in item and "enhancement_level" not in item for item in upgraded["account_runes"])
