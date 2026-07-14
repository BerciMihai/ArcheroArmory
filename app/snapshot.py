from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, joinedload

from app.models import (
    AccountProfile,
    Build,
    BuildEquipment,
    BuildPet,
    BuildRelic,
    BuildRune,
    Equipment,
    Hero,
    Pet,
    Relic,
    Rune,
    RUNE_CATEGORIES,
)


SCHEMA_VERSION = 1
DEFAULT_SNAPSHOT_PATH = Path("shared/account_snapshot.json")
TOP_LEVEL_KEYS = {"schema_version", "account_profile", "heroes", "equipment", "runes", "relics", "pets", "builds"}
FORBIDDEN_KEYS = {
    "database_url",
    "file_path",
    "local_path",
    "ip_address",
    "environment",
    "credentials",
    "token",
    "password",
    "git_config",
}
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


def create_snapshot(db: Session) -> dict[str, Any]:
    profile = db.scalar(select(AccountProfile).order_by(AccountProfile.id).limit(1))
    heroes = db.scalars(select(Hero).order_by(Hero.name, Hero.id)).all()
    equipment = db.scalars(select(Equipment).order_by(Equipment.slot, Equipment.name, Equipment.id)).all()
    runes = db.scalars(select(Rune).order_by(Rune.category, Rune.name, Rune.id)).all()
    relics = db.scalars(select(Relic).order_by(Relic.name, Relic.id)).all()
    pets = db.scalars(select(Pet).order_by(Pet.name, Pet.id)).all()
    builds = db.scalars(
        select(Build)
        .options(
            joinedload(Build.rune_links).joinedload(BuildRune.rune),
            joinedload(Build.equipment_links).joinedload(BuildEquipment.equipment),
            joinedload(Build.relic_links).joinedload(BuildRelic.relic),
            joinedload(Build.pet_links).joinedload(BuildPet.pet),
        )
        .order_by(Build.name, Build.id)
    ).unique().all()

    return {
        "schema_version": SCHEMA_VERSION,
        "account_profile": None
        if profile is None
        else {
            "id": profile.id,
            "display_name": profile.display_name,
            "power": profile.power,
            "current_goal": profile.current_goal,
            "notes": profile.notes,
            **timestamps(profile),
        },
        "heroes": [
            {
                "id": item.id,
                "name": item.name,
                "level": item.level,
                "rarity": item.rarity,
                "stars": item.stars,
                "active": item.active,
                "notes": item.notes,
                **timestamps(item),
            }
            for item in heroes
        ],
        "equipment": [
            {
                "id": item.id,
                "name": item.name,
                "slot": item.slot,
                "set_name": item.set_name,
                "rarity": item.rarity,
                "enhancement_level": item.enhancement_level,
                "item_level": item.item_level,
                "equipped": item.equipped,
                "notes": item.notes,
                "verified": item.verified,
                **timestamps(item),
            }
            for item in equipment
        ],
        "runes": [
            {
                "id": item.id,
                "name": item.name,
                "category": item.category,
                "rarity": item.rarity,
                "enhancement_level": item.enhancement_level,
                "quantity": item.quantity,
                "equipped": item.equipped,
                "equipped_slot": item.equipped_slot,
                "effect_text": item.effect_text,
                "notes": item.notes,
                "verified": item.verified,
                **timestamps(item),
            }
            for item in runes
        ],
        "relics": [
            {
                "id": item.id,
                "name": item.name,
                "rarity": item.rarity,
                "level": item.level,
                "equipped": item.equipped,
                "effect_text": item.effect_text,
                "notes": item.notes,
                "verified": item.verified,
                **timestamps(item),
            }
            for item in relics
        ],
        "pets": [
            {
                "id": item.id,
                "name": item.name,
                "species": item.species,
                "rarity": item.rarity,
                "level": item.level,
                "equipped": item.equipped,
                "effect_text": item.effect_text,
                "notes": item.notes,
                "verified": item.verified,
                **timestamps(item),
            }
            for item in pets
        ],
        "builds": [
            {
                "id": item.id,
                "name": item.name,
                "purpose": item.purpose,
                "hero_id": item.hero_id,
                "notes": item.notes,
                "runes": [
                    {"rune_id": link.rune_id, "slot_label": link.slot_label}
                    for link in sorted(item.rune_links, key=lambda link: (link.slot_label or "", link.rune.name, link.rune_id))
                ],
                "equipment": [
                    {"equipment_id": link.equipment_id, "slot_label": link.slot_label}
                    for link in sorted(item.equipment_links, key=lambda link: (link.slot_label or "", link.equipment.name, link.equipment_id))
                ],
                "relics": [
                    {"relic_id": link.relic_id, "slot_label": link.slot_label}
                    for link in sorted(item.relic_links, key=lambda link: (link.slot_label or "", link.relic.name, link.relic_id))
                ],
                "pets": [
                    {"pet_id": link.pet_id, "slot_label": link.slot_label}
                    for link in sorted(item.pet_links, key=lambda link: (link.slot_label or "", link.pet.name, link.pet_id))
                ],
                **timestamps(item),
            }
            for item in builds
        ],
    }


def write_snapshot(db: Session, path: Path = DEFAULT_SNAPSHOT_PATH) -> bool:
    payload = create_snapshot(db)
    validate_snapshot(payload)
    if path.exists():
        try:
            if json.loads(path.read_text(encoding="utf-8")) == payload:
                return False
        except (json.JSONDecodeError, OSError):
            pass
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return True


def validate_snapshot(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise SnapshotValidationError("Snapshot root must be a JSON object.")
    if set(payload) != TOP_LEVEL_KEYS:
        missing = sorted(TOP_LEVEL_KEYS - set(payload))
        extra = sorted(set(payload) - TOP_LEVEL_KEYS)
        raise SnapshotValidationError(f"Invalid top-level keys. Missing: {missing}; extra: {extra}")
    if payload["schema_version"] != SCHEMA_VERSION:
        raise SnapshotValidationError(f"Unsupported schema_version: {payload['schema_version']}")
    for key in ("heroes", "equipment", "runes", "relics", "pets", "builds"):
        if not isinstance(payload[key], list):
            raise SnapshotValidationError(f"{key} must be an array.")
    profile = payload["account_profile"]
    if profile is not None:
        required_profile = {"id", "display_name", "power", "current_goal", "notes", "created_at", "updated_at"}
        if not isinstance(profile, dict) or required_profile - set(profile) or not profile.get("display_name"):
            raise SnapshotValidationError("account_profile must be null or a complete profile object.")
        parse_datetime(profile.get("created_at"))
        parse_datetime(profile.get("updated_at"))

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
            raise SnapshotValidationError("Snapshot contains a prohibited path, address, connection string, or credential-like value.")

    walk(payload)
    required_fields = {
        "heroes": {"id", "name", "level", "rarity", "stars", "active", "notes", "created_at", "updated_at"},
        "equipment": {"id", "name", "slot", "set_name", "rarity", "enhancement_level", "item_level", "equipped", "notes", "verified", "created_at", "updated_at"},
        "runes": {"id", "name", "category", "rarity", "enhancement_level", "quantity", "equipped", "equipped_slot", "effect_text", "notes", "verified", "created_at", "updated_at"},
        "relics": {"id", "name", "rarity", "level", "equipped", "effect_text", "notes", "verified", "created_at", "updated_at"},
        "pets": {"id", "name", "species", "rarity", "level", "equipped", "effect_text", "notes", "verified", "created_at", "updated_at"},
        "builds": {"id", "name", "purpose", "hero_id", "notes", "runes", "equipment", "relics", "pets", "created_at", "updated_at"},
    }
    for group in ("heroes", "equipment", "runes", "relics", "pets", "builds"):
        ids: set[int] = set()
        for item in payload[group]:
            if not isinstance(item, dict) or not isinstance(item.get("id"), int) or not item.get("name"):
                raise SnapshotValidationError(f"Every {group} item needs an integer id and non-empty name.")
            missing = required_fields[group] - set(item)
            if missing:
                raise SnapshotValidationError(f"{group} item {item['id']} is missing fields: {sorted(missing)}")
            if item["id"] in ids:
                raise SnapshotValidationError(f"Duplicate id in {group}: {item['id']}")
            ids.add(item["id"])
            parse_datetime(item.get("created_at"))
            parse_datetime(item.get("updated_at"))
    for rune in payload["runes"]:
        if rune.get("category") not in RUNE_CATEGORIES:
            raise SnapshotValidationError(f"Invalid rune category: {rune.get('category')}")
    hero_ids = {item["id"] for item in payload["heroes"]}
    rune_ids = {item["id"] for item in payload["runes"]}
    equipment_ids = {item["id"] for item in payload["equipment"]}
    relic_ids = {item["id"] for item in payload["relics"]}
    pet_ids = {item["id"] for item in payload["pets"]}
    for build in payload["builds"]:
        if build.get("hero_id") not in hero_ids:
            raise SnapshotValidationError(f"Build {build['name']} references an unknown hero.")
        references = (
            ("runes", "rune_id", rune_ids),
            ("equipment", "equipment_id", equipment_ids),
            ("relics", "relic_id", relic_ids),
            ("pets", "pet_id", pet_ids),
        )
        for key, id_key, valid_ids in references:
            if not isinstance(build.get(key), list):
                raise SnapshotValidationError(f"Build {build['name']} field {key} must be an array.")
            if any(not isinstance(link, dict) or link.get(id_key) not in valid_ids for link in build[key]):
                raise SnapshotValidationError(f"Build {build['name']} has an invalid {key} reference.")
    return payload


def load_snapshot(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SnapshotValidationError(f"Cannot read valid JSON from {path}: {exc}") from exc
    return validate_snapshot(payload)


def import_snapshot(db: Session, payload: dict[str, Any], dry_run: bool = False) -> dict[str, int]:
    payload = validate_snapshot(payload)
    counts = {key: len(payload[key]) for key in ("heroes", "equipment", "runes", "relics", "pets", "builds")}
    counts["account_profiles"] = 1 if payload["account_profile"] else 0
    if dry_run:
        return counts

    for model in (BuildRune, BuildEquipment, BuildRelic, BuildPet, Build, Rune, Equipment, Relic, Pet, Hero, AccountProfile):
        db.execute(delete(model))

    def common(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": item["id"],
            "created_at": parse_datetime(item["created_at"]),
            "updated_at": parse_datetime(item["updated_at"]),
        }

    profile = payload["account_profile"]
    if profile:
        db.add(AccountProfile(**common(profile), display_name=profile["display_name"], power=profile.get("power"), current_goal=profile.get("current_goal"), notes=profile.get("notes")))
    for item in payload["heroes"]:
        db.add(Hero(**common(item), name=item["name"], level=item.get("level"), rarity=item.get("rarity"), stars=item.get("stars"), active=bool(item.get("active")), notes=item.get("notes")))
    for item in payload["runes"]:
        db.add(Rune(**common(item), name=item["name"], category=item["category"], rarity=item["rarity"], enhancement_level=item.get("enhancement_level", 0), quantity=item.get("quantity", 1), equipped=bool(item.get("equipped")), equipped_slot=item.get("equipped_slot"), effect_text=item.get("effect_text"), notes=item.get("notes"), verified=bool(item.get("verified"))))
    for item in payload["equipment"]:
        db.add(Equipment(**common(item), name=item["name"], slot=item["slot"], set_name=item.get("set_name"), rarity=item["rarity"], enhancement_level=item.get("enhancement_level", 0), item_level=item.get("item_level"), equipped=bool(item.get("equipped")), notes=item.get("notes"), verified=bool(item.get("verified"))))
    for item in payload["relics"]:
        db.add(Relic(**common(item), name=item["name"], rarity=item.get("rarity"), level=item.get("level"), equipped=bool(item.get("equipped")), effect_text=item.get("effect_text"), notes=item.get("notes"), verified=bool(item.get("verified"))))
    for item in payload["pets"]:
        db.add(Pet(**common(item), name=item["name"], species=item.get("species"), rarity=item.get("rarity"), level=item.get("level"), equipped=bool(item.get("equipped")), effect_text=item.get("effect_text"), notes=item.get("notes"), verified=bool(item.get("verified"))))
    db.flush()
    for item in payload["builds"]:
        build = Build(**common(item), name=item["name"], purpose=item["purpose"], hero_id=item["hero_id"], notes=item.get("notes"))
        build.rune_links = [BuildRune(rune_id=link["rune_id"], slot_label=link.get("slot_label")) for link in item["runes"]]
        build.equipment_links = [BuildEquipment(equipment_id=link["equipment_id"], slot_label=link.get("slot_label")) for link in item["equipment"]]
        build.relic_links = [BuildRelic(relic_id=link["relic_id"], slot_label=link.get("slot_label")) for link in item["relics"]]
        build.pet_links = [BuildPet(pet_id=link["pet_id"], slot_label=link.get("slot_label")) for link in item["pets"]]
        db.add(build)
    db.commit()
    return counts
