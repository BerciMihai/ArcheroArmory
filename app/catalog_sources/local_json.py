import json
import re
from pathlib import Path

from app.catalog_sources.base import (
    CATALOG_SCHEMA_VERSION,
    BaseCatalogSource,
    CatalogPayload,
    CatalogValidationError,
    NormalizedRune,
    NormalizedTier,
    SourceMetadata,
)
from app.models import RUNE_CATEGORIES


SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class LocalJsonCatalogSource(BaseCatalogSource):
    def load(self, path: Path) -> CatalogPayload:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise CatalogValidationError([f"Cannot read {path}: {exc}"]) from exc
        except json.JSONDecodeError as exc:
            raise CatalogValidationError([f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"]) from exc

        errors: list[str] = []
        if not isinstance(raw, dict):
            raise CatalogValidationError(["Catalog root must be an object."])
        if raw.get("schema_version") != CATALOG_SCHEMA_VERSION:
            errors.append(f"schema_version must be {CATALOG_SCHEMA_VERSION}.")
        source_raw = raw.get("source")
        if not isinstance(source_raw, dict):
            errors.append("source must be an object.")
            source_raw = {}
        for key in ("name", "attribution"):
            if not isinstance(source_raw.get(key), str) or not source_raw[key].strip():
                errors.append(f"source.{key} must be a non-empty string.")
        records_raw = raw.get("runes")
        if not isinstance(records_raw, list):
            errors.append("runes must be an array.")
            records_raw = []

        records: list[NormalizedRune] = []
        slugs: set[str] = set()
        names: set[tuple[str, str]] = set()
        for index, item in enumerate(records_raw):
            label = f"runes[{index}]"
            if not isinstance(item, dict):
                errors.append(f"{label} must be an object.")
                continue
            name = str(item.get("canonical_name") or "").strip()
            slug = str(item.get("slug") or "").strip()
            category = str(item.get("category") or "").strip()
            if not name:
                errors.append(f"{label}.canonical_name is required.")
            if not SLUG_PATTERN.fullmatch(slug):
                errors.append(f"{label}.slug must contain lowercase letters, numbers, and single hyphens.")
            if category not in RUNE_CATEGORIES:
                errors.append(f"{label}.category must be one of {', '.join(RUNE_CATEGORIES)}.")
            if slug in slugs:
                errors.append(f"Duplicate slug: {slug}.")
            slugs.add(slug)
            name_key = (category, name.casefold())
            if name_key in names:
                errors.append(f"Duplicate category/name: {category} / {name}.")
            names.add(name_key)
            tiers_raw = item.get("tiers", [])
            if not isinstance(tiers_raw, list):
                errors.append(f"{label}.tiers must be an array.")
                tiers_raw = []
            tiers: list[NormalizedTier] = []
            rarities: set[str] = set()
            for tier_index, tier in enumerate(tiers_raw):
                tier_label = f"{label}.tiers[{tier_index}]"
                if not isinstance(tier, dict):
                    errors.append(f"{tier_label} must be an object.")
                    continue
                rarity = str(tier.get("rarity") or "").strip()
                if not rarity:
                    errors.append(f"{tier_label}.rarity is required.")
                if rarity.casefold() in rarities:
                    errors.append(f"Duplicate tier rarity for {slug}: {rarity}.")
                rarities.add(rarity.casefold())
                effect_data = tier.get("effect_data_json")
                if effect_data is not None and not isinstance(effect_data, (dict, list, str, int, float, bool)):
                    errors.append(f"{tier_label}.effect_data_json must be valid JSON data.")
                normalized_data = json.dumps(effect_data, sort_keys=True, separators=(",", ":")) if effect_data is not None and not isinstance(effect_data, str) else effect_data
                tiers.append(NormalizedTier(rarity=rarity, effect_text=_optional_text(tier.get("effect_text")), effect_data_json=normalized_data))
            records.append(
                NormalizedRune(
                    canonical_name=name,
                    slug=slug,
                    category=category,
                    description=_optional_text(item.get("description")),
                    icon_key=_optional_text(item.get("icon_key")),
                    active=item.get("active", True) if isinstance(item.get("active", True), bool) else True,
                    introduced_in_version=_optional_text(item.get("introduced_in_version")),
                    deprecated_in_version=_optional_text(item.get("deprecated_in_version")),
                    tiers=tuple(sorted(tiers, key=lambda value: value.rarity.casefold())),
                )
            )
        if errors:
            raise CatalogValidationError(errors)
        source = SourceMetadata(
            name=source_raw["name"].strip(),
            attribution=source_raw["attribution"].strip(),
            source_url=_optional_text(source_raw.get("source_url")),
            synchronized_at=_optional_text(source_raw.get("synchronized_at")),
        )
        return CatalogPayload(
            schema_version=CATALOG_SCHEMA_VERSION,
            source=source,
            runes=tuple(sorted(records, key=lambda value: (value.category, value.canonical_name.casefold(), value.slug))),
        )


def _optional_text(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
