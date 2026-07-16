import json
from pathlib import Path

from sqlalchemy import func, select

from app.models import CatalogSource, RuneDefinition


FIXTURE = Path(__file__).parent / "fixtures" / "catalog" / "sample_source.json"


def test_source_sync_requires_post_and_explicit_mode(client, db_session):
    source = CatalogSource(
        name="Fixture UI Source",
        slug="fixture-ui-source",
        base_url="https://example.invalid/runes",
        source_type="manual_json",
        enabled=True,
        priority=10,
        attribution_text="Synthetic fixture attribution",
        adapter_config_json=json.dumps({"path": str(FIXTURE)}),
    )
    db_session.add(source)
    db_session.commit()
    assert client.get(f"/catalog-sources/{source.id}/sync").status_code == 405
    assert client.post(f"/catalog-sources/{source.id}/sync", data={}).status_code == 422

    dry_run = client.post(
        f"/catalog-sources/{source.id}/sync",
        data={"mode": "dry-run"},
        headers={"HX-Request": "true"},
    )
    assert dry_run.status_code == 200
    assert "added 1" in dry_run.text
    assert db_session.scalar(select(func.count(RuneDefinition.id))) == 0

    applied = client.post(
        f"/catalog-sources/{source.id}/sync",
        data={"mode": "apply"},
        headers={"HX-Request": "true"},
    )
    assert applied.status_code == 200
    assert db_session.scalar(select(func.count(RuneDefinition.id))) == 1
    disabled = client.post(
        f"/catalog-sources/{source.id}/enabled",
        data={"enabled": "false"},
        headers={"HX-Request": "true"},
    )
    assert disabled.status_code == 200
    db_session.refresh(source)
    assert source.enabled is False


def test_catalog_filters_by_verification_and_source(client, db_session):
    source = CatalogSource(
        name="Filter Source",
        slug="filter-source",
        base_url="manual://fixture",
        source_type="manual_json",
        enabled=True,
        priority=100,
        attribution_text="Fixture",
        adapter_config_json=json.dumps({"path": str(FIXTURE)}),
    )
    db_session.add(source)
    db_session.commit()
    client.post(f"/catalog-sources/{source.id}/sync", data={"mode": "apply"})
    response = client.get("/rune-catalog/list?verification=single_source&source=filter-source")
    assert response.status_code == 200
    assert "Archer&#39;s Tempo" in response.text or "Archer's Tempo" in response.text
    assert "Filter Source" in response.text
