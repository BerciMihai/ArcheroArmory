import argparse
import json
from pathlib import Path

from sqlalchemy import select

from app.catalog.service import DEFAULT_CATALOG_PATH, apply_catalog_import, write_catalog
from app.catalog_sources import CatalogValidationError, LocalJsonCatalogSource
from app.database import SessionLocal
from app.models import CatalogSource


def main() -> None:
    parser = argparse.ArgumentParser(description="Import a normalized Archero 2 rune catalog JSON file.")
    parser.add_argument("file", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    try:
        payload = LocalJsonCatalogSource().load(args.file)
    except CatalogValidationError as exc:
        parser.error(str(exc))
    with SessionLocal() as db:
        report = apply_catalog_import(db, payload, dry_run=args.dry_run)
        if not args.dry_run:
            source = db.scalar(select(CatalogSource).where(CatalogSource.slug == payload.source.slug))
            if source:
                source.adapter_config_json = json.dumps({"path": str(args.file.resolve())}, separators=(",", ":"))
                db.commit()
        print(f"Additions: {len(report.additions)}")
        for value in report.additions:
            print(f"  + {value}")
        print(f"Changes: {len(report.changes)}")
        for value in report.changes:
            print(f"  ~ {value}")
        print(f"Unchanged: {len(report.unchanged)}")
        print(f"Conflicted: {len(report.conflicts)}")
        print(f"Invalid: {len(report.invalid)}")
        for category, count in sorted(report.category_counts.items()):
            print(f"{category}: {count}")
        print(f"Aliases: {report.alias_count}")
        print(f"Tier/effects: {report.tier_effect_count}")
        print(f"Matched account runes: {len(report.matched_account_runes)}")
        print(f"Unmatched account runes: {len(report.unmatched_account_runes)}")
        for conflict in report.conflicts:
            print(f"  ! {conflict}")
        if report.conflicts or report.invalid:
            raise SystemExit(2)
        if not args.dry_run:
            changed = write_catalog(db, DEFAULT_CATALOG_PATH, payload.source)
            print(f"Catalog file: {'updated' if changed else 'unchanged'}")


if __name__ == "__main__":
    main()
