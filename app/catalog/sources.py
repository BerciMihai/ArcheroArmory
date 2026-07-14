from __future__ import annotations

import argparse

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import CatalogConflict, CatalogSource, CatalogSourceRecord


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect configured catalog sources.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("list", help="List registered sources")
    for command in ("enable", "disable"):
        command_parser = subcommands.add_parser(command, help=f"{command.title()} a registered source")
        command_parser.add_argument("source_slug")
    args = parser.parse_args()
    if args.command == "list":
        with SessionLocal() as db:
            sources = db.scalars(select(CatalogSource).order_by(CatalogSource.priority, CatalogSource.slug)).all()
            for source in sources:
                records = db.scalar(
                    select(func.count(CatalogSourceRecord.id)).where(CatalogSourceRecord.catalog_source_id == source.id)
                ) or 0
                conflicts = db.scalar(
                    select(func.count(CatalogConflict.id))
                    .join(CatalogConflict.incoming_source_record)
                    .where(CatalogSourceRecord.catalog_source_id == source.id, CatalogConflict.status == "open")
                ) or 0
                print(
                    f"{source.slug}: type={source.source_type} enabled={str(source.enabled).lower()} "
                    f"priority={source.priority} records={records} open_conflicts={conflicts}"
                )
            if not sources:
                print("No catalog sources configured.")
    else:
        with SessionLocal() as db:
            source = db.scalar(select(CatalogSource).where(CatalogSource.slug == args.source_slug))
            if source is None:
                raise SystemExit(f"Unknown source: {args.source_slug}")
            source.enabled = args.command == "enable"
            db.commit()
            print(f"{source.slug}: enabled={str(source.enabled).lower()}")


if __name__ == "__main__":
    main()
