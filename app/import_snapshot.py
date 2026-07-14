import argparse
from pathlib import Path

from app.database import SessionLocal
from app.snapshot import DEFAULT_SNAPSHOT_PATH, import_snapshot, load_snapshot


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and import a public ArcheroArmory account snapshot.")
    parser.add_argument("path", nargs="?", type=Path, default=DEFAULT_SNAPSHOT_PATH)
    parser.add_argument("--dry-run", action="store_true", help="Validate and report counts without modifying SQLite.")
    args = parser.parse_args()
    payload = load_snapshot(args.path)
    with SessionLocal() as db:
        counts = import_snapshot(db, payload, dry_run=args.dry_run)
    mode = "Dry run valid" if args.dry_run else "Imported"
    print(f"{mode}: " + ", ".join(f"{key}={value}" for key, value in sorted(counts.items())))


if __name__ == "__main__":
    main()
