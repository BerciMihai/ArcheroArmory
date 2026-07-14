from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.catalog_sources import CatalogPayload, NormalizedRune, SourceMetadata
from app.catalog_sources.base import CATALOG_SCHEMA_VERSION
from app.models import RuneDefinition, RuneTier


DEFAULT_CATALOG_PATH = Path("catalog/runes.json")


@dataclass
class CatalogImportReport:
    additions: list[str] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.additions or self.changes)


def _definition_values(record: NormalizedRune) -> dict:
    return {
        "canonical_name": record.canonical_name,
        "slug": record.slug,
        "category": record.category,
        "description": record.description,
        "icon_key": record.icon_key,
        "active": record.active,
        "introduced_in_version": record.introduced_in_version,
        "deprecated_in_version": record.deprecated_in_version,
    }


def plan_catalog_import(db: Session, payload: CatalogPayload) -> CatalogImportReport:
    report = CatalogImportReport()
    by_slug = {item.slug: item for item in db.scalars(select(RuneDefinition)).all()}
    by_name = {(item.category, item.canonical_name.casefold()): item for item in by_slug.values()}
    for record in payload.runes:
        slug_match = by_slug.get(record.slug)
        name_match = by_name.get((record.category, record.canonical_name.casefold()))
        if slug_match and (slug_match.category != record.category or slug_match.canonical_name.casefold() != record.canonical_name.casefold()):
            report.conflicts.append(f"Slug '{record.slug}' already belongs to {slug_match.category} / {slug_match.canonical_name}.")
            continue
        if name_match and name_match.slug != record.slug:
            report.conflicts.append(f"{record.category} / {record.canonical_name} already uses slug '{name_match.slug}'.")
            continue
        existing = slug_match or name_match
        if existing is None:
            report.additions.append(record.slug)
            continue
        changed_fields = [key for key, value in _definition_values(record).items() if getattr(existing, key) != value]
        tiers = {tier.rarity: tier for tier in existing.tiers}
        for incoming in record.tiers:
            current = tiers.get(incoming.rarity)
            if current is None or current.effect_text != incoming.effect_text or current.effect_data_json != incoming.effect_data_json:
                changed_fields.append(f"tier:{incoming.rarity}")
        if changed_fields:
            report.changes.append(f"{record.slug} ({', '.join(changed_fields)})")
    return report


def apply_catalog_import(db: Session, payload: CatalogPayload, dry_run: bool = False) -> CatalogImportReport:
    definitions = db.scalars(select(RuneDefinition).options(joinedload(RuneDefinition.tiers))).unique().all()
    by_slug = {item.slug: item for item in definitions}
    by_name = {(item.category, item.canonical_name.casefold()): item for item in definitions}
    report = plan_catalog_import(db, payload)
    if dry_run or report.conflicts:
        return report
    for record in payload.runes:
        definition = by_slug.get(record.slug) or by_name.get((record.category, record.canonical_name.casefold()))
        if definition is None:
            definition = RuneDefinition(**_definition_values(record))
            db.add(definition)
            db.flush()
            by_slug[definition.slug] = definition
        else:
            for key, value in _definition_values(record).items():
                setattr(definition, key, value)
        tiers = {tier.rarity: tier for tier in definition.tiers}
        for incoming in record.tiers:
            tier = tiers.get(incoming.rarity)
            if tier is None:
                tier = RuneTier(rune_definition=definition, rarity=incoming.rarity)
                db.add(tier)
            tier.effect_text = incoming.effect_text
            tier.effect_data_json = incoming.effect_data_json
    db.commit()
    return report


def catalog_dict(db: Session, source: SourceMetadata) -> dict:
    definitions = db.scalars(
        select(RuneDefinition).options(joinedload(RuneDefinition.tiers)).order_by(RuneDefinition.category, RuneDefinition.canonical_name, RuneDefinition.slug)
    ).unique().all()
    return {
        "schema_version": CATALOG_SCHEMA_VERSION,
        "source": {
            "name": source.name,
            "attribution": source.attribution,
            "source_url": source.source_url,
            "synchronized_at": source.synchronized_at,
        },
        "runes": [
            {
                "canonical_name": item.canonical_name,
                "slug": item.slug,
                "category": item.category,
                "description": item.description,
                "icon_key": item.icon_key,
                "active": item.active,
                "introduced_in_version": item.introduced_in_version,
                "deprecated_in_version": item.deprecated_in_version,
                "tiers": [
                    {
                        "rarity": tier.rarity,
                        "effect_text": tier.effect_text,
                        "effect_data_json": json.loads(tier.effect_data_json) if tier.effect_data_json else None,
                    }
                    for tier in sorted(item.tiers, key=lambda value: value.rarity.casefold())
                ],
            }
            for item in definitions
        ],
    }


def write_catalog(db: Session, path: Path = DEFAULT_CATALOG_PATH, source: SourceMetadata | None = None) -> bool:
    default_source = SourceMetadata(name="ArcheroArmory normalized catalog", attribution="Community-maintained Archero 2 catalog")
    existing: dict | None = None
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = None
    if source is None and existing and isinstance(existing.get("source"), dict):
        raw = existing["source"]
        source = SourceMetadata(name=raw.get("name") or default_source.name, attribution=raw.get("attribution") or default_source.attribution, source_url=raw.get("source_url"), synchronized_at=raw.get("synchronized_at"))
    source = source or default_source
    candidate = catalog_dict(db, source)
    if existing == candidate:
        return False
    if existing:
        comparable_existing = {**existing, "source": {**existing.get("source", {}), "synchronized_at": None}}
        comparable_candidate = {**candidate, "source": {**candidate["source"], "synchronized_at": None}}
        if comparable_existing == comparable_candidate:
            return False
    synchronized = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    candidate["source"]["synchronized_at"] = synchronized
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(candidate, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return True
