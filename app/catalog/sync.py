from __future__ import annotations

import argparse

from sqlalchemy import select

from app.catalog.adapters import AdapterConfigurationError, load_registered_source
from app.catalog.service import synchronize_catalog
from app.catalog.snapshots import write_source_snapshot
from app.catalog_sources import CatalogValidationError
from app.database import SessionLocal
from app.models import CatalogSource


def print_report(slug: str, report) -> None:
    counts = report.counts()
    print(
        f"{slug}: added={counts['added']} changed={counts['changed']} unchanged={counts['unchanged']} "
        f"conflicted={counts['conflicted']} invalid={counts['invalid']}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Synchronize approved Archero 2 rune catalog sources.")
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--source")
    selection.add_argument("--all", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    dry_run = not args.apply
    with SessionLocal() as db:
        statement = select(CatalogSource).order_by(CatalogSource.priority, CatalogSource.slug)
        statement = statement.where(CatalogSource.enabled.is_(True))
        if args.source:
            statement = statement.where(CatalogSource.slug == args.source)
        sources = db.scalars(statement).all()
        if not sources:
            raise SystemExit("No matching enabled source.")
        exit_code = 0
        for source in sources:
            try:
                payload = load_registered_source(source)
                report = synchronize_catalog(db, payload, dry_run=dry_run)
                if not dry_run:
                    write_source_snapshot(payload)
                print_report(source.slug, report)
                if report.invalid or report.conflicts:
                    exit_code = 2
            except (AdapterConfigurationError, CatalogValidationError) as exc:
                print(f"{source.slug}: added=0 changed=0 unchanged=0 conflicted=0 invalid=1")
                print(f"  ERROR: {exc}")
                exit_code = 2
        raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
