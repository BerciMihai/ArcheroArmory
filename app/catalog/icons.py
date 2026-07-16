from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
import struct

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import RuneDefinition, RuneIconMetadata


PROJECT_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_ICON_DIR = PROJECT_ROOT / "instance" / "catalog_icons" / "runes"
ICON_MANIFEST_PATH = PROJECT_ROOT / "catalog" / "rune_icons_manifest.json"
ATTRIBUTION = "Archero 2 Wiki and Guides — Game Vault community wiki"


@dataclass
class IconInstallReport:
    dry_run: bool
    matched_icons: int = 0
    unchanged: int = 0
    missing_definitions: list[str] = field(default_factory=list)
    ambiguous: list[str] = field(default_factory=list)
    invalid_images: list[str] = field(default_factory=list)
    unmatched_files: int = 0
    changes_to_apply: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


def inspect_image(path: Path) -> tuple[str, int, int, str]:
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24:
        width, height = struct.unpack(">II", data[16:24])
        return "image/png", width, height, digest
    if data.startswith((b"GIF87a", b"GIF89a")) and len(data) >= 10:
        width, height = struct.unpack("<HH", data[6:10])
        return "image/gif", width, height, digest
    if data[:2] == b"\xff\xd8":
        index = 2
        while index + 9 < len(data):
            if data[index] != 0xFF:
                index += 1
                continue
            marker = data[index + 1]
            index += 2
            if marker in (0xD8, 0xD9):
                continue
            if index + 2 > len(data):
                break
            length = struct.unpack(">H", data[index:index + 2])[0]
            if marker in range(0xC0, 0xC4):
                height, width = struct.unpack(">HH", data[index + 3:index + 7])
                return "image/jpeg", width, height, digest
            index += length
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP" and len(data) >= 30:
        chunk = data[12:16]
        if chunk == b"VP8X":
            width = 1 + int.from_bytes(data[24:27], "little")
            height = 1 + int.from_bytes(data[27:30], "little")
            return "image/webp", width, height, digest
        if chunk == b"VP8L" and data[20] == 0x2F:
            bits = int.from_bytes(data[21:25], "little")
            return "image/webp", (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1, digest
    raise ValueError("unsupported or invalid image content")


def _extension(mime: str) -> str:
    return {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}[mime]


def discover_icon_candidates(source_root: Path, metadata: RuneIconMetadata) -> list[Path]:
    if not metadata.relative_filename:
        return []
    filename = Path(metadata.relative_filename).name.casefold()
    return sorted(path for path in source_root.rglob("*") if path.is_file() and path.name.casefold() == filename)


def install_local_icons(db: Session, source_root: Path, *, apply: bool) -> IconInstallReport:
    source_root = source_root.resolve(strict=True)
    if not source_root.is_dir():
        raise ValueError("source-root must be a directory")
    report = IconInstallReport(dry_run=not apply)
    rows = db.scalars(
        select(RuneDefinition)
        .options(joinedload(RuneDefinition.icon_metadata))
        .order_by(RuneDefinition.slug)
    ).unique().all()
    selected: dict[str, tuple[Path, str, int, int, str]] = {}
    all_files = {path.resolve() for path in source_root.rglob("*") if path.is_file()}
    files_by_name: dict[str, list[Path]] = {}
    for path in all_files:
        files_by_name.setdefault(path.name.casefold(), []).append(path)
    used: set[Path] = set()
    for definition in rows:
        metadata = definition.icon_metadata
        if metadata is None or metadata.status != "available":
            report.missing_definitions.append(definition.slug)
            continue
        valid: list[tuple[Path, str, int, int, str]] = []
        filename = Path(metadata.relative_filename).name.casefold() if metadata.relative_filename else ""
        for path in sorted(files_by_name.get(filename, [])):
            try:
                mime, width, height, digest = inspect_image(path)
            except ValueError:
                report.invalid_images.append(path.name)
                continue
            if width <= 0 or height <= 0 or width > 4096 or height > 4096:
                report.invalid_images.append(path.name)
                continue
            if metadata.sha256 and digest != metadata.sha256:
                continue
            valid.append((path, mime, width, height, digest))
        distinct = {(item[4], item[1], item[2], item[3]) for item in valid}
        if not valid:
            report.missing_definitions.append(definition.slug)
            continue
        if len(distinct) > 1:
            report.ambiguous.append(definition.slug)
            continue
        chosen = valid[0]
        selected[definition.slug] = chosen
        used.update(item[0].resolve() for item in valid)
        target = RUNTIME_ICON_DIR / f"{definition.slug}{_extension(chosen[1])}"
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == chosen[4]:
            report.unchanged += 1
        else:
            report.changes_to_apply += 1
            if apply:
                RUNTIME_ICON_DIR.mkdir(parents=True, exist_ok=True)
                target.write_bytes(chosen[0].read_bytes())
        report.matched_icons += 1
    report.unmatched_files = len(all_files - used)
    if apply:
        write_icon_manifest(db, selected)
    return report


def icon_manifest(db: Session, selected: dict[str, tuple[Path, str, int, int, str]] | None = None) -> dict:
    selected = selected or {}
    rows = db.scalars(select(RuneDefinition).options(joinedload(RuneDefinition.icon_metadata)).order_by(RuneDefinition.slug)).unique().all()
    icons = []
    for definition in rows:
        found = selected.get(definition.slug)
        if found:
            _, mime, width, height, digest = found
            ext = _extension(mime)
            available = True
        else:
            candidates = list(RUNTIME_ICON_DIR.glob(f"{definition.slug}.*")) if RUNTIME_ICON_DIR.exists() else []
            valid = None
            for candidate in candidates:
                try:
                    valid = (candidate, *inspect_image(candidate))
                    break
                except ValueError:
                    continue
            if valid:
                _, mime, width, height, digest = valid
                ext = _extension(mime)
                available = True
            else:
                mime, width, height, digest, ext, available = None, None, None, None, ".png", False
        icons.append({
            "rune_slug": definition.slug,
            "availability": "available_local" if available else "missing",
            "expected_runtime_filename": f"{definition.slug}{ext}",
            "width": width,
            "height": height,
            "format": mime.split("/")[-1] if mime else None,
            "content_hash": digest,
            "source_revision": "1848",
            "attribution": ATTRIBUTION,
            "confidence": "high" if available else "high",
        })
    return {"schema_version": 1, "icons": icons}


def write_icon_manifest(db: Session, selected: dict[str, tuple[Path, str, int, int, str]] | None = None) -> bool:
    payload = json.dumps(icon_manifest(db, selected), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if ICON_MANIFEST_PATH.exists() and ICON_MANIFEST_PATH.read_text(encoding="utf-8") == payload:
        return False
    ICON_MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    ICON_MANIFEST_PATH.write_text(payload, encoding="utf-8")
    return True


def runtime_icon_path(slug: str) -> Path | None:
    if not slug or any(character not in "abcdefghijklmnopqrstuvwxyz0123456789-" for character in slug):
        return None
    for suffix in (".webp", ".png", ".jpg", ".gif"):
        candidate = RUNTIME_ICON_DIR / f"{slug}{suffix}"
        if candidate.is_file():
            try:
                inspect_image(candidate)
            except ValueError:
                continue
            return candidate
    return None
