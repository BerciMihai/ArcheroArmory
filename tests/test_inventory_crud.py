from sqlalchemy import select

from app.models import Equipment, Hero


def test_hero_crud(client, db_session):
    created = client.post("/heroes", data={"name": "Artemis", "level": "12"}, headers={"HX-Request": "true"})
    assert created.status_code == 200
    hero = db_session.scalar(select(Hero).where(Hero.name == "Artemis"))
    assert hero.level == 12

    updated = client.put(f"/heroes/{hero.id}", data={"name": "Artemis", "stars": "2"}, headers={"HX-Request": "true"})
    assert updated.status_code == 200
    db_session.refresh(hero)
    assert hero.level is None
    assert hero.stars == 2

    deleted = client.delete(f"/heroes/{hero.id}", headers={"HX-Request": "true"})
    assert deleted.status_code == 200
    assert db_session.get(Hero, hero.id) is None


def test_equipment_crud(client, db_session):
    created = client.post(
        "/equipment",
        data={"name": "Storm Blade", "slot": "Weapon", "rarity": "Epic", "enhancement_level": "5", "verified": "on"},
        headers={"HX-Request": "true"},
    )
    assert created.status_code == 200
    item = db_session.scalar(select(Equipment).where(Equipment.name == "Storm Blade"))
    assert item.slot == "Weapon"
    assert item.verified is True

    updated = client.put(
        f"/equipment/{item.id}",
        data={"name": "Storm Blade", "slot": "Main hand", "rarity": "Epic", "enhancement_level": "6"},
        headers={"HX-Request": "true"},
    )
    assert updated.status_code == 200
    db_session.refresh(item)
    assert item.slot == "Main hand"
    assert item.enhancement_level == 6

    deleted = client.delete(f"/equipment/{item.id}", headers={"HX-Request": "true"})
    assert deleted.status_code == 200
    assert db_session.get(Equipment, item.id) is None
