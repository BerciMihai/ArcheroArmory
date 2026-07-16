from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.catalog.normalization import normalize_name
from app.catalog_sources import CatalogPayload, NormalizedRune, SourceMetadata
from app.catalog_sources.base import CATALOG_SCHEMA_VERSION
from app.evolution import ensure_evolution_stages, ensure_evolution_transitions, legacy_stage_key
from app.models import (
    CatalogConflict,
    CatalogSource,
    CatalogSourceRecord,
    RuneAlias,
    RuneBaseStat,
    RuneDefinition,
    RuneEnchantment,
    RuneTier,
)


DEFAULT_CATALOG_PATH = Path("catalog/runes.json")


@dataclass
class CatalogImportReport:
    additions: list[str] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    invalid: list[str] = field(default_factory=list)
    category_counts: dict[str, int] = field(default_factory=dict)
    alias_count: int = 0
    tier_effect_count: int = 0
    matched_account_runes: list[str] = field(default_factory=list)
    unmatched_account_runes: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.additions or self.changes)

    def counts(self) -> dict[str, int]:
        return {
            "added": len(self.additions),
            "changed": len(self.changes),
            "unchanged": len(self.unchanged),
            "conflicted": len(self.conflicts),
            "invalid": len(self.invalid),
        }


def stable_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def content_hash(value) -> str:
    return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()


def definition_payload(record: NormalizedRune) -> dict:
    return {
        "canonical_name": record.canonical_name,
        "slug": record.slug,
        "category": record.category,
        "concise_description": record.concise_description,
        "active": record.active,
        "introduced_in_version": record.introduced_in_version,
        "deprecated_in_version": record.deprecated_in_version,
        "effect_data_status": record.effect_data_status,
    }


def tier_payload(record: NormalizedRune, tier) -> dict:
    return {
        "rune_slug": record.slug,
        "rarity": tier.rarity,
        "effect_text": tier.effect_text,
        "structured_effect_json": json.loads(tier.structured_effect_json) if tier.structured_effect_json else None,
    }


def ensure_source(db: Session, metadata: SourceMetadata) -> CatalogSource:
    source = db.scalar(select(CatalogSource).where(CatalogSource.slug == metadata.slug))
    if source is None:
        source = CatalogSource(
            name=metadata.name,
            slug=metadata.slug,
            base_url=metadata.source_url or "manual://local-json",
            source_type=metadata.source_type,
            enabled=True,
            priority=100,
            attribution_text=metadata.attribution,
            terms_notes="Manual structured import; no automated website collection.",
        )
        db.add(source)
        db.flush()
    return source


def find_definition(db: Session, record: NormalizedRune) -> tuple[RuneDefinition | None, str | None]:
    by_slug = db.scalar(select(RuneDefinition).where(RuneDefinition.slug == record.slug))
    if by_slug:
        return by_slug, None
    normalized = normalize_name(record.canonical_name)
    candidates = db.scalars(select(RuneDefinition).where(RuneDefinition.category == record.category)).all()
    exact = [item for item in candidates if normalize_name(item.canonical_name) == normalized]
    if len(exact) == 1:
        return exact[0], None
    alias_links = db.scalars(
        select(RuneAlias).where(RuneAlias.normalized_alias == normalized).options(joinedload(RuneAlias.rune_definition))
    ).all()
    alias_matches = [item.rune_definition for item in alias_links if item.rune_definition.category == record.category]
    if len(alias_matches) == 1:
        return alias_matches[0], None
    incoming_aliases = {normalize_name(alias.alias) for alias in record.aliases}
    explicit_matches = [item for item in candidates if normalize_name(item.canonical_name) in incoming_aliases]
    explicit_matches = list({item.id: item for item in explicit_matches}.values())
    if len(explicit_matches) == 1:
        return explicit_matches[0], None
    if len(exact) > 1 or len(alias_matches) > 1 or len(explicit_matches) > 1:
        return None, f"Ambiguous normalized match for {record.category} / {record.canonical_name}."
    return None, None


def is_safe_explicit_alias_match(definition: RuneDefinition, record: NormalizedRune) -> bool:
    existing_name = normalize_name(definition.canonical_name)
    canonical_name = normalize_name(record.canonical_name)
    return any(
        normalize_name(alias.alias) == existing_name
        and (alias.alias_type == "former_name" or normalize_name(alias.alias) == canonical_name)
        for alias in record.aliases
    )


def plan_catalog_import(db: Session, payload: CatalogPayload) -> CatalogImportReport:
    report = CatalogImportReport(
        category_counts={category: sum(1 for item in payload.runes if item.category == category) for category in sorted({item.category for item in payload.runes})},
        alias_count=sum(len(item.aliases) for item in payload.runes),
        tier_effect_count=sum(len(item.tiers) for item in payload.runes),
    )
    for record in payload.runes:
        definition, ambiguity = find_definition(db, record)
        if ambiguity:
            report.conflicts.append(ambiguity)
            continue
        if definition is None:
            report.additions.append(record.slug)
            continue
        differences = []
        explicit_alias_match = is_safe_explicit_alias_match(definition, record)
        for field_name, incoming in definition_payload(record).items():
            if field_name == "slug":
                continue
            if field_name == "canonical_name" and explicit_alias_match:
                continue
            if field_name == "effect_data_status" and definition.effect_data_status == "complete" and incoming == "pending_detailed_import":
                continue
            if getattr(definition, field_name) != incoming:
                differences.append(field_name)
                report.conflicts.append(f"{record.slug}: conflicting {field_name}.")
        tiers = {tier.rarity.casefold(): tier for tier in definition.tiers}
        for incoming in record.tiers:
            tier = tiers.get(incoming.rarity.casefold())
            if tier is None:
                differences.append(f"tier:{incoming.rarity}")
            elif tier.effect_text != incoming.effect_text or tier.structured_effect_json != incoming.structured_effect_json:
                differences.append(f"tier:{incoming.rarity}")
                report.conflicts.append(f"{record.slug}: conflicting tier {incoming.rarity}.")
        if differences:
            report.changes.append(f"{record.slug} ({', '.join(differences)})")
        else:
            report.unchanged.append(record.slug)
    return report


def _record_source(
    db: Session,
    source: CatalogSource,
    entity_type: str,
    payload: dict,
    source_url: str,
    source_name: str,
    definition: RuneDefinition | None,
    tier: RuneTier | None = None,
    external_id: str | None = None,
    source_revision: str | None = None,
    source_last_edited: datetime | None = None,
) -> CatalogSourceRecord:
    digest = content_hash(payload)
    existing = db.scalar(
        select(CatalogSourceRecord).where(
            CatalogSourceRecord.catalog_source_id == source.id,
            CatalogSourceRecord.entity_type == entity_type,
            CatalogSourceRecord.content_hash == digest,
        )
    )
    now = datetime.now(UTC).replace(tzinfo=None)
    if existing:
        existing.last_seen_at = now
        existing.observed = True
        existing.no_longer_observed_at = None
        existing.source_revision = source_revision
        existing.source_last_edited = source_last_edited
        return existing
    item = CatalogSourceRecord(
        catalog_source=source,
        external_id=external_id,
        entity_type=entity_type,
        rune_definition=definition,
        rune_tier=tier,
        source_url=source_url,
        source_name=source_name,
        source_category=payload.get("category"),
        source_rarity=payload.get("rarity"),
        source_effect_text=payload.get("effect_text"),
        source_revision=source_revision,
        source_last_edited=source_last_edited,
        normalized_payload_json=stable_json(payload),
        content_hash=digest,
        first_seen_at=now,
        last_seen_at=now,
        observed=True,
    )
    db.add(item)
    db.flush()
    return item


def _create_conflict(
    db: Session,
    entity_type: str,
    definition: RuneDefinition,
    tier: RuneTier | None,
    field_name: str,
    existing,
    incoming,
    incoming_record: CatalogSourceRecord,
) -> None:
    encoded_existing = stable_json(existing)
    encoded_incoming = stable_json(incoming)
    duplicate = db.scalar(
        select(CatalogConflict).where(
            CatalogConflict.incoming_source_record_id == incoming_record.id,
            CatalogConflict.field_name == field_name,
            CatalogConflict.existing_value_json == encoded_existing,
            CatalogConflict.incoming_value_json == encoded_incoming,
            CatalogConflict.status == "open",
        )
    )
    if duplicate:
        return
    previous = db.scalar(
        select(CatalogSourceRecord)
        .where(
            CatalogSourceRecord.id != incoming_record.id,
            CatalogSourceRecord.entity_type == entity_type,
            CatalogSourceRecord.rune_definition_id == definition.id,
        )
        .order_by(CatalogSourceRecord.last_seen_at.desc())
    )
    db.add(
        CatalogConflict(
            entity_type=entity_type,
            rune_definition=definition,
            rune_tier=tier,
            field_name=field_name,
            existing_value_json=encoded_existing,
            incoming_value_json=encoded_incoming,
            existing_source_record=previous,
            incoming_source_record=incoming_record,
            status="open",
        )
    )


def matching_source_count(db: Session, definition: RuneDefinition) -> int:
    definition_value = {
        "canonical_name": definition.canonical_name,
        "slug": definition.slug,
        "category": definition.category,
        "concise_description": definition.concise_description,
        "active": definition.active,
        "introduced_in_version": definition.introduced_in_version,
        "deprecated_in_version": definition.deprecated_in_version,
        "effect_data_status": definition.effect_data_status,
    }
    source_ids = set(
        db.scalars(
            select(CatalogSourceRecord.catalog_source_id).where(
                CatalogSourceRecord.rune_definition_id == definition.id,
                CatalogSourceRecord.entity_type == "rune_definition",
                CatalogSourceRecord.content_hash == content_hash(definition_value),
                CatalogSourceRecord.observed.is_(True),
            )
        ).all()
    )
    for tier in definition.tiers:
        tier_value = {
            "rune_slug": definition.slug,
            "rarity": tier.rarity,
            "effect_text": tier.effect_text,
            "structured_effect_json": json.loads(tier.structured_effect_json) if tier.structured_effect_json else None,
        }
        tier_sources = set(
            db.scalars(
                select(CatalogSourceRecord.catalog_source_id).where(
                    CatalogSourceRecord.rune_tier_id == tier.id,
                    CatalogSourceRecord.entity_type == "rune_tier",
                    CatalogSourceRecord.content_hash == content_hash(tier_value),
                    CatalogSourceRecord.observed.is_(True),
                )
            ).all()
        )
        source_ids &= tier_sources
    return len(source_ids)


def synchronize_catalog(db: Session, payload: CatalogPayload, dry_run: bool = True) -> CatalogImportReport:
    report = plan_catalog_import(db, payload)
    if dry_run:
        _report_account_matches(db, payload, report)
        return report
    evolution_stages = ensure_evolution_stages(db)

    source = ensure_source(db, payload.source)
    if not source.enabled:
        report.invalid.append(f"Source '{source.slug}' is disabled.")
        db.rollback()
        return report
    now = datetime.now(UTC).replace(tzinfo=None)
    source.last_sync_at = now
    observed_record_ids: set[int] = set()
    source_last_edited = datetime.fromisoformat(payload.source.last_modified.replace("Z", "+00:00")).replace(tzinfo=None) if payload.source.last_modified else None

    for record in payload.runes:
        definition, ambiguity = find_definition(db, record)
        if ambiguity:
            report.conflicts.append(ambiguity)
            continue
        is_new = definition is None
        explicit_alias_match = definition is not None and is_safe_explicit_alias_match(definition, record)
        if explicit_alias_match and definition is not None and definition.category == record.category:
            slug_owner = db.scalar(select(RuneDefinition).where(RuneDefinition.slug == record.slug, RuneDefinition.id != definition.id))
            if slug_owner is None:
                definition.canonical_name = record.canonical_name
                definition.slug = record.slug
        if definition is None:
            definition = RuneDefinition(
                canonical_name=record.canonical_name,
                slug=record.slug,
                category=record.category,
                concise_description=record.concise_description,
                icon_key=record.icon_key,
                active=record.active,
                introduced_in_version=record.introduced_in_version,
                deprecated_in_version=record.deprecated_in_version,
                verification_status=record.verification_status,
                effect_data_status=record.effect_data_status,
            )
            db.add(definition)
            db.flush()
        raw_definition = definition_payload(record)
        definition_record = _record_source(
            db,
            source,
            "rune_definition",
            raw_definition,
            record.source_url or payload.source.source_url or source.base_url,
            record.source_name or record.canonical_name,
            definition,
            external_id=record.external_id,
            source_revision=payload.source.revision_id,
            source_last_edited=source_last_edited,
        )
        observed_record_ids.add(definition_record.id)
        if not is_new:
            for field_name in ("canonical_name", "category", "concise_description", "active", "introduced_in_version", "deprecated_in_version", "effect_data_status"):
                existing = getattr(definition, field_name)
                incoming = raw_definition[field_name]
                if field_name == "effect_data_status" and existing == "complete" and incoming == "pending_detailed_import":
                    continue
                if existing != incoming:
                    _create_conflict(db, "rune_definition", definition, None, field_name, existing, incoming, definition_record)
                    message = f"{record.slug}: conflicting {field_name}."
                    if message not in report.conflicts:
                        report.conflicts.append(message)

        existing_aliases = {alias.normalized_alias: alias for alias in definition.aliases}
        for incoming_alias in record.aliases:
            normalized = normalize_name(incoming_alias.alias)
            collision = db.scalar(
                select(RuneAlias).where(
                    RuneAlias.normalized_alias == normalized,
                    RuneAlias.rune_definition_id != definition.id,
                )
            )
            if collision:
                report.conflicts.append(f"Alias '{incoming_alias.alias}' already belongs to another rune.")
                continue
            if normalized not in existing_aliases:
                alias = RuneAlias(
                    rune_definition=definition,
                    alias=incoming_alias.alias,
                    normalized_alias=normalized,
                    alias_type=incoming_alias.alias_type,
                    language=incoming_alias.language,
                )
                db.add(alias)
                existing_aliases[normalized] = alias

        tiers = {tier.evolution_stage.stage_key: tier for tier in definition.tiers}
        for incoming_tier in record.tiers:
            stage = evolution_stages[legacy_stage_key(incoming_tier.rarity)]
            tier = tiers.get(stage.stage_key)
            tier_is_new = tier is None
            rarity_changed_from: str | None = None
            if tier is None and incoming_tier.external_id:
                previous_external = db.scalar(
                    select(CatalogSourceRecord)
                    .options(joinedload(CatalogSourceRecord.rune_tier))
                    .where(
                        CatalogSourceRecord.catalog_source_id == source.id,
                        CatalogSourceRecord.entity_type == "rune_tier",
                        CatalogSourceRecord.external_id == incoming_tier.external_id,
                        CatalogSourceRecord.rune_definition_id == definition.id,
                    )
                    .order_by(CatalogSourceRecord.last_seen_at.desc())
                )
                if previous_external and previous_external.rune_tier:
                    tier = previous_external.rune_tier
                    rarity_changed_from = tier.rarity
                    tier_is_new = False
            if tier is None:
                tier = RuneTier(
                    rune_definition=definition,
                    evolution_stage_id=stage.id,
                    rarity=incoming_tier.rarity,
                    effect_text=incoming_tier.effect_text,
                    structured_effect_json=incoming_tier.structured_effect_json,
                )
                db.add(tier)
                db.flush()
                tiers[stage.stage_key] = tier
            raw_tier = tier_payload(record, incoming_tier)
            tier_record = _record_source(
                db,
                source,
                "rune_tier",
                raw_tier,
                incoming_tier.source_url or record.source_url or payload.source.source_url or source.base_url,
                f"{record.canonical_name} / {incoming_tier.rarity}",
                definition,
                tier,
                incoming_tier.external_id,
                payload.source.revision_id,
                source_last_edited,
            )
            observed_record_ids.add(tier_record.id)
            if rarity_changed_from is not None:
                _create_conflict(
                    db,
                    "rune_tier",
                    definition,
                    tier,
                    "rarity",
                    rarity_changed_from,
                    incoming_tier.rarity,
                    tier_record,
                )
                report.conflicts.append(f"{record.slug}: conflicting rarity {incoming_tier.rarity}.")
            if not tier_is_new:
                for field_name in ("effect_text", "structured_effect_json"):
                    existing = getattr(tier, field_name)
                    incoming = getattr(incoming_tier, field_name)
                    if existing != incoming:
                        _create_conflict(db, "rune_tier", definition, tier, field_name, existing, incoming, tier_record)
                        message = f"{record.slug}: conflicting tier {incoming_tier.rarity} {field_name}."
                        if message not in report.conflicts:
                            report.conflicts.append(message)

        source_count = matching_source_count(db, definition)
        if definition.verification_status not in ("in_game_verified",) and source_count >= 2:
            definition.verification_status = "corroborated"
        elif definition.verification_status == "unverified":
            definition.verification_status = "single_source"

    previous_records = db.scalars(
        select(CatalogSourceRecord).where(CatalogSourceRecord.catalog_source_id == source.id, CatalogSourceRecord.observed.is_(True))
    ).all()
    for prior in previous_records:
        if prior.id not in observed_record_ids:
            prior.observed = False
            prior.no_longer_observed_at = now
    source.last_successful_sync_at = now
    _report_account_matches(db, payload, report)
    db.commit()
    return report


def _report_account_matches(db: Session, payload: CatalogPayload, report: CatalogImportReport) -> None:
    from app.models import AccountRune

    payload_names = {
        normalize_name(name)
        for record in payload.runes
        for name in (record.canonical_name, *(alias.alias for alias in record.aliases))
    }
    account_runes = db.scalars(
        select(AccountRune).options(joinedload(AccountRune.rune_definition)).order_by(AccountRune.id)
    ).all()
    for account_rune in account_runes:
        label = f"{account_rune.id}:{account_rune.rune_definition.canonical_name}"
        if normalize_name(account_rune.rune_definition.canonical_name) in payload_names:
            report.matched_account_runes.append(label)
        else:
            report.unmatched_account_runes.append(label)


def apply_catalog_import(db: Session, payload: CatalogPayload, dry_run: bool = False) -> CatalogImportReport:
    """Backward-compatible local import entry point."""
    return synchronize_catalog(db, payload, dry_run=dry_run)


def resolve_conflict(db: Session, conflict: CatalogConflict, resolution: str) -> None:
    if resolution == "accept_incoming":
        value = json.loads(conflict.incoming_value_json)
        target = conflict.rune_tier if conflict.entity_type == "rune_tier" else conflict.rune_definition
        if target is not None and hasattr(target, conflict.field_name):
            if conflict.field_name == "structured_effect_json" and value is not None:
                value = stable_json(value) if not isinstance(value, str) else value
            setattr(target, conflict.field_name, value)
    elif resolution == "store_as_alias" and conflict.rune_definition and conflict.field_name == "canonical_name":
        alias_value = json.loads(conflict.incoming_value_json)
        normalized = normalize_name(str(alias_value))
        if not db.scalar(
            select(RuneAlias).where(
                RuneAlias.rune_definition_id == conflict.rune_definition.id,
                RuneAlias.normalized_alias == normalized,
            )
        ):
            db.add(
                RuneAlias(
                    rune_definition=conflict.rune_definition,
                    alias=str(alias_value),
                    normalized_alias=normalized,
                    alias_type="community_term",
                )
            )
    conflict.status = "ignored" if resolution == "deferred" else "resolved"
    conflict.resolution = resolution
    conflict.resolved_at = datetime.now(UTC).replace(tzinfo=None)
    db.commit()


def catalog_dict(db: Session, source: SourceMetadata | None = None) -> dict:
    evolution_stages = ensure_evolution_stages(db)
    transitions = ensure_evolution_transitions(db)
    definitions = db.scalars(
        select(RuneDefinition)
        .options(
            joinedload(RuneDefinition.tiers),
            joinedload(RuneDefinition.tiers).joinedload(RuneTier.evolution_stage),
            joinedload(RuneDefinition.tiers).joinedload(RuneTier.source_records),
            joinedload(RuneDefinition.aliases),
            joinedload(RuneDefinition.enchantments),
            joinedload(RuneDefinition.icon_metadata),
            joinedload(RuneDefinition.source_records).joinedload(CatalogSourceRecord.catalog_source),
        )
        .order_by(RuneDefinition.category, RuneDefinition.slug)
    ).unique().all()
    base_stats = db.scalars(
        select(RuneBaseStat).options(joinedload(RuneBaseStat.evolution_stage))
        .order_by(RuneBaseStat.category, RuneBaseStat.evolution_stage_id, RuneBaseStat.stat_key)
    ).all()
    enchantments = db.scalars(
        select(RuneEnchantment)
        .options(joinedload(RuneEnchantment.rune_definition))
        .order_by(RuneEnchantment.category, RuneEnchantment.source_cell_id)
    ).all()
    game_vault_source = db.scalar(select(CatalogSource).where(CatalogSource.slug == "game-vault"))

    def source_payload_for_tier(tier: RuneTier) -> dict:
        records = sorted(
            [record for record in tier.source_records if record.observed and record.source_revision],
            key=lambda record: (record.catalog_source_id, record.content_hash),
        )
        if not records:
            return {}
        try:
            payload = json.loads(records[0].normalized_payload_json)
        except json.JSONDecodeError:
            payload = {}
        return {
            "source_effect_text": records[0].source_effect_text,
            "source_section": payload.get("source_section"),
            "source_cell_id": payload.get("source_cell_id"),
            "source_revision": records[0].source_revision,
            "verification_status": payload.get("verification_status", "single_source"),
        }

    source_metadata = {
        "name": game_vault_source.name if game_vault_source else "ArcheroArmory normalized catalog",
        "slug": game_vault_source.slug if game_vault_source else "archeroarmory-normalized",
        "source_type": game_vault_source.source_type if game_vault_source else "manual_json",
        "attribution": game_vault_source.attribution_text if game_vault_source else "Compiled attribution is listed per rune definition.",
        "source_url": game_vault_source.base_url if game_vault_source else None,
        "source_revision": None,
        "source_revision_timestamp": None,
        "import_mode": None,
        "automated_fetch_performed": False,
        "importer_version": None,
    }
    if game_vault_source:
        record = db.scalar(
            select(CatalogSourceRecord)
            .where(CatalogSourceRecord.catalog_source_id == game_vault_source.id, CatalogSourceRecord.source_revision.is_not(None))
            .order_by(CatalogSourceRecord.id)
        )
        source_metadata["source_revision"] = record.source_revision if record else None
        source_metadata["source_revision_timestamp"] = record.source_last_edited.isoformat() + "Z" if record and record.source_last_edited else None
        try:
            safe_config = json.loads(game_vault_source.adapter_config_json or "{}")
        except json.JSONDecodeError:
            safe_config = {}
        for key in ("import_mode", "automated_fetch_performed", "source_revision_timestamp"):
            if key in safe_config:
                source_metadata[key] = safe_config[key]
        source_metadata["importer_version"] = "1.0"

    return {
        "schema_version": CATALOG_SCHEMA_VERSION,
        "catalog_content_version": "game-vault-offline-1",
        "source": source_metadata,
        "evolution_stages": [
            {
                "evolution_level": stage.evolution_level,
                "stage_key": stage.stage_key,
                "display_name": stage.display_name,
                "rarity_family": stage.rarity_family,
                "plus_rank": stage.plus_rank or 0,
                "upgrade_cost": json.loads(stage.upgrade_cost_json) if stage.upgrade_cost_json else None,
                "upgrade_requirements": json.loads(stage.upgrade_requirements_json) if stage.upgrade_requirements_json else None,
                "source_revision": stage.source_revision,
                "verification_status": stage.verification_status,
            }
            for stage in sorted(evolution_stages.values(), key=lambda value: value.evolution_level)
        ],
        "evolution_transitions": [
            {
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
            }
            for item in sorted(transitions, key=lambda value: value.from_stage.evolution_level)
        ],
        "runes": [
            {
                "canonical_name": item.canonical_name,
                "slug": item.slug,
                "category": item.category,
                "concise_description": item.concise_description,
                "active": item.active,
                "introduced_in_version": item.introduced_in_version,
                "deprecated_in_version": item.deprecated_in_version,
                "verification_status": item.verification_status,
                "effect_data_status": item.effect_data_status,
                "aliases": [
                    {"alias": alias.alias, "alias_type": alias.alias_type, "language": alias.language}
                    for alias in sorted(item.aliases, key=lambda value: (value.normalized_alias, value.alias_type))
                ],
                "tiers": [
                    {
                        "rarity": tier.rarity,
                        "evolution_level": tier.evolution_stage.evolution_level,
                        "evolution_stage_key": tier.evolution_stage.stage_key,
                        "evolution_stage_name": tier.evolution_stage.display_name,
                        "effect_text": tier.effect_text,
                        "structured_effect_json": json.loads(tier.structured_effect_json) if tier.structured_effect_json else None,
                        "effect_semantics": tier.effect_semantics,
                        "parsing_confidence": tier.parsing_confidence,
                        **source_payload_for_tier(tier),
                    }
                    for tier in sorted(item.tiers, key=lambda value: value.evolution_stage.evolution_level)
                ],
                "attribution": sorted(
                    {
                        record.catalog_source.attribution_text
                        for record in item.source_records
                        if record.catalog_source and record.catalog_source.attribution_text
                    }
                ),
                "source_revision": {
                    key: value
                    for key, value in sorted(
                        {
                            record.catalog_source.slug: record.source_revision
                            for record in item.source_records
                            if record.catalog_source and record.source_revision
                        }.items()
                    )
                },
                "icon_status": item.icon_metadata.status if item.icon_metadata else "not_indexed",
            }
            for item in definitions
        ],
        "base_stats": [
            {
                "category": item.category,
                "evolution_stage_key": item.evolution_stage.stage_key,
                "evolution_level": item.evolution_stage.evolution_level,
                "stat_key": item.stat_key,
                "display_name": item.display_name,
                "value": item.value,
                "unit": item.unit,
                "source_value_text": item.source_value_text,
                "source_revision": item.source_revision,
                "verification_status": item.verification_status,
            }
            for item in base_stats
        ],
        "enchantments": [
            {
                "rune_slug": item.rune_definition.slug if item.rune_definition else None,
                "category": item.category,
                "tier_label": item.tier_label,
                "effect_text": item.effect_text,
                "structured_effect_json": json.loads(item.structured_effect_json) if item.structured_effect_json else None,
                "source_name": item.source_name,
                "source_cell_id": item.source_cell_id,
                "source_revision": "1848",
                "verification_status": "single_source",
            }
            for item in enchantments
        ],
    }


def write_catalog(db: Session, path: Path = DEFAULT_CATALOG_PATH, source: SourceMetadata | None = None) -> bool:
    candidate = catalog_dict(db, source)
    existing = None
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    if existing == candidate:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(candidate, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return True
