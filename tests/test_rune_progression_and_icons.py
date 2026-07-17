import json
import struct

from sqlalchemy import select

from app.catalog import icons
from app.catalog.icons import icon_manifest, inspect_image
from app.evolution import STAGE_DEFINITIONS, ensure_evolution_transitions
from app.models import RuneDefinition, RuneEvolutionTransition


def synthetic_png(width: int = 16, height: int = 12) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height) + b"\x08\x06\x00\x00\x00" + b"\x00\x00\x00\x00"


def test_workshop_has_eleven_ordered_stages_and_ten_transitions(db_session):
    assert [(item["evolution_level"], item["display_name"]) for item in STAGE_DEFINITIONS] == [
        (1, "Normal"), (2, "Fine"), (3, "Rare"), (4, "Epic"), (5, "Epic +1"),
        (6, "Epic +2"), (7, "Legendary"), (8, "Legendary +1"),
        (9, "Legendary +2"), (10, "Legendary +3"), (11, "Mythic"),
    ]
    transitions = ensure_evolution_transitions(db_session)
    db_session.commit()
    assert len(transitions) == 10
    persisted = db_session.scalars(select(RuneEvolutionTransition)).all()
    assert all(item.required_copy_count == 2 for item in persisted)
    assert all(item.gold_cost is None and item.required_materials_json is None for item in persisted)
    assert all(item.to_stage.evolution_level == item.from_stage.evolution_level + 1 for item in persisted)


def test_image_content_validation_uses_signature_and_dimensions(tmp_path):
    path = tmp_path / "synthetic.png"
    path.write_bytes(synthetic_png(21, 17))
    mime, width, height, digest = inspect_image(path)
    assert (mime, width, height) == ("image/png", 21, 17)
    assert len(digest) == 64
    invalid = tmp_path / "fake.png"
    invalid.write_text("not an image", encoding="utf-8")
    try:
        inspect_image(invalid)
    except ValueError as exc:
        assert "invalid image" in str(exc)
    else:
        raise AssertionError("Invalid image accepted")


def test_icon_route_is_slug_scoped_and_uses_placeholder(client, db_session, tmp_path, monkeypatch):
    definition = RuneDefinition(canonical_name="Synthetic Rune", slug="synthetic-rune", category="Ability")
    db_session.add(definition)
    db_session.commit()
    monkeypatch.setattr(icons, "RUNTIME_ICON_DIR", tmp_path)
    placeholder = client.get("/catalog/runes/synthetic-rune/icon")
    assert placeholder.status_code == 200
    assert placeholder.headers["content-type"].startswith("image/svg+xml")
    assert "nosniff" in placeholder.headers["x-content-type-options"]
    assert client.get("/catalog/runes/not-a-definition/icon").status_code == 404
    assert client.get("/catalog/runes/%2e%2e/icon").status_code == 404

    (tmp_path / "synthetic-rune.png").write_bytes(synthetic_png())
    image = client.get("/catalog/runes/synthetic-rune/icon")
    assert image.status_code == 200
    assert image.headers["content-type"].startswith("image/png")


def test_icon_manifest_is_deterministic_and_contains_no_paths(db_session, tmp_path, monkeypatch):
    db_session.add(RuneDefinition(canonical_name="No Icon", slug="no-icon", category="Etched"))
    db_session.commit()
    monkeypatch.setattr(icons, "RUNTIME_ICON_DIR", tmp_path)
    first = icon_manifest(db_session)
    second = icon_manifest(db_session)
    assert first == second
    rendered = json.dumps(first, sort_keys=True)
    assert str(tmp_path) not in rendered
    assert "image_bytes" not in rendered
    assert first["icons"][0]["availability"] == "missing"


def test_upgrade_planner_page_is_factual(client):
    response = client.get("/rune-upgrade-planner")
    assert response.status_code == 200
    assert "does not score or recommend upgrades" in response.text
