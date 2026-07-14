from sqlalchemy import select

from app.models import Rune


VALID_RUNE = {
    "name": "Thunder Core",
    "category": "Ability",
    "rarity": "Epic",
    "enhancement_level": "3",
    "quantity": "1",
    "equipped": "on",
    "equipped_slot": "Ability 1",
    "verified": "on",
}


def test_rune_creation(client, db_session):
    response = client.post("/runes", data=VALID_RUNE, headers={"HX-Request": "true"})
    assert response.status_code == 200
    rune = db_session.scalar(select(Rune).where(Rune.name == "Thunder Core"))
    assert rune is not None
    assert rune.category == "Ability"
    assert rune.enhancement_level == 3
    assert rune.equipped_slot == "Ability 1"


def test_rune_validation(client, db_session):
    response = client.post("/runes", data={**VALID_RUNE, "category": "Unknown", "quantity": "0"}, headers={"HX-Request": "true"})
    assert response.status_code == 422
    assert "Input should be" in response.text
    assert db_session.scalar(select(Rune).where(Rune.name == "Thunder Core")) is None


def test_rune_editing(client, db_session):
    rune = Rune(name="Old Name", category="Enhancement", rarity="Rare")
    db_session.add(rune)
    db_session.commit()
    response = client.put(f"/runes/{rune.id}", data={**VALID_RUNE, "name": "New Name", "category": "Enhancement", "enhancement_level": "7"}, headers={"HX-Request": "true"})
    assert response.status_code == 200
    db_session.refresh(rune)
    assert rune.name == "New Name"
    assert rune.enhancement_level == 7


def test_rune_deletion(client, db_session):
    rune = Rune(name="Temporary", category="Etched", rarity="Common")
    db_session.add(rune)
    db_session.commit()
    response = client.delete(f"/runes/{rune.id}", headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert db_session.get(Rune, rune.id) is None


def test_rune_filtering(client, db_session):
    db_session.add_all([
        Rune(name="Alpha Spark", category="Ability", rarity="Epic", equipped=True, verified=True, enhancement_level=5),
        Rune(name="Beta Ward", category="Blessing", rarity="Rare", equipped=False, verified=False),
    ])
    db_session.commit()
    response = client.get("/runes/list?category=Ability&rarity=Epic&equipped=yes&verified=yes&sort=enhancement", headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert "Alpha Spark" in response.text
    assert "Beta Ward" not in response.text
