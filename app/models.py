from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


RUNE_CATEGORIES = ("Enhancement", "Ability", "Blessing", "Etched")


def utc_now() -> datetime:
    """Return a SQLite-friendly UTC timestamp."""
    return datetime.now(UTC).replace(tzinfo=None)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now, nullable=False)


class AccountProfile(TimestampMixin, Base):
    __tablename__ = "account_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(String(100))
    power: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_goal: Mapped[str | None] = mapped_column(String(200), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Hero(TimestampMixin, Base):
    __tablename__ = "heroes"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rarity: Mapped[str | None] = mapped_column(String(50), nullable=True)
    stars: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    builds: Mapped[list[Build]] = relationship(back_populates="hero")


class Rune(TimestampMixin, Base):
    __tablename__ = "runes"
    __table_args__ = (
        CheckConstraint(
            "category IN ('Enhancement', 'Ability', 'Blessing', 'Etched')",
            name="ck_runes_category",
        ),
        UniqueConstraint("category", "name", name="uq_runes_category_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    category: Mapped[str] = mapped_column(String(30), index=True)
    rarity: Mapped[str] = mapped_column(String(50), index=True)
    enhancement_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    equipped: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    equipped_slot: Mapped[str | None] = mapped_column(String(80), nullable=True)
    effect_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    build_links: Mapped[list[BuildRune]] = relationship(back_populates="rune", cascade="all, delete-orphan")


class Equipment(TimestampMixin, Base):
    __tablename__ = "equipment"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    slot: Mapped[str] = mapped_column(String(80), index=True)
    set_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    rarity: Mapped[str] = mapped_column(String(50), index=True)
    enhancement_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    item_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    equipped: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    build_links: Mapped[list[BuildEquipment]] = relationship(back_populates="equipment", cascade="all, delete-orphan")


class Relic(TimestampMixin, Base):
    __tablename__ = "relics"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    rarity: Mapped[str | None] = mapped_column(String(50), nullable=True)
    level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    equipped: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    effect_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    build_links: Mapped[list[BuildRelic]] = relationship(back_populates="relic", cascade="all, delete-orphan")


class Pet(TimestampMixin, Base):
    __tablename__ = "pets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    species: Mapped[str | None] = mapped_column(String(80), nullable=True)
    rarity: Mapped[str | None] = mapped_column(String(50), nullable=True)
    level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    equipped: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    effect_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    build_links: Mapped[list[BuildPet]] = relationship(back_populates="pet", cascade="all, delete-orphan")


class Build(TimestampMixin, Base):
    __tablename__ = "builds"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    purpose: Mapped[str] = mapped_column(String(100))
    hero_id: Mapped[int] = mapped_column(ForeignKey("heroes.id", ondelete="RESTRICT"), index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    hero: Mapped[Hero] = relationship(back_populates="builds")
    rune_links: Mapped[list[BuildRune]] = relationship(back_populates="build", cascade="all, delete-orphan")
    equipment_links: Mapped[list[BuildEquipment]] = relationship(back_populates="build", cascade="all, delete-orphan")
    relic_links: Mapped[list[BuildRelic]] = relationship(back_populates="build", cascade="all, delete-orphan")
    pet_links: Mapped[list[BuildPet]] = relationship(back_populates="build", cascade="all, delete-orphan")


class BuildRune(Base):
    __tablename__ = "build_runes"

    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"), primary_key=True)
    rune_id: Mapped[int] = mapped_column(ForeignKey("runes.id", ondelete="CASCADE"), primary_key=True)
    slot_label: Mapped[str | None] = mapped_column(String(80), nullable=True)

    build: Mapped[Build] = relationship(back_populates="rune_links")
    rune: Mapped[Rune] = relationship(back_populates="build_links")


class BuildEquipment(Base):
    __tablename__ = "build_equipment"

    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"), primary_key=True)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id", ondelete="CASCADE"), primary_key=True)
    slot_label: Mapped[str | None] = mapped_column(String(80), nullable=True)

    build: Mapped[Build] = relationship(back_populates="equipment_links")
    equipment: Mapped[Equipment] = relationship(back_populates="build_links")


class BuildRelic(Base):
    __tablename__ = "build_relics"

    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"), primary_key=True)
    relic_id: Mapped[int] = mapped_column(ForeignKey("relics.id", ondelete="CASCADE"), primary_key=True)
    slot_label: Mapped[str | None] = mapped_column(String(80), nullable=True)

    build: Mapped[Build] = relationship(back_populates="relic_links")
    relic: Mapped[Relic] = relationship(back_populates="build_links")


class BuildPet(Base):
    __tablename__ = "build_pets"

    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"), primary_key=True)
    pet_id: Mapped[int] = mapped_column(ForeignKey("pets.id", ondelete="CASCADE"), primary_key=True)
    slot_label: Mapped[str | None] = mapped_column(String(80), nullable=True)

    build: Mapped[Build] = relationship(back_populates="pet_links")
    pet: Mapped[Pet] = relationship(back_populates="build_links")
