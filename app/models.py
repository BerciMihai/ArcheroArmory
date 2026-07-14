from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Hero(Base):
    __tablename__ = "heroes"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    level: Mapped[int] = mapped_column(Integer, default=1)
    rarity: Mapped[str] = mapped_column(String(30), default="Common")
    element: Mapped[str] = mapped_column(String(30), default="Physical")
    active: Mapped[bool] = mapped_column(Boolean, default=False)

    builds: Mapped[list[Build]] = relationship(back_populates="hero", cascade="all, delete-orphan")


class CollectionItem(Base):
    __tablename__ = "collection_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(30), index=True)
    name: Mapped[str] = mapped_column(String(100), index=True)
    rarity: Mapped[str] = mapped_column(String(30), default="Common")
    level: Mapped[int] = mapped_column(Integer, default=1)
    equipped: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class Build(Base):
    __tablename__ = "builds"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    hero_id: Mapped[int] = mapped_column(ForeignKey("heroes.id"))
    purpose: Mapped[str] = mapped_column(String(100), default="General")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )

    hero: Mapped[Hero] = relationship(back_populates="builds")
