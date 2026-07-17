from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.account.enchantments_manifest import EnchantmentManifestError, import_manifest, load_manifest
from app.database import SessionLocal


def main() -> int:
    parser = argparse.ArgumentParser(description="Import account rune enchantment observations")
    parser.add_argument("path", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    db = SessionLocal()
    try:
        summary = import_manifest(db, load_manifest(args.path), apply=args.apply)
        print(json.dumps(summary.to_dict(), indent=2, sort_keys=True))
        return 0
    except EnchantmentManifestError as exc:
        print(json.dumps({"error": str(exc)}, indent=2))
        return 2
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
