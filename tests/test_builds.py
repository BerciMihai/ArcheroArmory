from sqlalchemy import select

from app.models import AccountProfile, AccountRune, Build, Hero, RuneDefinition


def test_build_creation_with_rune_association(client, db_session):
    hero = db_session.scalar(select(Hero).where(Hero.name == "Thor"))
    account = db_session.scalar(select(AccountProfile))
    definition = RuneDefinition(canonical_name="Mjolnir Echo", slug="mjolnir-echo", category="Ability")
    db_session.add(definition)
    db_session.flush()
    rune = AccountRune(account_id=account.id, rune_definition_id=definition.id, rarity="Legendary", enhancement_level=4)
    db_session.add(rune)
    db_session.commit()
    response = client.post(
        "/builds",
        data={
            "name": "Thor Push",
            "purpose": "Chapter progression",
            "hero_id": str(hero.id),
            "rune_ids": [str(rune.id)],
            f"rune_slot_{rune.id}": "Ability 1",
        },
        headers={"HX-Request": "true"},
    )
    assert response.status_code == 200
    build = db_session.scalars(select(Build).where(Build.name == "Thor Push")).unique().one()
    assert build.hero.name == "Thor"
    assert len(build.rune_links) == 1
    assert build.rune_links[0].account_rune.rune_definition.canonical_name == "Mjolnir Echo"
    assert build.rune_links[0].slot_label == "Ability 1"
