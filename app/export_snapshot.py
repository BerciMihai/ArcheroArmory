from app.database import SessionLocal
from app.snapshot import DEFAULT_SNAPSHOT_PATH, write_snapshot


def main() -> None:
    with SessionLocal() as db:
        changed = write_snapshot(db, DEFAULT_SNAPSHOT_PATH)
    print(f"{'Updated' if changed else 'Unchanged'}: {DEFAULT_SNAPSHOT_PATH}")


if __name__ == "__main__":
    main()
