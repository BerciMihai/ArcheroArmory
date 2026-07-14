import argparse
from pathlib import Path

from app.catalog.service import DEFAULT_CATALOG_PATH, apply_catalog_import, write_catalog
from app.catalog_sources import CatalogValidationError, LocalJsonCatalogSource
from app.database import SessionLocal


def main() -> None:
    parser = argparse.ArgumentParser(description="Import a normalized Archero 2 rune catalog JSON file.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        payload = LocalJsonCatalogSource().load(args.file)
    except CatalogValidationError as exc:
        parser.error(str(exc))
    with SessionLocal() as db:
        report = apply_catalog_import(db, payload, dry_run=args.dry_run)
        if report.conflicts:
            for conflict in report.conflicts:
                print(f"CONFLICT: {conflict}")
            raise SystemExit(2)
        print(f"Additions: {len(report.additions)}")
        for value in report.additions:
            print(f"  + {value}")
        print(f"Changes: {len(report.changes)}")
        for value in report.changes:
            print(f"  ~ {value}")
        if not args.dry_run:
            changed = write_catalog(db, DEFAULT_CATALOG_PATH, payload.source)
            print(f"Catalog file: {'updated' if changed else 'unchanged'}")


if __name__ == "__main__":
    main()
