from app.catalog.progression import DEFAULT_PROGRESSION_CONTEXT_PATH, write_progression_context
from app.database import SessionLocal


def main() -> None:
    with SessionLocal() as db:
        changed = write_progression_context(db)
    print(f"{'Updated' if changed else 'Unchanged'}: {DEFAULT_PROGRESSION_CONTEXT_PATH.name}")


if __name__ == "__main__":
    main()
