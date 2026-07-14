from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Build, CollectionItem, Hero


def seed_database(db: Session) -> None:
    if db.scalar(select(func.count(Hero.id))) == 0:
        heroes = [
            Hero(name="Helix", level=104, rarity="Mythic+2", element="Fire", active=True),
            Hero(name="Melinda", level=96, rarity="Mythic", element="Physical"),
            Hero(name="Wukong", level=82, rarity="Ancient Legendary", element="Light"),
            Hero(name="Meowgik", level=78, rarity="Legendary", element="Spirit"),
        ]
        db.add_all(heroes)
        db.flush()
        db.add_all(
            [
                Build(name="Boss Melter", hero_id=heroes[0].id, purpose="Bosses", notes="Crit + attack speed"),
                Build(name="Expedition", hero_id=heroes[1].id, purpose="Expedition", notes="Balanced sustain"),
            ]
        )

    if db.scalar(select(func.count(CollectionItem.id))) == 0:
        data = {
            "equipment": [("Antiquated Sword", "Mythic+2", 120, True), ("Bright Robe", "Mythic", 110, True), ("Dragon Ring", "Ancient Legendary", 100, False)],
            "runes": [("Power Rune", "Epic", 12, True), ("Courage Rune", "Rare", 9, False), ("Luck Rune", "Epic", 11, True)],
            "relics": [("Holy Grail", "Legendary", 18, True), ("Ancient Coin", "Epic", 15, False)],
            "pets": [("Laser Bat", "Mythic", 105, True), ("Flaming Ghost", "Legendary", 90, False), ("Elf", "Perfect Epic", 80, False)],
        }
        for category, items in data.items():
            db.add_all(CollectionItem(category=category, name=name, rarity=rarity, level=level, equipped=equipped) for name, rarity, level, equipped in items)
    db.commit()

