import json

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Build, BuildRune, Hero, Rune
from app.snapshot import create_snapshot, import_snapshot, load_snapshot, write_snapshot


def test_snapshot_export_import_round_trip(db_session, tmp_path):
    thor = db_session.scalar(select(Hero).where(Hero.name == "Thor"))
    rune = Rune(name="Storm Mark", category="Etched", rarity="Epic", enhancement_level=2, verified=True)
    db_session.add(rune)
    db_session.flush()
    db_session.add(Build(name="Storm", purpose="Testing", hero_id=thor.id, rune_links=[BuildRune(rune_id=rune.id, slot_label="Etched 1")]))
    db_session.commit()
    path = tmp_path / "snapshot.json"
    assert write_snapshot(db_session, path) is True
    assert write_snapshot(db_session, path) is False
    payload = load_snapshot(path)

    target_engine = create_engine(f"sqlite:///{tmp_path / 'import.db'}")
    Base.metadata.create_all(target_engine)
    with Session(target_engine) as target:
        counts = import_snapshot(target, payload)
        assert counts["builds"] == 1
        assert create_snapshot(target) == payload
    target_engine.dispose()


def test_snapshot_import_dry_run_does_not_write(db_session, tmp_path):
    payload = create_snapshot(db_session)
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    before = db_session.scalar(select(Hero).where(Hero.name == "Thor"))
    counts = import_snapshot(db_session, load_snapshot(path), dry_run=True)
    assert counts["heroes"] == 1
    assert db_session.get(Hero, before.id) is before
