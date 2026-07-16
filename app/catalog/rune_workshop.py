from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.evolution import STAGE_DEFINITIONS, ensure_evolution_stages, ensure_evolution_transitions
from app.models import RuneBaseStat, RuneEvolutionTransition, RuneTier


DEFAULT_ANALYSIS_PATH = Path("reports/rune_workshop_progression_analysis.json")


@dataclass
class WorkshopImportReport:
    dry_run: bool
    stages: int
    transitions_added: int
    transitions_changed: int
    transitions_unchanged: int
    rune_tiers: int
    base_stats: int
    errors: list[str]

    def as_dict(self) -> dict:
        return asdict(self)


def _load(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    stages = payload.get("stages", [])
    expected = [(item["evolution_level"], item["display_name"]) for item in STAGE_DEFINITIONS]
    actual = [(item.get("evolution_level"), item.get("display_name")) for item in stages]
    if actual != expected:
        raise ValueError("Offline Rune Workshop progression conflicts with the canonical 11-stage sequence")
    if payload.get("source", {}).get("automated_fetch_performed") is not False:
        raise ValueError("Rune Workshop analysis must explicitly state that no automated fetch occurred")
    return payload


def import_workshop(db: Session, path: Path = DEFAULT_ANALYSIS_PATH, *, apply: bool) -> WorkshopImportReport:
    payload = _load(path)
    existing = {(item.from_stage_id, item.to_stage_id): item for item in db.scalars(select(RuneEvolutionTransition)).all()}
    stages = ensure_evolution_stages(db)
    expected_pairs = [(stages[item["stage_key"]].id, stages[item["next_stage_key"]].id) for item in STAGE_DEFINITIONS if item["next_stage_key"]]
    added = sum(pair not in existing for pair in expected_pairs)
    changed = sum(
        pair in existing and (
            existing[pair].required_copy_count != 2
            or existing[pair].gold_cost is not None
            or existing[pair].required_materials_json is not None
        )
        for pair in expected_pairs
    )
    report = WorkshopImportReport(
        dry_run=not apply,
        stages=len(payload["stages"]),
        transitions_added=added,
        transitions_changed=changed,
        transitions_unchanged=len(expected_pairs) - added - changed,
        rune_tiers=db.query(RuneTier).count(),
        base_stats=db.query(RuneBaseStat).count(),
        errors=[],
    )
    if apply:
        ensure_evolution_transitions(db)
        db.commit()
    else:
        db.rollback()
    return report
