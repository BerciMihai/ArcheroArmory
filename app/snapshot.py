from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.catalog_sources.base import CATALOG_SCHEMA_VERSION
from app.evolution import STAGE_BY_KEY, ensure_evolution_stages, legacy_stage_key
from app.models import (
    AccountProfile,
    AccountRune,
    AccountRuneEnchantment,
    AccountRuneSlotConfig,
    Build,
    BuildEquipment,
    BuildPet,
    BuildRelic,
    BuildRune,
    BuildUnknownRuneSlot,
    Equipment,
    Hero,
    Pet,
    Relic,
    RuneDefinition,
    RuneEvolutionStage,
    RuneEnchantment,
    RuneTier,
    RUNE_CATEGORIES,
)


SCHEMA_VERSION = 6
DEFAULT_SNAPSHOT_PATH = Path("shared/account_snapshot.json")
TOP_LEVEL_KEYS = {"schema_version", "catalog_schema_version", "account_profile", "account_rune_slot_configurations", "heroes", "equipment", "account_runes", "relics", "pets", "builds"}
FORBIDDEN_KEYS = {"database_url", "file_path", "local_path", "ip_address", "environment", "credentials", "token", "password", "git_config"}
FORBIDDEN_VALUE_PATTERNS = (
    re.compile(r"[A-Za-z]:\\"),
    re.compile(r"/(?:Users|home|var|tmp)/", re.IGNORECASE),
    re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    re.compile(r"\b(?:sqlite|postgres(?:ql)?|mysql)://", re.IGNORECASE),
    re.compile(r"\b(?:DATABASE_URL|API_KEY|TOKEN|PASSWORD|SECRET)\s*=", re.IGNORECASE),
    re.compile(r"\b(?:github_pat_|gh[pousr]_|sk-)[A-Za-z0-9_-]{10,}"),
)


class SnapshotValidationError(ValueError):
    pass


def iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds") + "Z"


def parse_datetime(value: str) -> datetime:
    if not isinstance(value, str):
        raise SnapshotValidationError("Timestamp values must be strings.")
    try:
        return datetime.fromisoformat(value.removesuffix("Z"))
    except ValueError as exc:
        raise SnapshotValidationError(f"Invalid timestamp: {value}") from exc


def timestamps(item) -> dict[str, str]:
    return {"created_at": iso(item.created_at), "updated_at": iso(item.updated_at)}


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "rune"


def create_snapshot(db: Session) -> dict[str, Any]:
    profile = db.scalar(select(AccountProfile).order_by(AccountProfile.id).limit(1))
    heroes = db.scalars(select(Hero).order_by(Hero.name, Hero.id)).all()
    slot_configurations = db.scalars(
        select(AccountRuneSlotConfig).order_by(AccountRuneSlotConfig.category, AccountRuneSlotConfig.id)
    ).all()
    equipment = db.scalars(select(Equipment).order_by(Equipment.slot, Equipment.name, Equipment.id)).all()
    account_runes = db.scalars(
        select(AccountRune)
        .options(
            joinedload(AccountRune.rune_definition),
            joinedload(AccountRune.evolution_stage),
            joinedload(AccountRune.enchantment_links).joinedload(AccountRuneEnchantment.rune_enchantment),
        )
        .join(AccountRune.rune_definition)
        .join(AccountRune.evolution_stage)
        .order_by(RuneDefinition.slug, RuneEvolutionStage.evolution_level, AccountRune.id)
    ).unique().all()
    relics = db.scalars(select(Relic).order_by(Relic.name, Relic.id)).all()
    pets = db.scalars(select(Pet).order_by(Pet.name, Pet.id)).all()
    builds = db.scalars(
        select(Build)
        .options(
            joinedload(Build.rune_links).joinedload(BuildRune.account_rune).joinedload(AccountRune.rune_definition),
            joinedload(Build.equipment_links).joinedload(BuildEquipment.equipment),
            joinedload(Build.relic_links).joinedload(BuildRelic.relic),
            joinedload(Build.pet_links).joinedload(BuildPet.pet),
            joinedload(Build.unknown_rune_slots),
        )
        .order_by(Build.name, Build.id)
    ).unique().all()
    return {
        "schema_version": SCHEMA_VERSION,
        "catalog_schema_version": CATALOG_SCHEMA_VERSION,
        "account_profile": None if profile is None else {"id": profile.id, "display_name": profile.display_name, "power": profile.power, "current_goal": profile.current_goal, "notes": profile.notes, **timestamps(profile)},
        "account_rune_slot_configurations": [
            {
                "account_id": item.account_id,
                "category": item.category,
                "unlocked_slots": item.unlocked_slots,
                "game_max_slots": item.game_max_slots,
                "unlock_notes": item.unlock_notes,
                "unlock_requirements": json.loads(item.unlock_requirements_json) if item.unlock_requirements_json else None,
                **timestamps(item),
            }
            for item in slot_configurations
        ],
        "heroes": [{"id": item.id, "name": item.name, "level": item.level, "rarity": item.rarity, "stars": item.stars, "active": item.active, "notes": item.notes, **timestamps(item)} for item in heroes],
        "equipment": [{"id": item.id, "name": item.name, "slot": item.slot, "set_name": item.set_name, "rarity": item.rarity, "enhancement_level": item.enhancement_level, "item_level": item.item_level, "equipped": item.equipped, "notes": item.notes, "verified": item.verified, **timestamps(item)} for item in equipment],
        "account_runes": [
            {
                "id": item.id,
                "account_id": item.account_id,
                "rune_slug": item.rune_definition.slug,
                "canonical_name": item.rune_definition.canonical_name,
                "category": item.rune_definition.category,
                "evolution_level": item.evolution_stage.evolution_level,
                "evolution_stage_key": item.evolution_stage.stage_key,
                "evolution_stage_name": item.evolution_stage.display_name,
                "rarity_family": item.evolution_stage.rarity_family,
                "plus_rank": item.evolution_stage.plus_rank or 0,
                "quantity": item.quantity,
                "equipped": item.equipped,
                "equipped_slot": item.equipped_slot,
                "verified": item.verified,
                "detection_confidence": item.detection_confidence,
                "notes": item.notes,
                "enchantment_inventory_status": item.enchantment_inventory_status,
                "enchantment_inventory_verification_source": item.enchantment_inventory_verification_source,
                "enchantment_inventory_source_capture_reference": item.enchantment_inventory_source_capture_reference,
                "enchantment_inventory_observed_at": iso(item.enchantment_inventory_observed_at) if item.enchantment_inventory_observed_at else None,
                "confirmed_active_enchantments": [
                    {
                        "enchantment_key": link.rune_enchantment.source_cell_id,
                        "slot_index": link.slot_index,
                        "verification_source": link.verification_source,
                        "notes": link.notes,
                        "observed_at": iso(link.observed_at) if link.observed_at else None,
                        "reviewer_notes": link.reviewer_notes,
                        "effect_text": link.observed_effect_text,
                        "source_capture_reference": link.source_capture_reference,
                    }
                    for link in sorted(item.enchantment_links, key=lambda value: value.rune_enchantment.source_cell_id)
                    if link.active and link.verified
                ],
                "unverified_active_enchantments": [
                    {
                        "enchantment_key": link.rune_enchantment.source_cell_id,
                        "slot_index": link.slot_index,
                        "verification_source": link.verification_source,
                        "notes": link.notes,
                        "observed_at": iso(link.observed_at) if link.observed_at else None,
                        "reviewer_notes": link.reviewer_notes,
                        "effect_text": link.observed_effect_text,
                        "source_capture_reference": link.source_capture_reference,
                    }
                    for link in sorted(item.enchantment_links, key=lambda value: value.rune_enchantment.source_cell_id)
                    if link.active and not link.verified
                ],
                **timestamps(item),
            }
            for item in account_runes
        ],
        "relics": [{"id": item.id, "name": item.name, "rarity": item.rarity, "level": item.level, "equipped": item.equipped, "effect_text": item.effect_text, "notes": item.notes, "verified": item.verified, **timestamps(item)} for item in relics],
        "pets": [{"id": item.id, "name": item.name, "species": item.species, "rarity": item.rarity, "level": item.level, "equipped": item.equipped, "effect_text": item.effect_text, "notes": item.notes, "verified": item.verified, **timestamps(item)} for item in pets],
        "builds": [
            {
                "id": item.id,
                "name": item.name,
                "purpose": item.purpose,
                "hero_id": item.hero_id,
                "notes": item.notes,
                "status": item.status,
                "confidence": item.confidence,
                "runes": [{"account_rune_id": link.account_rune_id, "slot_label": link.slot_label} for link in sorted(item.rune_links, key=lambda link: (link.slot_label or "", link.account_rune.rune_definition.slug, link.account_rune_id))],
                "unknown_rune_slots": [
                    {
                        "category": slot.category,
                        "slot_index": slot.slot_index,
                        "label": slot.label,
                        "notes": slot.notes,
                    }
                    for slot in sorted(item.unknown_rune_slots, key=lambda slot: (slot.category, slot.slot_index))
                ],
                "equipment": [{"equipment_id": link.equipment_id, "slot_label": link.slot_label} for link in sorted(item.equipment_links, key=lambda link: (link.slot_label or "", link.equipment.name, link.equipment_id))],
                "relics": [{"relic_id": link.relic_id, "slot_label": link.slot_label} for link in sorted(item.relic_links, key=lambda link: (link.slot_label or "", link.relic.name, link.relic_id))],
                "pets": [{"pet_id": link.pet_id, "slot_label": link.slot_label} for link in sorted(item.pet_links, key=lambda link: (link.slot_label or "", link.pet.name, link.pet_id))],
                **timestamps(item),
            }
            for item in builds
        ],
    }


def write_snapshot(db: Session, path: Path = DEFAULT_SNAPSHOT_PATH) -> bool:
    payload = validate_snapshot(create_snapshot(db))
    if path.exists():
        try:
            if json.loads(path.read_text(encoding="utf-8")) == payload:
                return False
        except (json.JSONDecodeError, OSError):
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return True


def upgrade_v1_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    epoch = "1970-01-01T00:00:00Z"
    old_runes = payload.get("runes", [])
    profile = payload.get("account_profile") or {"id": 1, "display_name": "Local Account", "power": None, "current_goal": None, "notes": None, "created_at": epoch, "updated_at": epoch}
    used_slugs: set[str] = set()
    rune_id_map: dict[int, int] = {}
    account_runes = []
    for item in old_runes:
        base = slugify(str(item.get("name") or "rune"))
        slug = base if base not in used_slugs else f"{base}-{slugify(str(item.get('category') or 'rune'))}"
        suffix = 2
        while slug in used_slugs:
            slug = f"{base}-{suffix}"
            suffix += 1
        used_slugs.add(slug)
        old_id = int(item["id"])
        rune_id_map[old_id] = old_id
        account_runes.append(
            {
                "id": old_id,
                "account_id": profile["id"],
                "rune_slug": slug,
                "canonical_name": item["name"],
                "category": item["category"],
                "rarity": item["rarity"],
                "enhancement_level": item.get("enhancement_level", 0),
                "quantity": item.get("quantity", 1),
                "equipped": bool(item.get("equipped")),
                "equipped_slot": item.get("equipped_slot"),
                "verified": bool(item.get("verified")),
                "detection_confidence": None,
                "notes": item.get("notes"),
                "_legacy_effect_text": item.get("effect_text"),
                "created_at": item["created_at"],
                "updated_at": item["updated_at"],
            }
        )
    builds = []
    for build in payload.get("builds", []):
        converted = dict(build)
        converted["runes"] = [{"account_rune_id": rune_id_map[link["rune_id"]], "slot_label": link.get("slot_label")} for link in build.get("runes", [])]
        builds.append(converted)
    return {
        "schema_version": 2,
        "catalog_schema_version": CATALOG_SCHEMA_VERSION,
        "account_profile": profile,
        "heroes": payload.get("heroes", []),
        "equipment": payload.get("equipment", []),
        "account_runes": account_runes,
        "relics": payload.get("relics", []),
        "pets": payload.get("pets", []),
        "builds": builds,
    }


def upgrade_v2_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    upgraded = dict(payload)
    upgraded["schema_version"] = 3
    upgraded["account_rune_slot_configurations"] = payload.get("account_rune_slot_configurations", [])
    upgraded["builds"] = [
        {
            **item,
            "status": item.get("status", "draft"),
            "confidence": item.get("confidence"),
            "unknown_rune_slots": item.get("unknown_rune_slots", []),
        }
        for item in payload.get("builds", [])
    ]
    return upgraded


def upgrade_v3_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    upgraded = json.loads(json.dumps(payload))
    upgraded["schema_version"] = 4
    upgraded["catalog_schema_version"] = CATALOG_SCHEMA_VERSION
    for config in upgraded.get("account_rune_slot_configurations", []):
        config["unlock_requirements"] = None
    for item in upgraded.get("account_runes", []):
        key = legacy_stage_key(item.pop("rarity"), item.pop("enhancement_level", 0))
        stage = STAGE_BY_KEY[key]
        item.update(
            evolution_level=stage["evolution_level"],
            evolution_stage_key=stage["stage_key"],
            evolution_stage_name=stage["display_name"],
            rarity_family=stage["rarity_family"],
            plus_rank=stage["plus_rank"] or 0,
        )
    return upgraded


def upgrade_v4_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    upgraded = json.loads(json.dumps(payload))
    upgraded["schema_version"] = 5
    for item in upgraded.get("account_runes", []):
        item.setdefault("enchantment_inventory_status", "unknown")
        item.setdefault("confirmed_active_enchantments", [])
        item.setdefault("unverified_active_enchantments", [])
    return upgraded


def upgrade_v5_snapshot(payload: dict[str, Any]) -> dict[str, Any]:
    upgraded = json.loads(json.dumps(payload))
    upgraded["schema_version"] = SCHEMA_VERSION
    for item in upgraded.get("account_runes", []):
        item.setdefault("enchantment_inventory_verification_source", None)
        item.setdefault("enchantment_inventory_source_capture_reference", None)
        item.setdefault("enchantment_inventory_observed_at", None)
        for key in ("confirmed_active_enchantments", "unverified_active_enchantments"):
            for link in item.get(key, []):
                link.setdefault("effect_text", None)
                link.setdefault("source_capture_reference", None)
    return upgraded


def validate_snapshot(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise SnapshotValidationError("Snapshot root must be a JSON object.")
    if payload.get("schema_version") == 1:
        payload = upgrade_v1_snapshot(payload)
    if payload.get("schema_version") == 2:
        payload = upgrade_v2_snapshot(payload)
    if payload.get("schema_version") == 3:
        payload = upgrade_v3_snapshot(payload)
    if payload.get("schema_version") == 4:
        payload = upgrade_v4_snapshot(payload)
    if payload.get("schema_version") == 5:
        payload = upgrade_v5_snapshot(payload)
    if set(payload) != TOP_LEVEL_KEYS:
        raise SnapshotValidationError(f"Invalid snapshot keys. Expected: {sorted(TOP_LEVEL_KEYS)}")
    if payload["schema_version"] != SCHEMA_VERSION or payload["catalog_schema_version"] != CATALOG_SCHEMA_VERSION:
        raise SnapshotValidationError("Unsupported snapshot or catalog schema version.")
    for key in ("account_rune_slot_configurations", "heroes", "equipment", "account_runes", "relics", "pets", "builds"):
        if not isinstance(payload[key], list):
            raise SnapshotValidationError(f"{key} must be an array.")
    profile = payload["account_profile"]
    if profile is not None:
        required = {"id", "display_name", "power", "current_goal", "notes", "created_at", "updated_at"}
        if not isinstance(profile, dict) or required - set(profile) or not profile.get("display_name"):
            raise SnapshotValidationError("account_profile must be null or a complete profile object.")
        parse_datetime(profile["created_at"])
        parse_datetime(profile["updated_at"])

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            forbidden = FORBIDDEN_KEYS.intersection(key.lower() for key in value)
            if forbidden:
                raise SnapshotValidationError(f"Forbidden snapshot keys: {sorted(forbidden)}")
            for nested in value.values():
                walk(nested)
        elif isinstance(value, list):
            for nested in value:
                walk(nested)
        elif isinstance(value, str) and any(pattern.search(value) for pattern in FORBIDDEN_VALUE_PATTERNS):
            raise SnapshotValidationError("Snapshot contains a prohibited local or credential-like value.")

    walk(payload)
    required_by_group = {
        "account_rune_slot_configurations": {"account_id", "category", "unlocked_slots", "game_max_slots", "unlock_notes", "unlock_requirements", "created_at", "updated_at"},
        "heroes": {"id", "name", "level", "rarity", "stars", "active", "notes", "created_at", "updated_at"},
        "equipment": {"id", "name", "slot", "set_name", "rarity", "enhancement_level", "item_level", "equipped", "notes", "verified", "created_at", "updated_at"},
        "account_runes": {"id", "account_id", "rune_slug", "canonical_name", "category", "evolution_level", "evolution_stage_key", "evolution_stage_name", "rarity_family", "plus_rank", "quantity", "equipped", "equipped_slot", "verified", "detection_confidence", "notes", "enchantment_inventory_status", "enchantment_inventory_verification_source", "enchantment_inventory_source_capture_reference", "enchantment_inventory_observed_at", "confirmed_active_enchantments", "unverified_active_enchantments", "created_at", "updated_at"},
        "relics": {"id", "name", "rarity", "level", "equipped", "effect_text", "notes", "verified", "created_at", "updated_at"},
        "pets": {"id", "name", "species", "rarity", "level", "equipped", "effect_text", "notes", "verified", "created_at", "updated_at"},
        "builds": {"id", "name", "purpose", "hero_id", "notes", "status", "confidence", "runes", "unknown_rune_slots", "equipment", "relics", "pets", "created_at", "updated_at"},
    }
    for group, required in required_by_group.items():
        if group == "account_rune_slot_configurations":
            categories: set[str] = set()
            for item in payload[group]:
                if not isinstance(item, dict) or required - set(item):
                    raise SnapshotValidationError("Invalid rune slot configuration.")
                if (
                    item["category"] not in RUNE_CATEGORIES
                    or item["category"] in categories
                    or not isinstance(item["unlocked_slots"], int)
                    or not isinstance(item["game_max_slots"], int)
                    or item["unlocked_slots"] < 0
                    or item["game_max_slots"] < item["unlocked_slots"]
                ):
                    raise SnapshotValidationError("Invalid rune slot configuration values.")
                categories.add(item["category"])
                parse_datetime(item["created_at"])
                parse_datetime(item["updated_at"])
            continue
        ids: set[int] = set()
        for item in payload[group]:
            if not isinstance(item, dict) or not isinstance(item.get("id"), int) or not item.get("name") and group != "account_runes":
                raise SnapshotValidationError(f"Invalid item in {group}.")
            if required - set(item):
                raise SnapshotValidationError(f"{group} item is missing fields: {sorted(required - set(item))}")
            if item["id"] in ids:
                raise SnapshotValidationError(f"Duplicate id in {group}: {item['id']}")
            ids.add(item["id"])
            parse_datetime(item["created_at"])
            parse_datetime(item["updated_at"])
    for item in payload["account_runes"]:
        stage = STAGE_BY_KEY.get(item.get("evolution_stage_key"))
        if not item["rune_slug"] or not item["canonical_name"] or item["category"] not in RUNE_CATEGORIES or stage is None or item["evolution_level"] != stage["evolution_level"] or item["enchantment_inventory_status"] not in {"unknown", "partially_recorded", "complete", "confirmed_none", "not_applicable"}:
            raise SnapshotValidationError("Invalid account rune catalog reference.")
        if not all(isinstance(item.get(key), list) for key in ("confirmed_active_enchantments", "unverified_active_enchantments")):
            raise SnapshotValidationError("Invalid account rune enchantment lists.")
    if payload["account_runes"] and profile is None:
        raise SnapshotValidationError("Snapshots with account runes require an account profile.")
    if profile and any(item["account_id"] != profile["id"] for item in payload["account_runes"]):
        raise SnapshotValidationError("Account rune account_id must match account_profile.id.")
    if profile and any(item["account_id"] != profile["id"] for item in payload["account_rune_slot_configurations"]):
        raise SnapshotValidationError("Rune slot configuration account_id must match account_profile.id.")
    if payload["account_rune_slot_configurations"] and profile is None:
        raise SnapshotValidationError("Rune slot configurations require an account profile.")
    hero_ids = {item["id"] for item in payload["heroes"]}
    account_rune_ids = {item["id"] for item in payload["account_runes"]}
    equipment_ids = {item["id"] for item in payload["equipment"]}
    relic_ids = {item["id"] for item in payload["relics"]}
    pet_ids = {item["id"] for item in payload["pets"]}
    specs = (("runes", "account_rune_id", account_rune_ids), ("equipment", "equipment_id", equipment_ids), ("relics", "relic_id", relic_ids), ("pets", "pet_id", pet_ids))
    for build in payload["builds"]:
        if build.get("status") not in {"draft", "validated"} or build.get("confidence") not in {None, "low", "medium", "high"}:
            raise SnapshotValidationError(f"Build {build['name']} has invalid validation metadata.")
        if not isinstance(build.get("unknown_rune_slots"), list):
            raise SnapshotValidationError(f"Build {build['name']} has invalid unknown rune slots.")
        for slot in build["unknown_rune_slots"]:
            if (
                not isinstance(slot, dict)
                or set(slot) != {"category", "slot_index", "label", "notes"}
                or slot["category"] not in RUNE_CATEGORIES
                or not isinstance(slot["slot_index"], int)
                or slot["slot_index"] < 1
                or not slot["label"]
            ):
                raise SnapshotValidationError(f"Build {build['name']} has an invalid unknown rune slot.")
        if build["hero_id"] not in hero_ids:
            raise SnapshotValidationError(f"Build {build['name']} references an unknown hero.")
        for key, id_key, valid_ids in specs:
            if not isinstance(build[key], list) or any(not isinstance(link, dict) or link.get(id_key) not in valid_ids for link in build[key]):
                raise SnapshotValidationError(f"Build {build['name']} has an invalid {key} reference.")
    return payload


def load_snapshot(path: Path) -> dict[str, Any]:
    try:
        return validate_snapshot(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as exc:
        raise SnapshotValidationError(f"Cannot read valid JSON from {path}: {exc}") from exc


def import_snapshot(db: Session, payload: dict[str, Any], dry_run: bool = False) -> dict[str, int]:
    payload = validate_snapshot(payload)
    counts = {key: len(payload[key]) for key in ("account_rune_slot_configurations", "heroes", "equipment", "account_runes", "relics", "pets", "builds")}
    counts["account_profiles"] = 1 if payload["account_profile"] else 0
    if dry_run:
        return counts
    stages = ensure_evolution_stages(db)
    for model in (BuildRune, BuildUnknownRuneSlot, BuildEquipment, BuildRelic, BuildPet, Build, AccountRuneEnchantment, AccountRune, AccountRuneSlotConfig, Equipment, Relic, Pet, Hero, AccountProfile):
        db.execute(delete(model))

    def common(item: dict[str, Any]) -> dict[str, Any]:
        return {"id": item["id"], "created_at": parse_datetime(item["created_at"]), "updated_at": parse_datetime(item["updated_at"])}

    profile = payload["account_profile"]
    if profile:
        db.add(AccountProfile(**common(profile), display_name=profile["display_name"], power=profile.get("power"), current_goal=profile.get("current_goal"), notes=profile.get("notes")))
    for item in payload["account_rune_slot_configurations"]:
        db.add(
            AccountRuneSlotConfig(
                account_id=item["account_id"],
                category=item["category"],
                unlocked_slots=item["unlocked_slots"],
                game_max_slots=item["game_max_slots"],
                unlock_notes=item.get("unlock_notes"),
                unlock_requirements_json=json.dumps(item.get("unlock_requirements"), sort_keys=True) if item.get("unlock_requirements") is not None else None,
                created_at=parse_datetime(item["created_at"]),
                updated_at=parse_datetime(item["updated_at"]),
            )
        )
    for item in payload["heroes"]:
        db.add(Hero(**common(item), name=item["name"], level=item.get("level"), rarity=item.get("rarity"), stars=item.get("stars"), active=bool(item.get("active")), notes=item.get("notes")))
    for item in payload["equipment"]:
        db.add(Equipment(**common(item), name=item["name"], slot=item["slot"], set_name=item.get("set_name"), rarity=item["rarity"], enhancement_level=item.get("enhancement_level", 0), item_level=item.get("item_level"), equipped=bool(item.get("equipped")), notes=item.get("notes"), verified=bool(item.get("verified"))))
    for item in payload["relics"]:
        db.add(Relic(**common(item), name=item["name"], rarity=item.get("rarity"), level=item.get("level"), equipped=bool(item.get("equipped")), effect_text=item.get("effect_text"), notes=item.get("notes"), verified=bool(item.get("verified"))))
    for item in payload["pets"]:
        db.add(Pet(**common(item), name=item["name"], species=item.get("species"), rarity=item.get("rarity"), level=item.get("level"), equipped=bool(item.get("equipped")), effect_text=item.get("effect_text"), notes=item.get("notes"), verified=bool(item.get("verified"))))
    db.flush()
    definitions = {item.slug: item for item in db.scalars(select(RuneDefinition)).all()}
    for item in payload["account_runes"]:
        stage = stages[item["evolution_stage_key"]]
        definition = definitions.get(item["rune_slug"])
        if definition is None:
            definition = RuneDefinition(slug=item["rune_slug"], canonical_name=item["canonical_name"], category=item["category"], active=True)
            db.add(definition)
            db.flush()
            definitions[definition.slug] = definition
        elif definition.canonical_name != item["canonical_name"] or definition.category != item["category"]:
            raise SnapshotValidationError(f"Catalog slug conflict during import: {item['rune_slug']}")
        if item.get("_legacy_effect_text") and not db.scalar(select(RuneTier).where(RuneTier.rune_definition_id == definition.id, RuneTier.evolution_stage_id == stage.id)):
            db.add(RuneTier(rune_definition_id=definition.id, evolution_stage_id=stage.id, rarity=stage.display_name, effect_text=item["_legacy_effect_text"]))
        db.add(AccountRune(**common(item), account_id=item["account_id"], rune_definition_id=definition.id, evolution_stage_id=stage.id, rarity=stage.rarity_family, enhancement_level=stage.plus_rank or 0, quantity=item.get("quantity", 1), equipped=bool(item.get("equipped")), equipped_slot=item.get("equipped_slot"), verified=bool(item.get("verified")), detection_confidence=item.get("detection_confidence"), notes=item.get("notes"), enchantment_inventory_status=item.get("enchantment_inventory_status", "unknown"), enchantment_inventory_verification_source=item.get("enchantment_inventory_verification_source"), enchantment_inventory_source_capture_reference=item.get("enchantment_inventory_source_capture_reference"), enchantment_inventory_observed_at=parse_datetime(item["enchantment_inventory_observed_at"]) if item.get("enchantment_inventory_observed_at") else None))
    db.flush()
    enchantments = {item.source_cell_id: item for item in db.scalars(select(RuneEnchantment)).all()}
    account_runes_by_id = {item.id: item for item in db.scalars(select(AccountRune)).all()}
    for item in payload["account_runes"]:
        account_rune = account_runes_by_id[item["id"]]
        for verified, key in ((True, "confirmed_active_enchantments"), (False, "unverified_active_enchantments")):
            for observed in item.get(key, []):
                enchantment = enchantments.get(observed.get("enchantment_key"))
                if enchantment is None or not (
                    enchantment.rune_definition_id == account_rune.rune_definition_id
                    or (
                        enchantment.rune_definition_id is None
                        and enchantment.category == account_rune.rune_definition.category
                    )
                ):
                    raise SnapshotValidationError(f"Invalid enchantment reference for {item['rune_slug']}")
                db.add(AccountRuneEnchantment(
                    account_rune_id=account_rune.id,
                    rune_enchantment_id=enchantment.id,
                    slot_index=observed.get("slot_index"),
                    active=True,
                    verified=verified,
                    verification_source=observed.get("verification_source", "manual_entry"),
                    notes=observed.get("notes"),
                    observed_at=parse_datetime(observed["observed_at"]) if observed.get("observed_at") else None,
                    reviewer_notes=observed.get("reviewer_notes"),
                    observed_effect_text=observed.get("effect_text") or enchantment.effect_text,
                    source_capture_reference=observed.get("source_capture_reference"),
                ))
    for item in payload["builds"]:
        build = Build(**common(item), name=item["name"], purpose=item["purpose"], hero_id=item["hero_id"], notes=item.get("notes"), status=item.get("status", "draft"), confidence=item.get("confidence"))
        build.rune_links = [BuildRune(account_rune_id=link["account_rune_id"], slot_label=link.get("slot_label")) for link in item["runes"]]
        build.equipment_links = [BuildEquipment(equipment_id=link["equipment_id"], slot_label=link.get("slot_label")) for link in item["equipment"]]
        build.relic_links = [BuildRelic(relic_id=link["relic_id"], slot_label=link.get("slot_label")) for link in item["relics"]]
        build.pet_links = [BuildPet(pet_id=link["pet_id"], slot_label=link.get("slot_label")) for link in item["pets"]]
        build.unknown_rune_slots = [
            BuildUnknownRuneSlot(
                category=slot["category"],
                slot_index=slot["slot_index"],
                label=slot["label"],
                notes=slot.get("notes"),
            )
            for slot in item.get("unknown_rune_slots", [])
        ]
        db.add(build)
    db.commit()
    return counts
