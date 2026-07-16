from __future__ import annotations

import argparse
from pathlib import Path

from app.builds.context import DEFAULT_BUILD_CONTEXT_PATH, write_build_context
from app.database import SessionLocal


def main() -> int:
    parser = argparse.ArgumentParser(description="Export deterministic account data for build analysis.")
    parser.add_argument("--output", type=Path, default=DEFAULT_BUILD_CONTEXT_PATH)
    args = parser.parse_args()
    with SessionLocal() as db:
        changed = write_build_context(db, args.output)
    print(f"{'Updated' if changed else 'Unchanged'}: {args.output.as_posix()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
