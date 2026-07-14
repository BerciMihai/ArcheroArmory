from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path

from app.catalog.service import content_hash
from app.catalog_sources import CatalogPayload


SNAPSHOT_ROOT = Path("catalog/source_snapshots")


def write_source_snapshot(payload: CatalogPayload, root: Path = SNAPSHOT_ROOT) -> Path:
    """Persist only normalized structured data required to reproduce a sync."""
    structured = {
        "source": payload.source.slug,
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "source_url": payload.source.source_url,
        "adapter_version": payload.source.adapter_version,
        "records": [
            {
                "canonical_name": rune.canonical_name,
                "slug": rune.slug,
                "category": rune.category,
                "tiers": [
                    {
                        "rarity": tier.rarity,
                        "effect_text": tier.effect_text,
                        "structured_effect_json": json.loads(tier.structured_effect_json)
                        if tier.structured_effect_json
                        else None,
                    }
                    for tier in rune.tiers
                ],
            }
            for rune in payload.runes
        ],
    }
    structured["content_hash"] = content_hash(structured["records"])
    directory = root / payload.source.slug
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{structured['content_hash']}.json"
    if not path.exists():
        path.write_text(json.dumps(structured, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
