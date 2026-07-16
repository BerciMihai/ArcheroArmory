from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from app.catalog.normalization import normalize_display_name, normalize_name
from app.catalog_sources.base import (
    CATALOG_SCHEMA_VERSION,
    BaseCatalogSource,
    CatalogPayload,
    CatalogValidationError,
    NormalizedAlias,
    NormalizedRune,
    NormalizedTier,
    SourceMetadata,
)
from app.models import CATALOG_VERIFICATION_STATUSES, RUNE_CATEGORIES


SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ALIAS_TYPES = {"spelling_variant", "translation", "former_name", "ocr_variant", "community_term"}


class LocalJsonCatalogSource(BaseCatalogSource):
    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else None
        self._metadata = SourceMetadata(name="Local JSON", attribution="Locally supplied structured data")

    def source_metadata(self) -> SourceMetadata:
        return self._metadata

    def fetch(self) -> str:
        if self.path is None:
            raise CatalogValidationError(["A local JSON path is required."])
        try:
            return self.path.read_text(encoding="utf-8")
        except OSError as exc:
            raise CatalogValidationError([f"Cannot read {self.path}: {exc}"]) from exc

    def parse(self, raw: str) -> dict[str, Any]:
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CatalogValidationError([f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"]) from exc
        if not isinstance(value, dict):
            raise CatalogValidationError(["Catalog root must be an object."])
        errors: list[str] = []
        if value.get("schema_version") not in (1, 2, CATALOG_SCHEMA_VERSION):
            errors.append(f"schema_version must be 1, 2, or {CATALOG_SCHEMA_VERSION}.")
        source = value.get("source")
        if not isinstance(source, dict):
            errors.append("source must be an object.")
        else:
            name = source.get("source_name", source.get("name"))
            if not isinstance(name, str) or not name.strip():
                errors.append("source.source_name or source.name must be a non-empty string.")
            if not isinstance(source.get("attribution"), str) or not source["attribution"].strip():
                errors.append("source.attribution must be a non-empty string.")
        runes = value.get("runes")
        if not isinstance(runes, list):
            errors.append("runes must be an array.")
        else:
            for index, rune in enumerate(runes):
                if not isinstance(rune, dict):
                    errors.append(f"runes[{index}] must be an object.")
        if errors:
            raise CatalogValidationError(errors)
        return value

    def normalize(self, parsed: dict[str, Any]) -> CatalogPayload:
        source_raw = parsed.get("source") if isinstance(parsed.get("source"), dict) else {}
        self._metadata = SourceMetadata(
            name=str(source_raw.get("source_name") or source_raw.get("name") or "Local JSON").strip(),
            attribution=str(source_raw.get("attribution") or "Locally supplied structured data").strip(),
            source_url=_optional_text(source_raw.get("source_url")),
            synchronized_at=_optional_text(source_raw.get("synchronized_at")),
            slug=str(source_raw.get("source_slug") or source_raw.get("slug") or "manual-json").strip(),
            source_type=str(source_raw.get("source_type") or "manual_json").strip(),
            adapter_version=str(source_raw.get("adapter_version") or "2.0").strip(),
            revision_id=_optional_text(source_raw.get("source_revision")),
            last_modified=_optional_text(source_raw.get("source_last_edited")),
            import_mode=_optional_text(source_raw.get("import_mode")),
            automated_fetch_performed=source_raw.get("automated_fetch_performed") is True,
        )
        runes: list[NormalizedRune] = []
        raw_runes = parsed.get("runes", [])
        if not isinstance(raw_runes, list):
            raw_runes = []
        for item in raw_runes:
            if not isinstance(item, dict):
                continue
            aliases = tuple(
                NormalizedAlias(
                    alias=normalize_display_name(str(alias.get("alias") or "")),
                    alias_type=str(alias.get("alias_type") or "spelling_variant").strip(),
                    language=_optional_text(alias.get("language")),
                )
                for alias in item.get("aliases", [])
                if isinstance(alias, dict)
            )
            tiers: list[NormalizedTier] = []
            raw_tiers = item.get("tiers", [])
            if not isinstance(raw_tiers, list):
                raw_tiers = []
            for tier in raw_tiers:
                if not isinstance(tier, dict):
                    continue
                structured = tier.get("structured_effect_json", tier.get("effect_data_json"))
                structured_json = None if structured is None else (
                    structured if isinstance(structured, str) else json.dumps(structured, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                )
                tiers.append(
                    NormalizedTier(
                        rarity=str(tier.get("rarity") or "").strip(),
                        effect_text=_optional_text(tier.get("effect_text")),
                        structured_effect_json=structured_json,
                        external_id=_optional_text(tier.get("external_id")),
                        source_url=_optional_text(tier.get("source_url")),
                    )
                )
            runes.append(
                NormalizedRune(
                    canonical_name=normalize_display_name(str(item.get("canonical_name") or "")),
                    slug=str(item.get("slug") or "").strip(),
                    category=str(item.get("category") or "").strip(),
                    concise_description=_optional_text(item.get("concise_description", item.get("description"))),
                    icon_key=_optional_text(item.get("icon_key")),
                    active=item.get("active", True) if isinstance(item.get("active", True), bool) else True,
                    introduced_in_version=_optional_text(item.get("introduced_in_version")),
                    deprecated_in_version=_optional_text(item.get("deprecated_in_version")),
                    verification_status=str(item.get("verification_status") or "unverified").strip(),
                    aliases=aliases,
                    tiers=tuple(tiers),
                    external_id=_optional_text(item.get("external_id")),
                    source_url=_optional_text(item.get("source_url")),
                    source_name=_optional_text(item.get("source_name")),
                    effect_data_status=str(item.get("effect_data_status") or "pending_detailed_import").strip(),
                )
            )
        return CatalogPayload(schema_version=CATALOG_SCHEMA_VERSION, source=self._metadata, runes=tuple(runes))

    def validate(self, payload: CatalogPayload) -> CatalogPayload:
        errors: list[str] = []
        if not payload.source.name or not payload.source.attribution:
            errors.append("source.name and source.attribution must be non-empty strings.")
        slugs: set[str] = set()
        names: set[tuple[str, str]] = set()
        for index, rune in enumerate(payload.runes):
            label = f"runes[{index}]"
            if not rune.canonical_name:
                errors.append(f"{label}.canonical_name is required.")
            if not SLUG_PATTERN.fullmatch(rune.slug):
                errors.append(f"{label}.slug must contain lowercase letters, numbers, and single hyphens.")
            if rune.category not in RUNE_CATEGORIES:
                errors.append(f"{label}.category must be one of {', '.join(RUNE_CATEGORIES)}.")
            if rune.verification_status not in CATALOG_VERIFICATION_STATUSES:
                errors.append(f"{label}.verification_status is invalid.")
            if rune.effect_data_status not in ("pending_detailed_import", "complete"):
                errors.append(f"{label}.effect_data_status is invalid.")
            if rune.slug in slugs:
                errors.append(f"Duplicate slug: {rune.slug}.")
            slugs.add(rune.slug)
            name_key = (rune.category, normalize_name(rune.canonical_name))
            if name_key in names:
                errors.append(f"Duplicate category/name: {rune.category} / {rune.canonical_name}.")
            names.add(name_key)
            alias_keys: set[str] = set()
            for alias in rune.aliases:
                normalized = normalize_name(alias.alias)
                if not normalized:
                    errors.append(f"{label} contains an empty alias.")
                if alias.alias_type not in ALIAS_TYPES:
                    errors.append(f"{label} alias type '{alias.alias_type}' is invalid.")
                if normalized in alias_keys:
                    errors.append(f"{label} contains duplicate alias '{alias.alias}'.")
                alias_keys.add(normalized)
            rarities: set[str] = set()
            for tier in rune.tiers:
                if not tier.rarity:
                    errors.append(f"{label} contains a tier without rarity.")
                rarity_key = tier.rarity.casefold()
                if rarity_key in rarities:
                    errors.append(f"Duplicate tier rarity for {rune.slug}: {tier.rarity}.")
                rarities.add(rarity_key)
                if tier.structured_effect_json:
                    try:
                        json.loads(tier.structured_effect_json)
                    except json.JSONDecodeError:
                        errors.append(f"{label} tier {tier.rarity} has malformed structured_effect_json.")
        if errors:
            raise CatalogValidationError(errors)
        return payload

    def load(self, path: Path | str | None = None) -> CatalogPayload:
        if path is not None:
            self.path = Path(path)
        return super().load()


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
