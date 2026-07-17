from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    AccountProfile,
    AccountRune,
    AccountRuneEnchantment,
    RuneDefinition,
    RuneEnchantment,
    ENCHANTMENT_INVENTORY_STATUSES,
    ENCHANTMENT_VERIFICATION_SOURCES,
)


SCHEMA_VERSION = 1


class EnchantmentManifestError(ValueError):
    """Raised before a manifest can change account data."""


@dataclass
class ImportSummary:
    dry_run: bool
    runes_matched: int = 0
    statuses_changed: int = 0
    statuses_unchanged: int = 0
    enchantments_added: int = 0
    enchantments_changed: int = 0
    enchantments_unchanged: int = 0
    deletions: int = 0
    conflicts: int = 0
    invalid_records: int = 0
    active_verified_total: int = 0
    status_totals: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _clean_optional(value: Any, *, max_length: int = 2000) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise EnchantmentManifestError("Optional text fields must be strings")
    value = value.strip()
    if len(value) > max_length:
        raise EnchantmentManifestError("A text field exceeds the supported length")
    return value or None


def _parse_observed_at(value: Any) -> datetime | None:
    value = _clean_optional(value, max_length=64)
    if value is None:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError as exc:
        raise EnchantmentManifestError(f"Invalid observed_at timestamp: {value}") from exc


def _capture_reference(value: Any) -> str | None:
    reference = _clean_optional(value, max_length=160)
    if reference and ("/" in reference or "\\" in reference or ":" in reference):
        raise EnchantmentManifestError("Capture references must be sanitized opaque labels")
    return reference


def normalize_effect_text(value: str) -> str:
    value = re.sub(r"\s+", " ", value.strip()).casefold()
    value = re.sub(r"\s*([+%])\s*", r"\1", value)
    value = re.sub(r"\s+-\s*", "-", value)
    return value


def effect_entries(enchantment: RuneEnchantment) -> list[str]:
    if enchantment.structured_effect_json:
        try:
            payload = json.loads(enchantment.structured_effect_json)
            entries = payload.get("effects", []) if isinstance(payload, dict) else []
            texts = [str(item["text"]).strip() for item in entries if isinstance(item, dict) and item.get("text")]
            if texts:
                return texts
        except json.JSONDecodeError:
            pass
    return [line.strip() for line in enchantment.effect_text.splitlines() if line.strip()]


def is_compatible(account_rune: AccountRune, enchantment: RuneEnchantment) -> bool:
    return enchantment.rune_definition_id == account_rune.rune_definition_id or (
        enchantment.rune_definition_id is None
        and enchantment.category == account_rune.rune_definition.category
    )


def load_manifest(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EnchantmentManifestError(f"Cannot read manifest: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        raise EnchantmentManifestError(f"schema_version must be {SCHEMA_VERSION}")
    if not isinstance(payload.get("account_display_name"), str) or not payload["account_display_name"].strip():
        raise EnchantmentManifestError("account_display_name is required")
    if not isinstance(payload.get("runes"), list):
        raise EnchantmentManifestError("runes must be an array")
    return payload


def import_manifest(db: Session, payload: dict[str, Any], *, apply: bool = False) -> ImportSummary:
    profile = db.scalar(
        select(AccountProfile).where(AccountProfile.display_name == payload["account_display_name"].strip())
    )
    if profile is None:
        raise EnchantmentManifestError("Account profile was not found")

    owned = db.scalars(
        select(AccountRune)
        .options(joinedload(AccountRune.rune_definition), joinedload(AccountRune.enchantment_links))
        .where(AccountRune.account_id == profile.id)
    ).unique().all()
    owned_by_slug = {item.rune_definition.slug: item for item in owned}
    definitions = {
        item.slug: item
        for item in db.scalars(select(RuneDefinition).order_by(RuneDefinition.slug)).all()
    }
    all_enchantments = db.scalars(select(RuneEnchantment).order_by(RuneEnchantment.source_cell_id)).all()
    enchantments = {item.source_cell_id: item for item in all_enchantments}
    summary = ImportSummary(dry_run=not apply)
    seen_slugs: set[str] = set()
    planned: list[
        tuple[AccountRune, str, dict[str, Any], list[tuple[RuneEnchantment, dict[str, Any]]]]
    ] = []

    for index, raw in enumerate(payload["runes"], start=1):
        if not isinstance(raw, dict):
            raise EnchantmentManifestError(f"Rune record {index} must be an object")
        slug = str(raw.get("rune_slug", "")).strip()
        if not slug or slug in seen_slugs:
            raise EnchantmentManifestError(f"Duplicate or missing rune_slug at record {index}: {slug!r}")
        seen_slugs.add(slug)
        if slug not in definitions:
            raise EnchantmentManifestError(f"Unknown catalog rune slug: {slug}")
        account_rune = owned_by_slug.get(slug)
        if account_rune is None:
            raise EnchantmentManifestError(f"Rune is not owned by this account: {slug}")
        status = str(raw.get("inventory_status", "unknown"))
        if status not in ENCHANTMENT_INVENTORY_STATUSES:
            raise EnchantmentManifestError(f"Invalid inventory_status for {slug}: {status}")
        raw_links = raw.get("active_enchantments", [])
        if not isinstance(raw_links, list):
            raise EnchantmentManifestError(f"active_enchantments must be an array for {slug}")
        if status == "confirmed_none" and raw_links:
            raise EnchantmentManifestError(f"confirmed_none cannot include active enchantments for {slug}")
        compatible = [item for item in all_enchantments if is_compatible(account_rune, item)]
        if status == "not_applicable" and compatible:
            raise EnchantmentManifestError(
                f"not_applicable is invalid for {slug}; {len(compatible)} compatible catalog enchantments exist"
            )
        status_source = raw.get("verification_source")
        if status_source is not None and status_source not in ENCHANTMENT_VERIFICATION_SOURCES:
            raise EnchantmentManifestError(f"Invalid verification_source for {slug}: {status_source}")
        status_values = {
            "enchantment_inventory_verification_source": status_source,
            "enchantment_inventory_source_capture_reference": _capture_reference(
                raw.get("source_capture_reference")
            ),
            "enchantment_inventory_observed_at": _parse_observed_at(raw.get("observed_at")),
        }

        link_keys: set[str] = set()
        normalized_links: list[tuple[RuneEnchantment, dict[str, Any]]] = []
        for raw_link in raw_links:
            if not isinstance(raw_link, dict):
                raise EnchantmentManifestError(f"An enchantment entry for {slug} is not an object")
            key = str(raw_link.get("enchantment_key", "")).strip()
            observed_effect = str(raw_link.get("effect_text", "")).strip()
            if observed_effect:
                normalized = normalize_effect_text(observed_effect)
                matches = [
                    item
                    for item in compatible
                    if sum(normalize_effect_text(text) == normalized for text in effect_entries(item)) == 1
                ]
                if len(matches) != 1:
                    candidates = [
                        {"enchantment_key": item.source_cell_id, "effects": effect_entries(item)}
                        for item in compatible
                    ]
                    summary.conflicts += 1
                    raise EnchantmentManifestError(
                        f"Effect match conflict for {slug}: {observed_effect!r}; "
                        f"expected one compatible match, found {len(matches)}; candidates={candidates}"
                    )
                enchantment = matches[0]
                if key and enchantment.source_cell_id != key:
                    raise EnchantmentManifestError(
                        f"Effect match for {slug} resolves to {enchantment.source_cell_id}, not {key}"
                    )
                key = enchantment.source_cell_id
            else:
                enchantment = enchantments.get(key)
                if enchantment is None:
                    raise EnchantmentManifestError(f"Unknown enchantment_key for {slug}: {key}")
                observed_effect = enchantment.effect_text
            if not key or key in link_keys:
                raise EnchantmentManifestError(f"Duplicate or missing enchantment_key for {slug}: {key!r}")
            link_keys.add(key)
            if not is_compatible(account_rune, enchantment):
                raise EnchantmentManifestError(f"Incompatible enchantment {key} for {slug}")
            source = str(raw_link.get("verification_source", "imported_manifest"))
            if source not in ENCHANTMENT_VERIFICATION_SOURCES:
                raise EnchantmentManifestError(f"Invalid verification_source for {slug}: {source}")
            slot = raw_link.get("slot_index")
            if slot is not None and (not isinstance(slot, int) or isinstance(slot, bool) or slot < 1):
                raise EnchantmentManifestError(f"slot_index must be positive for {slug}")
            normalized_links.append(
                (
                    enchantment,
                    {
                        "slot_index": slot,
                        "active": bool(raw_link.get("active", True)),
                        "verified": bool(raw_link.get("verified", False)),
                        "verification_source": source,
                        "notes": _clean_optional(raw_link.get("notes")),
                        "source_capture_reference": _capture_reference(
                            raw_link.get("source_capture_reference")
                        ),
                        "observed_at": _parse_observed_at(raw_link.get("observed_at")),
                        "reviewer_notes": _clean_optional(raw_link.get("reviewer_notes")),
                        "observed_effect_text": observed_effect,
                    },
                )
            )
        summary.runes_matched += 1
        status_changed = account_rune.enchantment_inventory_status != status or any(
            getattr(account_rune, name) != value for name, value in status_values.items()
        )
        summary.statuses_changed += status_changed
        summary.statuses_unchanged += not status_changed
        existing_by_key = {link.rune_enchantment_id: link for link in account_rune.enchantment_links}
        for enchantment, values in normalized_links:
            existing = existing_by_key.get(enchantment.id)
            if existing is None:
                summary.enchantments_added += 1
            elif any(getattr(existing, name) != value for name, value in values.items()):
                summary.enchantments_changed += 1
            else:
                summary.enchantments_unchanged += 1
        planned.append((account_rune, status, status_values, normalized_links))

    final_statuses = {item.rune_definition.slug: item.enchantment_inventory_status for item in owned}
    for account_rune, status, _, _ in planned:
        final_statuses[account_rune.rune_definition.slug] = status
    summary.status_totals = {
        status: sum(value == status for value in final_statuses.values())
        for status in ENCHANTMENT_INVENTORY_STATUSES
    }
    existing_active_verified = sum(
        link.active and link.verified for account_rune in owned for link in account_rune.enchantment_links
    )
    summary.active_verified_total = existing_active_verified + summary.enchantments_added

    if not apply:
        return summary

    try:
        for account_rune, status, status_values, normalized_links in planned:
            account_rune.enchantment_inventory_status = status
            for name, value in status_values.items():
                setattr(account_rune, name, value)
            existing_by_key = {link.rune_enchantment_id: link for link in account_rune.enchantment_links}
            for enchantment, values in normalized_links:
                link = existing_by_key.get(enchantment.id)
                if link is None:
                    link = AccountRuneEnchantment(
                        account_rune=account_rune,
                        rune_enchantment=enchantment,
                        **values,
                    )
                    db.add(link)
                else:
                    for name, value in values.items():
                        setattr(link, name, value)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return summary
