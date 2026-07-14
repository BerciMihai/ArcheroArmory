from app.catalog.service import DEFAULT_CATALOG_PATH, write_catalog
from app.database import SessionLocal


def main() -> None:
    with SessionLocal() as db:
        changed = write_catalog(db, DEFAULT_CATALOG_PATH)
    print(f"{'Updated' if changed else 'Unchanged'}: {DEFAULT_CATALOG_PATH}")


if __name__ == "__main__":
    main()
