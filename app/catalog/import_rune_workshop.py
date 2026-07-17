import argparse
import json
from pathlib import Path

from app.catalog.rune_workshop import DEFAULT_ANALYSIS_PATH, import_workshop
from app.database import SessionLocal


def main() -> int:
    parser = argparse.ArgumentParser(description="Import Rune Workshop progression from a verified offline analysis.")
    parser.add_argument("--analysis", type=Path, default=DEFAULT_ANALYSIS_PATH)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as db:
        report = import_workshop(db, args.analysis, apply=args.apply)
    print(json.dumps(report.as_dict(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
