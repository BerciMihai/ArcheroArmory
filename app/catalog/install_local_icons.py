from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.catalog.icons import install_local_icons
from app.database import SessionLocal


def main() -> int:
    parser = argparse.ArgumentParser(description="Install verified rune icons from an offline source directory.")
    parser.add_argument("--source-root", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as db:
        report = install_local_icons(db, args.source_root, apply=args.apply)
    print(json.dumps(report.as_dict(), indent=2, sort_keys=True))
    return 0 if not report.invalid_images and not report.ambiguous else 1


if __name__ == "__main__":
    raise SystemExit(main())
