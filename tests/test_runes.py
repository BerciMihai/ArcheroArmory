from sqlalchemy import select

from app.models import AccountProfile, AccountRune, RuneDefinition, RuneTier


def catalog_rune(db_session, name="Thunder Core", slug="thunder-core", category="Ability"):
    definition = RuneDefinition(canonical_name=name, slug=slug, category=category, active=True)
    definition.tiers = [RuneTier(rarity="Epic", effect_text="Test effect")]
    db_session.add(definition)
    db_session.commit()
    return definition


def test_add_catalog_rune_to_inventory(client, db_session):
    definition = catalog_rune(db_session)
    response = client.post(
        f"/rune-catalog/{definition.id}/add",
        data={"rarity": "Epic", "enhancement_level": "3", "quantity": "2", "equipped": "on", "equipped_slot": "Ability 1"},
        headers={"HX-Request": "true"},
    )
    assert response.status_code == 200
    rune = db_session.scalar(select(AccountRune).where(AccountRune.rune_definition_id == definition.id))
    assert rune.quantity == 2
    assert rune.enhancement_level == 3
    assert rune.equipped_slot == "Ability 1"


def test_duplicate_inventory_prevention(client, db_session):
    definition = catalog_rune(db_session)
    data = {"rarity": "Epic", "enhancement_level": "3", "quantity": "1"}
    assert client.post(f"/rune-catalog/{definition.id}/add", data=data).status_code == 200
    duplicate = client.post(f"/rune-catalog/{definition.id}/add", data=data, headers={"HX-Request": "true"})
    assert duplicate.status_code == 422
    assert db_session.scalars(select(AccountRune)).all().__len__() == 1


def test_inventory_rune_validation_and_editing(client, db_session):
    definition = catalog_rune(db_session)
    account = db_session.scalar(select(AccountProfile))
    rune = AccountRune(account_id=account.id, rune_definition_id=definition.id, rarity="Epic")
    db_session.add(rune)
    db_session.commit()
    invalid = client.put(
        f"/runes/{rune.id}",
        data={"rune_definition_id": definition.id, "rarity": "", "enhancement_level": "-1", "quantity": "0"},
        headers={"HX-Request": "true"},
    )
    assert invalid.status_code == 422
    response = client.put(
        f"/runes/{rune.id}",
        data={"rune_definition_id": definition.id, "rarity": "Epic", "enhancement_level": "7", "quantity": "2", "verified": "on"},
        headers={"HX-Request": "true"},
    )
    assert response.status_code == 200
    db_session.refresh(rune)
    assert rune.enhancement_level == 7
    assert rune.verified is True


def test_inventory_rune_deletion(client, db_session):
    definition = catalog_rune(db_session)
    account = db_session.scalar(select(AccountProfile))
    rune = AccountRune(account_id=account.id, rune_definition_id=definition.id, rarity="Epic")
    db_session.add(rune)
    db_session.commit()
    assert client.delete(f"/runes/{rune.id}", headers={"HX-Request": "true"}).status_code == 200
    assert db_session.get(AccountRune, rune.id) is None
    assert db_session.get(RuneDefinition, definition.id) is not None


def test_inventory_rune_filtering(client, db_session):
    account = db_session.scalar(select(AccountProfile))
    ability = catalog_rune(db_session)
    blessing = catalog_rune(db_session, "Beta Ward", "beta-ward", "Blessing")
    db_session.add_all([
        AccountRune(account_id=account.id, rune_definition_id=ability.id, rarity="Epic", equipped=True, verified=True, enhancement_level=5),
        AccountRune(account_id=account.id, rune_definition_id=blessing.id, rarity="Rare", equipped=False, verified=False),
    ])
    db_session.commit()
    response = client.get("/runes/list?category=Ability&rarity=Epic&equipped=yes&verified=yes&sort=enhancement", headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert "Thunder Core" in response.text
    assert "Beta Ward" not in response.text
