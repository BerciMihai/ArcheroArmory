from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.catalog.game_vault_offline import (
    OfflineCatalogValidationError,
    apply_offline_import,
    normalize_offline_report,
    plan_offline_import,
)
from app.catalog.service import DEFAULT_CATALOG_PATH, write_catalog
from app.database import SessionLocal


def main() -> None:
    parser = argparse.ArgumentParser(description="Import the offline user-supplied Game Vault rune report.")
    parser.add_argument("--candidates", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--report", type=Path, help="Optional machine-readable import report output.")
    args = parser.parse_args()
    try:
        normalized = normalize_offline_report(args.candidates)
        with SessionLocal() as db:
            report = plan_offline_import(db, normalized) if args.dry_run else apply_offline_import(db, normalized)
            if args.apply:
                write_catalog(db, DEFAULT_CATALOG_PATH)
    except OfflineCatalogValidationError as exc:
        parser.error(str(exc))
    result = report.as_dict()
    print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
