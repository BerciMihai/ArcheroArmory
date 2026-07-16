from sqlalchemy import select

import pytest

from app.models import AccountProfile, AccountRune, AccountRuneSlotConfig, Build, BuildRune, Hero, RuneDefinition


def test_build_creation_with_rune_association(client, db_session):
    hero = db_session.scalar(select(Hero).where(Hero.name == "Thor"))
    account = db_session.scalar(select(AccountProfile))
    definition = RuneDefinition(canonical_name="Mjolnir Echo", slug="mjolnir-echo", category="Ability")
    db_session.add(definition)
    db_session.flush()
    rune = AccountRune(account_id=account.id, rune_definition_id=definition.id, rarity="Legendary", enhancement_level=0)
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


@pytest.mark.parametrize(
    ("category", "unlocked", "game_max"),
    [
        ("Enhancement", 4, 4),
        ("Ability", 4, 4),
        ("Blessing", 2, 2),
        ("Etched", 2, 3),
    ],
)
def test_account_rune_slot_capacities_accept_limit_and_reject_one_more(
    client,
    db_session,
    category,
    unlocked,
    game_max,
):
    hero = db_session.scalar(select(Hero).where(Hero.name == "Thor"))
    account = db_session.scalar(select(AccountProfile))
    db_session.add(
        AccountRuneSlotConfig(
            account_id=account.id,
            category=category,
            unlocked_slots=unlocked,
            game_max_slots=game_max,
        )
    )
    runes = []
    for index in range(unlocked + 1):
        definition = RuneDefinition(
            canonical_name=f"{category} Capacity {index}",
            slug=f"{category.lower()}-capacity-{index}",
            category=category,
        )
        db_session.add(definition)
        db_session.flush()
        rune = AccountRune(
            account_id=account.id,
            rune_definition_id=definition.id,
            rarity="Legendary",
        )
        db_session.add(rune)
        db_session.flush()
        runes.append(rune)
    db_session.commit()

    accepted = client.post(
        "/builds",
        data={
            "name": f"{category} accepted",
            "purpose": "Capacity test",
            "hero_id": str(hero.id),
            "status": "draft",
            "rune_ids": [str(item.id) for item in runes[:unlocked]],
        },
        headers={"HX-Request": "true"},
    )
    assert accepted.status_code == 200
    rejected = client.post(
        "/builds",
        data={
            "name": f"{category} rejected",
            "purpose": "Capacity test",
            "hero_id": str(hero.id),
            "status": "draft",
            "rune_ids": [str(item.id) for item in runes],
        },
        headers={"HX-Request": "true"},
    )
    assert rejected.status_code == 422
    assert f"{unlocked + 1} selected, {unlocked} unlocked" in rejected.text


def test_current_account_capacity_is_twelve(db_session):
    account = db_session.scalar(select(AccountProfile))
    values = {"Enhancement": (4, 4), "Ability": (4, 4), "Blessing": (2, 2), "Etched": (2, 3)}
    db_session.add_all(
        [
            AccountRuneSlotConfig(
                account_id=account.id,
                category=category,
                unlocked_slots=slots[0],
                game_max_slots=slots[1],
            )
            for category, slots in values.items()
        ]
    )
    db_session.commit()
    assert sum(item.unlocked_slots for item in account.rune_slot_configurations) == 12
    assert next(item for item in account.rune_slot_configurations if item.category == "Etched").game_max_slots == 3


def test_build_compare_uses_ordinal_evolution_difference(client, db_session):
    hero = db_session.scalar(select(Hero).where(Hero.name == "Thor"))
    account = db_session.scalar(select(AccountProfile))
    definition = RuneDefinition(canonical_name="Ordinal Rune", slug="ordinal-rune", category="Ability")
    db_session.add(definition)
    db_session.flush()
    epic = AccountRune(account_id=account.id, rune_definition_id=definition.id, rarity="Epic")
    legendary = AccountRune(account_id=account.id, rune_definition_id=definition.id, rarity="Legendary")
    db_session.add_all([epic, legendary])
    db_session.flush()
    left = Build(name="Epic build", purpose="Compare", hero_id=hero.id, rune_links=[BuildRune(account_rune_id=epic.id)])
    right = Build(name="Legendary build", purpose="Compare", hero_id=hero.id, rune_links=[BuildRune(account_rune_id=legendary.id)])
    db_session.add_all([left, right])
    db_session.commit()
    response = client.get(f"/builds/compare?left={left.id}&right={right.id}")
    assert response.status_code == 200
    assert "Lv. 4 — Epic" in response.text
    assert "Lv. 7 — Legendary" in response.text
    assert "+3 evolution level(s)" in response.text
    assert "no DPS percentage" in response.text
