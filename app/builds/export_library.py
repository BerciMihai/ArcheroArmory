from app.builds.library import DEFAULT_BUILD_LIBRARY_PATH, write_build_library
from app.database import SessionLocal


def main() -> None:
    with SessionLocal() as db:
        changed = write_build_library(db)
    print(f"Build library {'updated' if changed else 'unchanged'}: {DEFAULT_BUILD_LIBRARY_PATH}")


if __name__ == "__main__":
    main()
