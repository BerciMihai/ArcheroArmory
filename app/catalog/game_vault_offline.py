"""Transactional import of the user-supplied offline Game Vault rune report.

This module contains no HTTP client and intentionally accepts local JSON only.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import unicodedata

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.catalog.normalization import normalize_display_name, normalize_name
from app.catalog.service import content_hash, stable_json
from app.evolution import ensure_evolution_stages, ensure_evolution_transitions, legacy_stage_key
from app.models import (
    AccountRune,
    CatalogConflict,
    CatalogSource,
    CatalogSourceRecord,
    RuneAlias,
    RuneBaseStat,
    RuneDefinition,
    RuneEnchantment,
    RuneIconMetadata,
    RuneTier,
)


IMPORTER_VERSION = "1.0"
SOURCE_NAME = "Archero 2 Wiki and Guides — Game Vault community wiki"
SOURCE_SLUG = "game-vault"
SOURCE_URL = "https://archero-2.game-vault.net/wiki/Runes"
SOURCE_REVISION = "1848"
SOURCE_REVISION_TIMESTAMP = "2026-03-10T18:59:03Z"
SOURCE_ARCHIVE_SHA256 = "7d92ec6717afa97ecd9720d70fdd0e49d1efc5ed21ca306452dee9478a0285b4"
EXPECTED_CATEGORIES = {"Etched": 13, "Blessing": 7, "Enhancement": 13, "Ability": 13}
CANONICAL_ALIASES = {
    "Flame-Poison Seal": "Flamenox Seal",
    "Frost-Thunder Seal": "Frostshock Seal",
    "Frost-Thunder Touch": "Frostshock Touch",
    "Rotating SPD Up": "Spin SPD Up",
    "Ricocheting Strike": "Ricochet Strike",
    "Arrow Of Echoes": "Arrow of Echoes",
    # This mapping was already verified and published in the branch bootstrap.
    "Flame-Poison Touch": "Flamenox Touch",
}


class OfflineCatalogValidationError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("Offline Game Vault catalog validation failed:\n- " + "\n- ".join(errors))


@dataclass
class OfflineImportReport:
    dry_run: bool
    definitions_added: int = 0
    definitions_changed: int = 0
    definitions_unchanged: int = 0
    aliases_added: int = 0
    aliases_unchanged: int = 0
    source_effect_cells: int = 0
    tier_records_added: int = 0
    tier_records_changed: int = 0
    tier_records_unchanged: int = 0
    base_stats_added: int = 0
    base_stats_changed: int = 0
    base_stats_unchanged: int = 0
    enchantments_added: int = 0
    enchantments_changed: int = 0
    enchantments_unchanged: int = 0
    icon_mappings_added: int = 0
    icon_mappings_changed: int = 0
    icon_mappings_unchanged: int = 0
    missing_icons: list[str] = field(default_factory=list)
    matched_account_runes: list[str] = field(default_factory=list)
    unmatched_account_runes: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    invalid_records: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    category_counts: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def _slug(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = value.casefold().replace("'", "")
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", value)).strip("-")


def _canonical_name(source_name: str) -> str:
    return CANONICAL_ALIASES.get(normalize_display_name(source_name), normalize_display_name(source_name))


def _effect_structure(text: str) -> dict:
    effects = []
    for line in [part.strip() for part in text.splitlines() if part.strip()]:
        lowered = line.casefold()
        effect_type = "ability_unlock" if "initial ability" in lowered or lowered.startswith("unlocks ") else "unknown"
        parsed = {"text": line, "effect_type": effect_type, "stat": None, "operation": None, "value": None, "unit": None, "condition": None, "target": None}
        match = re.fullmatch(r"([A-Za-z][A-Za-z0-9 ]*?)\s*([+-])\s*(\d+(?:\.\d+)?)\s*(%)?", line)
        if match:
            parsed.update(
                effect_type="stat_increase",
                stat=match.group(1).strip(),
                operation="increase" if match.group(2) == "+" else "decrease",
                value=float(match.group(3)),
                unit="percent" if match.group(4) else "flat",
            )
        effects.append(parsed)
    if not effects:
        effects.append({"text": text, "effect_type": "unknown", "stat": None, "operation": None, "value": None, "unit": None, "condition": None, "target": None})
    return {"effects": effects}


def _load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OfflineCatalogValidationError([f"Cannot read candidates JSON: {exc}"]) from exc
    if not isinstance(value, dict):
        raise OfflineCatalogValidationError(["Candidates root must be an object."])
    return value


def _inventory_path(candidates_path: Path) -> Path:
    return candidates_path.with_name("game_vault_scrape_file_inventory.json")


def normalize_offline_report(candidates_path: Path, *, strict_complete: bool = True) -> dict:
    raw = _load_json(candidates_path)
    errors: list[str] = []
    definitions_raw = raw.get("rune_definition_candidates")
    tiers_raw = raw.get("rune_tier_effect_candidates")
    base_raw = raw.get("base_stat_candidates")
    enchantments_raw = raw.get("enchantment_candidates")
    if not isinstance(definitions_raw, list):
        errors.append("rune_definition_candidates must be an array.")
        definitions_raw = []
    if not isinstance(tiers_raw, list):
        errors.append("rune_tier_effect_candidates must be an array.")
        tiers_raw = []
    if not isinstance(base_raw, list):
        errors.append("base_stat_candidates must be an array.")
        base_raw = []
    if not isinstance(enchantments_raw, list):
        errors.append("enchantment_candidates must be an array.")
        enchantments_raw = []

    definitions = []
    source_to_slug: dict[str, str] = {}
    for index, item in enumerate(definitions_raw):
        if not isinstance(item, dict):
            errors.append(f"rune_definition_candidates[{index}] must be an object.")
            continue
        source_name = normalize_display_name(str(item.get("source_name") or ""))
        category = str(item.get("possible_category") or "")
        canonical = _canonical_name(source_name)
        if not source_name or category not in EXPECTED_CATEGORIES:
            errors.append(f"Invalid definition candidate at index {index}.")
            continue
        slug = _slug(canonical)
        aliases = [source for source, target in CANONICAL_ALIASES.items() if target == canonical]
        definitions.append(
            {
                "canonical_name": canonical,
                "slug": slug,
                "category": category,
                "source_name": source_name,
                "source_section": item.get("source_section"),
                "source_row": item.get("row_index"),
                "aliases": aliases,
                "verification_status": "single_source",
                "effect_data_status": "complete",
            }
        )
        source_to_slug[normalize_name(source_name)] = slug
        source_to_slug[normalize_name(canonical)] = slug
        for alias in aliases:
            source_to_slug[normalize_name(alias)] = slug

    category_counts = dict(Counter(item["category"] for item in definitions))
    if strict_complete and len(definitions) != 46:
        errors.append(f"Expected 46 definitions, found {len(definitions)}.")
    if strict_complete and category_counts != EXPECTED_CATEGORIES:
        errors.append(f"Category counts differ: {category_counts}.")
    if len({item["slug"] for item in definitions}) != len(definitions):
        errors.append("Duplicate canonical slugs detected.")
    if len({(item["category"], normalize_name(item["canonical_name"])) for item in definitions}) != len(definitions):
        errors.append("Duplicate category/canonical-name detected.")

    definitions_by_slug = {item["slug"]: item for item in definitions}
    tiers = []
    for index, item in enumerate(tiers_raw):
        if not isinstance(item, dict):
            errors.append(f"rune_tier_effect_candidates[{index}] must be an object.")
            continue
        source_name = normalize_display_name(str(item.get("rune_name") or ""))
        slug = source_to_slug.get(normalize_name(source_name))
        rarity = normalize_display_name(str(item.get("rarity") or ""))
        source_effect = str(item.get("effect_text") or "").strip()
        if not slug or not rarity or not source_effect:
            errors.append(f"Invalid tier candidate at index {index}: {source_name!r}/{rarity!r}.")
            continue
        definition = definitions_by_slug[slug]
        cell_id = f"{definition['category']}:{definition['source_row']}:{rarity}"
        tiers.append(
            {
                "rune_slug": slug,
                "rarity": rarity,
                "effect_text": source_effect,
                "source_effect_text": source_effect,
                "structured_effect": _effect_structure(source_effect),
                "source_section": item.get("source_section"),
                "source_cell_id": cell_id,
                "source_name": source_name,
                "verification_status": "single_source",
            }
        )
    if strict_complete and len(tiers) != 295:
        errors.append(f"Expected 295 source tier/effect cells, found {len(tiers)}.")
    if len({(item["rune_slug"], item["rarity"].casefold()) for item in tiers}) != len(tiers):
        errors.append("Duplicate rune/rarity tier cells detected.")

    base_stats = []
    for index, item in enumerate(base_raw):
        if not isinstance(item, dict):
            errors.append(f"base_stat_candidates[{index}] must be an object.")
            continue
        try:
            value = float(item["value"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"Invalid base stat value at index {index}.")
            continue
        base_stats.append(
            {
                "category": item.get("category"),
                "rarity": normalize_display_name(str(item.get("rarity") or "")),
                "stat_name": normalize_display_name(str(item.get("stat") or "")),
                "value": value,
                "unit": item.get("unit"),
                "source_value_text": str(item.get("value") or "") + str(item.get("unit") or ""),
                "source_section": "Rune Base Stats",
                "source_revision": SOURCE_REVISION,
                "source_cell_id": f"base:{item.get('category')}:{item.get('rarity')}:{item.get('stat')}",
            }
        )
    if strict_complete and (len(base_stats) != 40 or len({(x["category"], x["rarity"], x["stat_name"]) for x in base_stats}) != 40):
        errors.append(f"Expected 40 unique base stats, found {len(base_stats)}.")

    enchantments = []
    for index, item in enumerate(enchantments_raw):
        if not isinstance(item, dict):
            errors.append(f"enchantment_candidates[{index}] must be an object.")
            continue
        source_name = normalize_display_name(str(item.get("source_rune_name") or ""))
        section = str((item.get("source") or {}).get("section") or "")
        category = next((value for value in EXPECTED_CATEGORIES if value in section), None)
        tier_label = normalize_display_name(str(item.get("rarity_or_tier") or "Normal"))
        effect = str(item.get("effect") or "").strip()
        row = (item.get("source") or {}).get("row_index")
        slug = source_to_slug.get(normalize_name(source_name))
        if source_name.startswith("All "):
            slug = None
        if not category or not tier_label or not effect or (slug is None and not source_name.startswith("All ")):
            errors.append(f"Unmatched enchantment at index {index}: {source_name!r}.")
            continue
        enchantments.append(
            {
                "rune_slug": slug,
                "category": category,
                "tier_label": tier_label,
                "effect_text": effect,
                "structured_effect": _effect_structure(effect),
                "source_name": source_name,
                "source_section": section,
                "source_cell_id": f"enchantment:{category}:{row}:{tier_label}",
            }
        )
    if strict_complete and (len(enchantments) != 216 or len({item["source_cell_id"] for item in enchantments}) != 216):
        errors.append(f"Expected 216 unique enchantment cells, found {len(enchantments)}.")

    icons = _normalize_icons(_inventory_path(candidates_path), raw, source_to_slug, definitions)
    if strict_complete and sum(item["status"] == "available" for item in icons) != 45:
        errors.append("Expected 45 available icon mappings.")
    if strict_complete and [item["rune_slug"] for item in icons if item["status"] != "available"] != ["echo-scythe"]:
        errors.append("Echo Scythe must be the only missing icon.")
    if errors:
        raise OfflineCatalogValidationError(errors)
    return {
        "schema_version": 2,
        "source": {
            "source_name": SOURCE_NAME,
            "source_slug": SOURCE_SLUG,
            "source_type": "fan_database",
            "source_url": SOURCE_URL,
            "source_revision": SOURCE_REVISION,
            "source_revision_timestamp": SOURCE_REVISION_TIMESTAMP,
            "attribution": SOURCE_NAME,
            "import_mode": "offline_user_supplied_archive",
            "verification_status": "single_source",
            "automated_fetch_performed": False,
            "archive_sha256": SOURCE_ARCHIVE_SHA256,
            "importer_version": IMPORTER_VERSION,
        },
        "definitions": sorted(definitions, key=lambda item: (item["category"], item["slug"])),
        "tiers": sorted(tiers, key=lambda item: (definitions_by_slug[item["rune_slug"]]["category"], item["rune_slug"], item["rarity"].casefold())),
        "base_stats": sorted(base_stats, key=lambda item: (item["category"], item["rarity"].casefold(), item["stat_name"])),
        "enchantments": sorted(enchantments, key=lambda item: (item["category"], item["rune_slug"] or "", item["tier_label"].casefold(), item["source_cell_id"])),
        "icons": sorted(icons, key=lambda item: item["rune_slug"]),
        "warnings": [
            "Flame-Poison Touch -> Flamenox Touch is retained from the previously verified branch bootstrap and corroborated by the enchantment-table name.",
            "Echo Scythe has no recoverable icon reference in the offline archive.",
        ],
    }


def _normalize_icons(inventory_path: Path, candidates: dict, source_to_slug: dict[str, str], definitions: list[dict]) -> list[dict]:
    inventory = _load_json(inventory_path) if inventory_path.exists() else {"archives": []}
    archive_hashes = {item.get("name"): item.get("sha256") for item in inventory.get("archives", []) if isinstance(item, dict)}
    mapped: dict[str, dict] = {}
    for image in candidates.get("image_candidates", []):
        image_archive_hash = image.get("archive_sha256") if isinstance(image, dict) else None
        if not isinstance(image, dict) or (image_archive_hash or archive_hashes.get(image.get("source_archive"))) != SOURCE_ARCHIVE_SHA256:
            continue
        contexts = [ref for ref in image.get("referenced_by", []) if isinstance(ref, dict) and ref.get("row_index")]
        if not contexts:
            continue
        source_name = normalize_display_name(str(contexts[0].get("rune_name") or image.get("possible_rune_name") or ""))
        slug = source_to_slug.get(normalize_name(source_name))
        if not slug or slug in mapped:
            continue
        mapped[slug] = {
            "rune_slug": slug,
            "status": "available",
            "relative_filename": f"images/{image.get('filename')}",
            "sha256": image.get("sha256"),
            "perceptual_hash": image.get("perceptual_hash"),
            "width": image.get("width"),
            "height": image.get("height"),
            "mime_type": image.get("file_type"),
            "archive_sha256": SOURCE_ARCHIVE_SHA256,
            "source_page_reference": f"Runes#{contexts[0].get('section')}:row-{contexts[0].get('row_index')}",
        }
    for definition in definitions:
        if definition["slug"] not in mapped:
            mapped[definition["slug"]] = {
                "rune_slug": definition["slug"],
                "status": "missing_from_offline_archive",
                "relative_filename": None,
                "sha256": None,
                "perceptual_hash": None,
                "width": None,
                "height": None,
                "mime_type": None,
                "archive_sha256": SOURCE_ARCHIVE_SHA256,
                "source_page_reference": f"Runes#{definition['source_section']}:row-{definition['source_row']}",
            }
    return list(mapped.values())


def _source(db: Session) -> CatalogSource | None:
    return db.scalar(select(CatalogSource).where(CatalogSource.slug == SOURCE_SLUG))


def _definition_match(db: Session, incoming: dict) -> tuple[RuneDefinition | None, str | None]:
    by_slug = db.scalar(select(RuneDefinition).where(RuneDefinition.slug == incoming["slug"]))
    if by_slug:
        return by_slug, None
    names = {normalize_name(incoming["canonical_name"]), *(normalize_name(value) for value in incoming["aliases"])}
    candidates = db.scalars(select(RuneDefinition).where(RuneDefinition.category == incoming["category"])).all()
    matches = [item for item in candidates if normalize_name(item.canonical_name) in names]
    if len(matches) == 1:
        return matches[0], None
    if len(matches) > 1:
        return None, f"Ambiguous definition match for {incoming['slug']}."
    return None, None


def plan_offline_import(db: Session, normalized: dict) -> OfflineImportReport:
    report = OfflineImportReport(dry_run=True, category_counts=dict(Counter(item["category"] for item in normalized["definitions"])))
    report.source_effect_cells = len(normalized["tiers"])
    report.warnings.extend(normalized["warnings"])
    for incoming in normalized["definitions"]:
        definition, conflict = _definition_match(db, incoming)
        if conflict:
            report.conflicts.append(conflict)
        elif definition is None:
            report.definitions_added += 1
        else:
            changed = any(
                getattr(definition, field_name) != incoming[field_name]
                for field_name in ("canonical_name", "slug", "category", "verification_status", "effect_data_status")
            )
            if changed:
                report.definitions_changed += 1
            else:
                report.definitions_unchanged += 1
            existing_aliases = {alias.normalized_alias for alias in definition.aliases}
            for alias in incoming["aliases"]:
                if normalize_name(alias) in existing_aliases:
                    report.aliases_unchanged += 1
                else:
                    report.aliases_added += 1
            existing_tiers = {tier.rarity.casefold(): tier for tier in definition.tiers}
            for tier in [item for item in normalized["tiers"] if item["rune_slug"] == incoming["slug"]]:
                existing = existing_tiers.get(tier["rarity"].casefold())
                if existing is None:
                    report.tier_records_added += 1
                elif existing.effect_text == tier["effect_text"] and existing.structured_effect_json == stable_json(tier["structured_effect"]):
                    report.tier_records_unchanged += 1
                else:
                    report.tier_records_changed += 1
    if report.definitions_added:
        existing_slugs = {item["slug"] for item in normalized["definitions"] if _definition_match(db, item)[0] is not None}
        report.tier_records_added += sum(item["rune_slug"] not in existing_slugs for item in normalized["tiers"])
        report.aliases_added += sum(len(item["aliases"]) for item in normalized["definitions"] if _definition_match(db, item)[0] is None)
    _plan_simple_records(db, normalized, report)
    _account_match_report(db, normalized, report, apply=False)
    return report


def _plan_simple_records(db: Session, normalized: dict, report: OfflineImportReport) -> None:
    base = {
        (item.category, legacy_stage_key(item.rarity), item.stat_name): item
        for item in db.scalars(select(RuneBaseStat)).all()
    }
    for incoming in normalized["base_stats"]:
        existing = base.get((incoming["category"], legacy_stage_key(incoming["rarity"]), incoming["stat_name"]))
        if existing is None:
            report.base_stats_added += 1
        elif (existing.value, existing.unit) == (incoming["value"], incoming["unit"]):
            report.base_stats_unchanged += 1
        else:
            report.base_stats_changed += 1
    enchantments = {item.source_cell_id: item for item in db.scalars(select(RuneEnchantment)).all()}
    for incoming in normalized["enchantments"]:
        existing = enchantments.get(incoming["source_cell_id"])
        if existing is None:
            report.enchantments_added += 1
        elif existing.effect_text == incoming["effect_text"] and existing.structured_effect_json == stable_json(incoming["structured_effect"]):
            report.enchantments_unchanged += 1
        else:
            report.enchantments_changed += 1
    icons = {item.rune_definition.slug: item for item in db.scalars(select(RuneIconMetadata).options(joinedload(RuneIconMetadata.rune_definition))).all()}
    for incoming in normalized["icons"]:
        if incoming["status"] != "available":
            report.missing_icons.append(incoming["rune_slug"])
            continue
        existing = icons.get(incoming["rune_slug"])
        values = (incoming["status"], incoming["relative_filename"], incoming["sha256"])
        if existing is None:
            report.icon_mappings_added += 1
        elif (existing.status, existing.relative_filename, existing.sha256) == values:
            report.icon_mappings_unchanged += 1
        else:
            report.icon_mappings_changed += 1


def _upsert_source_record(
    db: Session,
    source: CatalogSource,
    entity_type: str,
    payload: dict,
    source_name: str,
    definition: RuneDefinition | None = None,
    tier: RuneTier | None = None,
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
        return existing
    record = CatalogSourceRecord(
        catalog_source_id=source.id,
        external_id=payload.get("source_cell_id") or payload.get("slug"),
        entity_type=entity_type,
        rune_definition_id=definition.id if definition else None,
        rune_tier_id=tier.id if tier else None,
        source_url=SOURCE_URL,
        source_name=source_name,
        source_category=payload.get("category"),
        source_rarity=payload.get("rarity") or payload.get("tier_label"),
        source_effect_text=payload.get("source_effect_text") or payload.get("effect_text"),
        source_revision=SOURCE_REVISION,
        source_last_edited=datetime.fromisoformat(SOURCE_REVISION_TIMESTAMP.replace("Z", "+00:00")).replace(tzinfo=None),
        normalized_payload_json=stable_json(payload),
        content_hash=digest,
        first_seen_at=now,
        last_seen_at=now,
        observed=True,
    )
    db.add(record)
    db.flush()
    return record


def apply_offline_import(db: Session, normalized: dict) -> OfflineImportReport:
    report = plan_offline_import(db, normalized)
    report.dry_run = False
    if report.invalid_records or report.conflicts:
        raise OfflineCatalogValidationError(report.invalid_records + report.conflicts)
    try:
        evolution_stages = ensure_evolution_stages(db)
        ensure_evolution_transitions(db)
        source = _source(db)
        if source is None:
            source = CatalogSource(
                name=SOURCE_NAME,
                slug=SOURCE_SLUG,
                base_url=SOURCE_URL,
                source_type="fan_database",
                enabled=True,
                priority=100,
                attribution_text=SOURCE_NAME,
                terms_notes="Offline user-supplied archive; no automated fetch was performed.",
            )
            db.add(source)
            db.flush()
        source.name = SOURCE_NAME
        source.base_url = SOURCE_URL
        source.source_type = "fan_database"
        source.attribution_text = SOURCE_NAME
        source.adapter_config_json = stable_json(
            {
                "automated_fetch_performed": False,
                "archive_sha256": SOURCE_ARCHIVE_SHA256,
                "import_mode": "offline_user_supplied_archive",
                "source_revision": SOURCE_REVISION,
                "source_revision_timestamp": SOURCE_REVISION_TIMESTAMP,
            }
        )
        now = datetime.now(UTC).replace(tzinfo=None)
        source.last_sync_at = now
        source.last_successful_sync_at = now

        definitions: dict[str, RuneDefinition] = {}
        for incoming in normalized["definitions"]:
            definition, conflict = _definition_match(db, incoming)
            if conflict:
                raise OfflineCatalogValidationError([conflict])
            if definition is None:
                definition = RuneDefinition(
                    canonical_name=incoming["canonical_name"],
                    slug=incoming["slug"],
                    category=incoming["category"],
                )
                db.add(definition)
                db.flush()
            definition.canonical_name = incoming["canonical_name"]
            definition.slug = incoming["slug"]
            definition.category = incoming["category"]
            definition.verification_status = "single_source"
            definition.effect_data_status = "complete"
            definitions[incoming["slug"]] = definition
            _upsert_source_record(db, source, "rune_definition", incoming, incoming["source_name"], definition)
            existing_aliases = {alias.normalized_alias for alias in definition.aliases}
            for alias_value in incoming["aliases"]:
                normalized_alias = normalize_name(alias_value)
                collision = db.scalar(
                    select(RuneAlias).where(
                        RuneAlias.normalized_alias == normalized_alias,
                        RuneAlias.rune_definition_id != definition.id,
                    )
                )
                if collision:
                    raise OfflineCatalogValidationError([f"Alias {alias_value!r} belongs to another definition."])
                if normalized_alias not in existing_aliases:
                    db.add(
                        RuneAlias(
                            rune_definition_id=definition.id,
                            alias=alias_value,
                            normalized_alias=normalized_alias,
                            alias_type="former_name" if normalize_name(alias_value) != normalize_name(incoming["canonical_name"]) else "spelling_variant",
                        )
                    )
                    existing_aliases.add(normalized_alias)

        for incoming in normalized["tiers"]:
            definition = definitions[incoming["rune_slug"]]
            stage = evolution_stages[legacy_stage_key(incoming["rarity"])]
            tier = db.scalar(
                select(RuneTier).where(
                    RuneTier.rune_definition_id == definition.id,
                    RuneTier.evolution_stage_id == stage.id,
                )
            )
            if tier is None:
                tier = RuneTier(
                    rune_definition_id=definition.id,
                    evolution_stage_id=stage.id,
                    rarity=stage.display_name,
                )
                db.add(tier)
                db.flush()
            tier.effect_text = incoming["effect_text"]
            tier.structured_effect_json = stable_json(incoming["structured_effect"])
            tier.source_effect_text = incoming["source_effect_text"]
            tier.source_section = incoming["source_section"]
            tier.source_cell_id = incoming["source_cell_id"]
            tier.source_revision = SOURCE_REVISION
            tier.verification_status = incoming["verification_status"]
            tier.parsing_confidence = "high" if incoming["structured_effect"].get("effects") else "medium"
            lowered = incoming["effect_text"].casefold()
            if "initial ability" in lowered or lowered.startswith("unlocks "):
                tier.effect_semantics = "unlock_delta"
            elif any(word in lowered for word in (" increases ", " increase ", "additional", " stronger", " more ")):
                tier.effect_semantics = "upgrade_delta"
            elif stage.evolution_level in (2, 3):
                tier.effect_semantics = "absolute_state"
            else:
                tier.effect_semantics = "ambiguous"
            _upsert_source_record(db, source, "rune_tier", incoming, incoming["source_name"], definition, tier)

        for incoming in normalized["base_stats"]:
            stage = evolution_stages[legacy_stage_key(incoming["rarity"])]
            stat_key = re.sub(r"[^a-z0-9]+", "-", incoming["stat_name"].casefold()).strip("-")
            item = db.scalar(
                select(RuneBaseStat).where(
                    RuneBaseStat.category == incoming["category"],
                    RuneBaseStat.evolution_stage_id == stage.id,
                    RuneBaseStat.stat_key == stat_key,
                )
            )
            if item is None:
                item = RuneBaseStat(
                    category=incoming["category"], evolution_stage_id=stage.id, stat_key=stat_key,
                    display_name=incoming["stat_name"], rarity=stage.display_name,
                    stat_name=incoming["stat_name"], value=incoming["value"],
                )
                db.add(item)
                db.flush()
            record = _upsert_source_record(db, source, "rune_base_stat", incoming, f"{incoming['category']} / {incoming['rarity']}")
            item.evolution_stage_id = stage.id
            item.stat_key = stat_key
            item.display_name = incoming["stat_name"]
            item.rarity = stage.display_name
            item.stat_name = incoming["stat_name"]
            item.value, item.unit, item.source_record_id = incoming["value"], incoming["unit"], record.id
            item.source_value_text = incoming["source_value_text"]
            item.source_section = incoming["source_section"]
            item.source_revision = incoming["source_revision"]
            item.verification_status = "single_source"

        for incoming in normalized["enchantments"]:
            definition = definitions.get(incoming["rune_slug"])
            item = db.scalar(select(RuneEnchantment).where(RuneEnchantment.source_cell_id == incoming["source_cell_id"]))
            record = _upsert_source_record(db, source, "rune_enchantment", incoming, incoming["source_name"], definition)
            if item is None:
                item = RuneEnchantment(
                    source_cell_id=incoming["source_cell_id"],
                    category=incoming["category"],
                    tier_label=incoming["tier_label"],
                    effect_text=incoming["effect_text"],
                    source_name=incoming["source_name"],
                )
                db.add(item)
            item.rune_definition_id = definition.id if definition else None
            item.category = incoming["category"]
            item.tier_label = incoming["tier_label"]
            item.effect_text = incoming["effect_text"]
            item.structured_effect_json = stable_json(incoming["structured_effect"])
            item.source_record_id = record.id
            item.source_name = incoming["source_name"]

        for incoming in normalized["icons"]:
            definition = definitions[incoming["rune_slug"]]
            item = db.scalar(select(RuneIconMetadata).where(RuneIconMetadata.rune_definition_id == definition.id))
            if item is None:
                item = RuneIconMetadata(rune_definition_id=definition.id)
                db.add(item)
            for field_name in (
                "status", "relative_filename", "sha256", "perceptual_hash", "width", "height",
                "mime_type", "archive_sha256", "source_page_reference",
            ):
                setattr(item, field_name, incoming[field_name])

        report.matched_account_runes.clear()
        report.unmatched_account_runes.clear()
        _account_match_report(db, normalized, report, apply=True)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return report


def _account_match_report(db: Session, normalized: dict, report: OfflineImportReport, apply: bool) -> None:
    definitions = db.scalars(select(RuneDefinition).options(joinedload(RuneDefinition.aliases))).unique().all()
    imported = {item["slug"] for item in normalized["definitions"]}
    lookup: dict[str, list[RuneDefinition]] = {}
    for definition in definitions:
        if definition.slug not in imported:
            continue
        for value in (definition.slug, definition.canonical_name, *(alias.alias for alias in definition.aliases)):
            lookup.setdefault(normalize_name(value), []).append(definition)
    account_runes = db.scalars(select(AccountRune).options(joinedload(AccountRune.rune_definition))).all()
    for item in account_runes:
        current = item.rune_definition
        if current.slug in imported:
            report.matched_account_runes.append(f"{item.id}:{current.slug}")
            continue
        keys = [normalize_name(current.slug), normalize_name(current.canonical_name)]
        matches = {definition.id: definition for key in keys for definition in lookup.get(key, [])}
        if len(matches) == 1:
            target = next(iter(matches.values()))
            duplicate = db.scalar(
                select(AccountRune).where(
                    AccountRune.id != item.id,
                    AccountRune.account_id == item.account_id,
                    AccountRune.rune_definition_id == target.id,
                    AccountRune.rarity == item.rarity,
                    AccountRune.enhancement_level == item.enhancement_level,
                )
            )
            if duplicate:
                report.unmatched_account_runes.append(f"{item.id}:{current.slug}:target-identity-collision")
            else:
                if apply:
                    item.rune_definition_id = target.id
                report.matched_account_runes.append(f"{item.id}:{target.slug}")
        else:
            report.unmatched_account_runes.append(f"{item.id}:{current.slug}")


def database_catalog_counts(db: Session) -> dict:
    category_counts = dict(db.execute(select(RuneDefinition.category, func.count()).group_by(RuneDefinition.category)).all())
    return {
        "definitions": db.scalar(select(func.count(RuneDefinition.id))) or 0,
        "category_counts": category_counts,
        "source_effect_cells": db.scalar(select(func.count(RuneTier.id))) or 0,
        "base_stats": db.scalar(select(func.count(RuneBaseStat.id))) or 0,
        "enchantments": db.scalar(select(func.count(RuneEnchantment.id))) or 0,
        "aliases": db.scalar(select(func.count(RuneAlias.id))) or 0,
        "icons_mapped": db.scalar(select(func.count(RuneIconMetadata.id)).where(RuneIconMetadata.status == "available")) or 0,
        "icons_missing": db.scalar(select(func.count(RuneIconMetadata.id)).where(RuneIconMetadata.status != "available")) or 0,
        "open_conflicts": db.scalar(select(func.count(CatalogConflict.id)).where(CatalogConflict.status == "open")) or 0,
    }
