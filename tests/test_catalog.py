import json

import pytest
from sqlalchemy import select

from app.catalog.service import apply_catalog_import, write_catalog
from app.catalog_sources import CatalogValidationError, LocalJsonCatalogSource
from app.models import RuneDefinition


def catalog_json(runes):
    return {
        "schema_version": 1,
        "source": {"name": "Test source", "attribution": "Test fixture", "source_url": None, "synchronized_at": None},
        "runes": runes,
    }


def rune_record(name="Thunder Core", slug="thunder-core"):
    return {
        "canonical_name": name,
        "slug": slug,
        "category": "Ability",
        "description": "A normalized test definition",
        "icon_key": "bi-lightning",
        "active": True,
        "introduced_in_version": None,
        "deprecated_in_version": None,
        "tiers": [{"rarity": "Epic", "effect_text": "Test effect", "effect_data_json": {"value": 5}}],
    }


def test_catalog_import_is_idempotent(db_session, tmp_path):
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps(catalog_json([rune_record()])), encoding="utf-8")
    payload = LocalJsonCatalogSource().load(path)
    dry_run = apply_catalog_import(db_session, payload, dry_run=True)
    assert dry_run.additions == ["thunder-core"]
    assert db_session.scalar(select(RuneDefinition)) is None
    first = apply_catalog_import(db_session, payload)
    assert first.additions == ["thunder-core"]
    second = apply_catalog_import(db_session, payload)
    assert second.additions == []
    assert second.changes == []
    definitions = db_session.scalars(select(RuneDefinition)).all()
    assert len(definitions) == 1
    assert definitions[0].tiers[0].effect_data_json == '{"value":5}'
    normalized = tmp_path / "normalized.json"
    assert write_catalog(db_session, normalized, payload.source) is True
    exported = json.loads(normalized.read_text(encoding="utf-8"))
    assert exported["source"]["attribution"] == "Test fixture"
    assert exported["source"]["synchronized_at"] is not None
    assert write_catalog(db_session, normalized, payload.source) is False


def test_catalog_validation_reports_duplicates(tmp_path):
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(catalog_json([rune_record(), rune_record("Other", "thunder-core")])), encoding="utf-8")
    with pytest.raises(CatalogValidationError, match="Duplicate slug"):
        LocalJsonCatalogSource().load(path)
