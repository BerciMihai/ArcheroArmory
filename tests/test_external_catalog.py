from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.catalog.normalization import normalize_name
from app.catalog.service import resolve_conflict, synchronize_catalog, write_catalog
from app.catalog_sources import (
    CatalogValidationError,
    ConservativeRateLimiter,
    LocalJsonCatalogSource,
    SourceMetadata,
)
from app.models import CatalogConflict, CatalogSource, CatalogSourceRecord, RuneAlias, RuneDefinition, RuneTier


FIXTURE = Path(__file__).parent / "fixtures" / "catalog" / "sample_source.json"
MALFORMED = Path(__file__).parent / "fixtures" / "catalog" / "malformed_source.json"


def payload_for(slug: str, priority_name: str = "Fixture"):
    payload = LocalJsonCatalogSource(FIXTURE).load()
    return replace(
        payload,
        source=SourceMetadata(
            name=priority_name,
            slug=slug,
            source_type="manual_json",
            attribution=f"{priority_name} attribution",
            source_url=f"https://example.invalid/{slug}",
        ),
    )


def test_local_adapter_parser_fixture_and_normalization():
    payload = LocalJsonCatalogSource(FIXTURE).load()
    assert payload.runes[0].canonical_name == "Archer's Tempo"
    assert normalize_name(payload.runes[0].canonical_name) == "archers tempo"
    assert json.loads(payload.runes[0].tiers[0].structured_effect_json)["value"] == 12.5


def test_malformed_source_data_has_readable_errors():
    with pytest.raises(CatalogValidationError) as exc:
        LocalJsonCatalogSource(MALFORMED).load()
    assert "canonical_name is required" in str(exc.value)
    assert "category must be one of" in str(exc.value)
    assert "malformed structured_effect_json" in str(exc.value)


def test_dry_run_does_not_change_database(db_session):
    report = synchronize_catalog(db_session, payload_for("dry-source"), dry_run=True)
    assert report.additions == ["archers-tempo"]
    assert db_session.scalar(select(func.count(RuneDefinition.id))) == 0
    assert db_session.scalar(select(func.count(CatalogSource.id))) == 0


def test_apply_is_idempotent_and_records_attribution_and_hash(db_session):
    payload = payload_for("source-a", "Source A")
    first = synchronize_catalog(db_session, payload, dry_run=False)
    second = synchronize_catalog(db_session, payload, dry_run=False)
    assert first.additions == ["archers-tempo"]
    assert second.unchanged == ["archers-tempo"]
    assert db_session.scalar(select(func.count(RuneDefinition.id))) == 1
    assert db_session.scalar(select(func.count(RuneAlias.id))) == 2
    hashes = db_session.scalars(select(CatalogSourceRecord.content_hash)).all()
    assert len(hashes) == 2
    assert len(set(hashes)) == 2
    source = db_session.scalar(select(CatalogSource))
    assert source.attribution_text == "Source A attribution"


def test_two_matching_sources_corroborate_without_equating_priority_to_truth(db_session):
    synchronize_catalog(db_session, payload_for("high", "High"), dry_run=False)
    high = db_session.scalar(select(CatalogSource).where(CatalogSource.slug == "high"))
    high.priority = 1
    db_session.commit()
    synchronize_catalog(db_session, payload_for("low", "Low"), dry_run=False)
    definition = db_session.scalar(select(RuneDefinition))
    assert definition.verification_status == "corroborated"
    assert definition.canonical_name == "Archer's Tempo"


def test_disagreement_creates_conflicts_and_resolution_is_explicit(db_session):
    synchronize_catalog(db_session, payload_for("high", "High"), dry_run=False)
    high = db_session.scalar(select(CatalogSource).where(CatalogSource.slug == "high"))
    high.priority = 1
    db_session.commit()
    incoming = payload_for("low", "Low")
    changed_rune = replace(incoming.runes[0], canonical_name="Archer Tempo Revised")
    incoming = replace(incoming, runes=(changed_rune,))
    report = synchronize_catalog(db_session, incoming, dry_run=False)
    definition = db_session.scalar(select(RuneDefinition))
    assert definition.canonical_name == "Archer's Tempo"
    assert definition.verification_status == "single_source"
    assert report.conflicts
    conflict = db_session.scalar(
        select(CatalogConflict).where(CatalogConflict.field_name == "canonical_name", CatalogConflict.status == "open")
    )
    assert conflict is not None
    resolve_conflict(db_session, conflict, "accept_incoming")
    assert definition.canonical_name == "Archer Tempo Revised"
    assert conflict.status == "resolved"


def test_structured_effect_and_rarity_conflicts(db_session):
    original = payload_for("changing", "Changing")
    synchronize_catalog(db_session, original, dry_run=False)
    old_tier = original.runes[0].tiers[0]
    changed_tier = replace(old_tier, rarity="Legendary", effect_text="Different", structured_effect_json='{"value":99}')
    changed = replace(original, runes=(replace(original.runes[0], tiers=(changed_tier,)),))
    synchronize_catalog(db_session, changed, dry_run=False)
    fields = set(db_session.scalars(select(CatalogConflict.field_name)).all())
    assert {"rarity", "effect_text", "structured_effect_json"}.issubset(fields)
    assert db_session.scalar(select(func.count(RuneTier.id))) == 1


def test_missing_records_are_not_deleted(db_session):
    payload = payload_for("source-a")
    synchronize_catalog(db_session, payload, dry_run=False)
    without_tiers = replace(payload, runes=(replace(payload.runes[0], tiers=()),))
    synchronize_catalog(db_session, without_tiers, dry_run=False)
    assert db_session.scalar(select(func.count(RuneTier.id))) == 1
    old_tier_record = db_session.scalar(
        select(CatalogSourceRecord).where(CatalogSourceRecord.entity_type == "rune_tier")
    )
    assert old_tier_record.observed is False
    assert old_tier_record.no_longer_observed_at is not None


def test_alias_collision_does_not_merge_definitions(db_session):
    first = payload_for("source-a")
    synchronize_catalog(db_session, first, dry_run=False)
    second_rune = replace(
        first.runes[0],
        canonical_name="Different Rune",
        slug="different-rune",
        aliases=(replace(first.runes[0].aliases[0], alias="Tempo Rune"),),
    )
    second = replace(first, source=replace(first.source, slug="source-b"), runes=(second_rune,))
    report = synchronize_catalog(db_session, second, dry_run=False)
    assert db_session.scalar(select(func.count(RuneDefinition.id))) == 2
    assert any("already belongs" in item for item in report.conflicts)


def test_deterministic_export_has_no_database_ids(db_session, tmp_path):
    synchronize_catalog(db_session, payload_for("source-a"), dry_run=False)
    first = tmp_path / "one.json"
    second = tmp_path / "two.json"
    write_catalog(db_session, first)
    write_catalog(db_session, second)
    assert first.read_bytes() == second.read_bytes()
    exported = json.loads(first.read_text(encoding="utf-8"))
    assert exported["schema_version"] == 3
    assert "id" not in exported["runes"][0]
    assert exported["runes"][0]["slug"] == "archers-tempo"


def test_rate_limiter_waits_only_for_remaining_interval():
    moments = iter([0.0, 0.25, 1.0])
    sleeps = []
    limiter = ConservativeRateLimiter(1.0, clock=lambda: next(moments), sleeper=sleeps.append)
    assert limiter.wait() == 0
    assert limiter.wait() == 0.75
    assert sleeps == [0.75]
