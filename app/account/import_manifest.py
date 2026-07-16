from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.account.manifest import ManifestValidationError, import_manifest, load_manifest
from app.database import SessionLocal


def main() -> int:
    parser = argparse.ArgumentParser(description="Import a validated account inventory manifest.")
    parser.add_argument("path", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Validate and preview without changing the database.")
    mode.add_argument("--apply", action="store_true", help="Apply changes transactionally.")
    args = parser.parse_args()
    try:
        payload = load_manifest(args.path)
        with SessionLocal() as db:
            report = import_manifest(db, payload, dry_run=not args.apply)
    except ManifestValidationError as exc:
        print(json.dumps({"error": str(exc)}, indent=2))
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
