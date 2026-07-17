from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    select,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


RUNE_CATEGORIES = ("Enhancement", "Ability", "Blessing", "Etched")
CATALOG_VERIFICATION_STATUSES = ("unverified", "single_source", "corroborated", "in_game_verified")
CATALOG_SOURCE_TYPES = ("official", "fan_database", "wiki", "community", "manual_json")
CATALOG_CONFLICT_STATUSES = ("open", "resolved", "ignored")
CATALOG_CONFLICT_RESOLUTIONS = (
    "keep_existing",
    "accept_incoming",
    "store_as_alias",
    "manually_edited",
    "deferred",
)
BUILD_STATUSES = ("draft", "validated")
BUILD_CONFIDENCE_LEVELS = ("low", "medium", "high")
ENCHANTMENT_INVENTORY_STATUSES = (
    "unknown",
    "partially_recorded",
    "complete",
    "confirmed_none",
    "not_applicable",
)
ENCHANTMENT_VERIFICATION_SOURCES = (
    "user_confirmed",
    "screenshot_confirmed",
    "video_confirmed",
    "manual_entry",
    "imported_manifest",
)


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

    account_runes: Mapped[list[AccountRune]] = relationship(back_populates="account")
    rune_slot_configurations: Mapped[list[AccountRuneSlotConfig]] = relationship(
        back_populates="account", cascade="all, delete-orphan"
    )
    import_sessions: Mapped[list[ImportSession]] = relationship(back_populates="account")


class AccountRuneSlotConfig(TimestampMixin, Base):
    __tablename__ = "account_rune_slot_configurations"
    __table_args__ = (
        CheckConstraint(
            "category IN ('Enhancement', 'Ability', 'Blessing', 'Etched')",
            name="ck_account_rune_slot_configurations_category",
        ),
        CheckConstraint("unlocked_slots >= 0", name="ck_account_rune_slot_configurations_unlocked_nonnegative"),
        CheckConstraint("game_max_slots >= unlocked_slots", name="ck_account_rune_slot_configurations_max_gte_unlocked"),
        UniqueConstraint("account_id", "category", name="uq_account_rune_slot_configurations_account_category"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("account_profiles.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(30), index=True)
    unlocked_slots: Mapped[int] = mapped_column(Integer, nullable=False)
    game_max_slots: Mapped[int] = mapped_column(Integer, nullable=False)
    unlock_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    unlock_requirements_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    account: Mapped[AccountProfile] = relationship(back_populates="rune_slot_configurations")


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


class RuneDefinition(TimestampMixin, Base):
    __tablename__ = "rune_definitions"
    __table_args__ = (
        CheckConstraint(
            "category IN ('Enhancement', 'Ability', 'Blessing', 'Etched')",
            name="ck_rune_definitions_category",
        ),
        CheckConstraint(
            "verification_status IN ('unverified', 'single_source', 'corroborated', 'in_game_verified')",
            name="ck_rune_definitions_verification_status",
        ),
        UniqueConstraint("category", "canonical_name", name="uq_rune_definitions_category_name"),
        UniqueConstraint("slug", name="uq_rune_definitions_slug"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    canonical_name: Mapped[str] = mapped_column(String(120), index=True)
    slug: Mapped[str] = mapped_column(String(160), index=True)
    category: Mapped[str] = mapped_column(String(30), index=True)
    concise_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    icon_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    introduced_in_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    deprecated_in_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(30), default="unverified", nullable=False, index=True)
    effect_data_status: Mapped[str] = mapped_column(String(40), default="pending_detailed_import", nullable=False, index=True)

    tiers: Mapped[list[RuneTier]] = relationship(back_populates="rune_definition", cascade="all, delete-orphan")
    enchantments: Mapped[list[RuneEnchantment]] = relationship(
        back_populates="rune_definition", cascade="all, delete-orphan"
    )
    icon_metadata: Mapped[RuneIconMetadata | None] = relationship(
        back_populates="rune_definition", cascade="all, delete-orphan", uselist=False
    )
    aliases: Mapped[list[RuneAlias]] = relationship(back_populates="rune_definition", cascade="all, delete-orphan")
    source_records: Mapped[list[CatalogSourceRecord]] = relationship(back_populates="rune_definition")
    conflicts: Mapped[list[CatalogConflict]] = relationship(back_populates="rune_definition")
    account_runes: Mapped[list[AccountRune]] = relationship(back_populates="rune_definition")
    import_candidates: Mapped[list[ImportCandidate]] = relationship(back_populates="rune_definition")


class RuneEvolutionStage(TimestampMixin, Base):
    __tablename__ = "rune_evolution_stages"
    __table_args__ = (
        CheckConstraint("evolution_level > 0", name="ck_rune_evolution_stages_level_positive"),
        CheckConstraint("plus_rank IS NULL OR plus_rank >= 0", name="ck_rune_evolution_stages_plus_rank_nonnegative"),
        UniqueConstraint("evolution_level", name="uq_rune_evolution_stages_level"),
        UniqueConstraint("stage_key", name="uq_rune_evolution_stages_key"),
        UniqueConstraint("sort_order", name="uq_rune_evolution_stages_sort_order"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    evolution_level: Mapped[int] = mapped_column(Integer, index=True)
    stage_key: Mapped[str] = mapped_column(String(80), index=True)
    display_name: Mapped[str] = mapped_column(String(80))
    rarity_family: Mapped[str] = mapped_column(String(50), index=True)
    plus_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, index=True)
    upgrade_cost_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    upgrade_requirements_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_revision: Mapped[str] = mapped_column(String(100))
    verification_status: Mapped[str] = mapped_column(String(30), default="single_source", nullable=False)

    rune_tiers: Mapped[list[RuneTier]] = relationship(back_populates="evolution_stage")
    account_runes: Mapped[list[AccountRune]] = relationship(back_populates="evolution_stage")
    outgoing_transitions: Mapped[list[RuneEvolutionTransition]] = relationship(
        foreign_keys="RuneEvolutionTransition.from_stage_id", back_populates="from_stage"
    )
    incoming_transitions: Mapped[list[RuneEvolutionTransition]] = relationship(
        foreign_keys="RuneEvolutionTransition.to_stage_id", back_populates="to_stage"
    )
    base_stats: Mapped[list[RuneBaseStat]] = relationship(back_populates="evolution_stage")


class RuneEvolutionTransition(TimestampMixin, Base):
    __tablename__ = "rune_evolution_transitions"
    __table_args__ = (
        UniqueConstraint("from_stage_id", "to_stage_id", name="uq_rune_evolution_transitions_pair"),
        CheckConstraint("required_copy_count IS NULL OR required_copy_count >= 0", name="ck_rune_evolution_transitions_copy_count"),
        CheckConstraint("gold_cost IS NULL OR gold_cost >= 0", name="ck_rune_evolution_transitions_gold_cost"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    from_stage_id: Mapped[int] = mapped_column(ForeignKey("rune_evolution_stages.id", ondelete="CASCADE"), index=True)
    to_stage_id: Mapped[int] = mapped_column(ForeignKey("rune_evolution_stages.id", ondelete="CASCADE"), index=True)
    required_copy_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    required_materials_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    gold_cost: Mapped[int | None] = mapped_column(Integer, nullable=True)
    other_costs_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    requirements_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_section: Mapped[str] = mapped_column(String(160), nullable=False)
    source_revision: Mapped[str] = mapped_column(String(100), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="single_source")

    from_stage: Mapped[RuneEvolutionStage] = relationship(foreign_keys=[from_stage_id], back_populates="outgoing_transitions")
    to_stage: Mapped[RuneEvolutionStage] = relationship(foreign_keys=[to_stage_id], back_populates="incoming_transitions")


class RuneTier(TimestampMixin, Base):
    __tablename__ = "rune_tiers"
    __table_args__ = (
        UniqueConstraint("rune_definition_id", "evolution_stage_id", name="uq_rune_tiers_definition_evolution_stage"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rune_definition_id: Mapped[int] = mapped_column(ForeignKey("rune_definitions.id", ondelete="CASCADE"), index=True)
    evolution_stage_id: Mapped[int] = mapped_column(
        ForeignKey("rune_evolution_stages.id", ondelete="RESTRICT"), index=True
    )
    # Deprecated compatibility label; derived from evolution_stage.
    rarity: Mapped[str] = mapped_column(String(50))
    effect_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    structured_effect_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_effect_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_section: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source_cell_id: Mapped[str | None] = mapped_column(String(240), nullable=True, index=True)
    source_revision: Mapped[str | None] = mapped_column(String(100), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="single_source")
    parsing_confidence: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    effect_semantics: Mapped[str] = mapped_column(String(30), nullable=False, default="ambiguous")

    rune_definition: Mapped[RuneDefinition] = relationship(back_populates="tiers")
    evolution_stage: Mapped[RuneEvolutionStage] = relationship(back_populates="rune_tiers")
    source_records: Mapped[list[CatalogSourceRecord]] = relationship(back_populates="rune_tier")
    conflicts: Mapped[list[CatalogConflict]] = relationship(back_populates="rune_tier")


class RuneAlias(TimestampMixin, Base):
    __tablename__ = "rune_aliases"
    __table_args__ = (
        UniqueConstraint("rune_definition_id", "normalized_alias", name="uq_rune_aliases_definition_normalized"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rune_definition_id: Mapped[int] = mapped_column(ForeignKey("rune_definitions.id", ondelete="CASCADE"), index=True)
    alias: Mapped[str] = mapped_column(String(160))
    normalized_alias: Mapped[str] = mapped_column(String(160), index=True)
    alias_type: Mapped[str] = mapped_column(String(30), default="spelling_variant", nullable=False)
    language: Mapped[str | None] = mapped_column(String(20), nullable=True)

    rune_definition: Mapped[RuneDefinition] = relationship(back_populates="aliases")


class RuneBaseStat(TimestampMixin, Base):
    __tablename__ = "rune_base_stats"
    __table_args__ = (
        CheckConstraint(
            "category IN ('Enhancement', 'Ability', 'Blessing', 'Etched')",
            name="ck_rune_base_stats_category",
        ),
        UniqueConstraint("category", "evolution_stage_id", "stat_key", name="uq_rune_base_stats_stage_identity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(30), index=True)
    evolution_stage_id: Mapped[int] = mapped_column(
        ForeignKey("rune_evolution_stages.id", ondelete="RESTRICT"), index=True
    )
    stat_key: Mapped[str] = mapped_column(String(100))
    display_name: Mapped[str] = mapped_column(String(100))
    # Deprecated compatibility labels; derived from the canonical stage/stat fields.
    rarity: Mapped[str] = mapped_column(String(50), index=True)
    stat_name: Mapped[str] = mapped_column(String(100))
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source_value_text: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_section: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source_revision: Mapped[str | None] = mapped_column(String(100), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(30), nullable=False, default="single_source")
    source_record_id: Mapped[int | None] = mapped_column(
        ForeignKey("catalog_source_records.id", ondelete="SET NULL"), nullable=True, index=True
    )

    source_record: Mapped[CatalogSourceRecord | None] = relationship(foreign_keys=[source_record_id])
    evolution_stage: Mapped[RuneEvolutionStage] = relationship(back_populates="base_stats")


class RuneEnchantment(TimestampMixin, Base):
    __tablename__ = "rune_enchantments"
    __table_args__ = (
        CheckConstraint(
            "category IN ('Enhancement', 'Ability', 'Blessing', 'Etched')",
            name="ck_rune_enchantments_category",
        ),
        UniqueConstraint("source_cell_id", name="uq_rune_enchantments_source_cell"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    rune_definition_id: Mapped[int | None] = mapped_column(
        ForeignKey("rune_definitions.id", ondelete="CASCADE"), nullable=True, index=True
    )
    category: Mapped[str] = mapped_column(String(30), index=True)
    tier_label: Mapped[str] = mapped_column(String(50), index=True)
    effect_text: Mapped[str] = mapped_column(Text)
    structured_effect_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_record_id: Mapped[int | None] = mapped_column(
        ForeignKey("catalog_source_records.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_name: Mapped[str] = mapped_column(String(160))
    source_cell_id: Mapped[str] = mapped_column(String(240))

    rune_definition: Mapped[RuneDefinition | None] = relationship(back_populates="enchantments")
    source_record: Mapped[CatalogSourceRecord | None] = relationship(foreign_keys=[source_record_id])
    account_links: Mapped[list[AccountRuneEnchantment]] = relationship(
        back_populates="rune_enchantment", cascade="all, delete-orphan"
    )


class RuneIconMetadata(TimestampMixin, Base):
    __tablename__ = "rune_icon_metadata"
    __table_args__ = (UniqueConstraint("rune_definition_id", name="uq_rune_icon_metadata_definition"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    rune_definition_id: Mapped[int] = mapped_column(
        ForeignKey("rune_definitions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    relative_filename: Mapped[str | None] = mapped_column(String(300), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    perceptual_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    archive_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    source_page_reference: Mapped[str] = mapped_column(String(300), nullable=False)

    rune_definition: Mapped[RuneDefinition] = relationship(back_populates="icon_metadata")


class CatalogSource(TimestampMixin, Base):
    __tablename__ = "catalog_sources"
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('official', 'fan_database', 'wiki', 'community', 'manual_json')",
            name="ck_catalog_sources_type",
        ),
        UniqueConstraint("slug", name="uq_catalog_sources_slug"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(140), index=True)
    base_url: Mapped[str] = mapped_column(String(500))
    source_type: Mapped[str] = mapped_column(String(30), index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=100, nullable=False)
    attribution_text: Mapped[str] = mapped_column(String(500))
    terms_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    robots_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_successful_sync_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    adapter_config_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    records: Mapped[list[CatalogSourceRecord]] = relationship(back_populates="catalog_source", cascade="all, delete-orphan")


class CatalogSourceRecord(TimestampMixin, Base):
    __tablename__ = "catalog_source_records"
    __table_args__ = (
        UniqueConstraint("catalog_source_id", "entity_type", "content_hash", name="uq_catalog_source_records_content"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    catalog_source_id: Mapped[int] = mapped_column(ForeignKey("catalog_sources.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[str | None] = mapped_column(String(200), nullable=True)
    entity_type: Mapped[str] = mapped_column(String(30), index=True)
    rune_definition_id: Mapped[int | None] = mapped_column(ForeignKey("rune_definitions.id", ondelete="SET NULL"), nullable=True, index=True)
    rune_tier_id: Mapped[int | None] = mapped_column(ForeignKey("rune_tiers.id", ondelete="SET NULL"), nullable=True, index=True)
    source_url: Mapped[str] = mapped_column(String(1000))
    source_name: Mapped[str] = mapped_column(String(200))
    source_category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    source_rarity: Mapped[str | None] = mapped_column(String(80), nullable=True)
    source_effect_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_revision: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    source_last_edited: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    normalized_payload_json: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    observed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    no_longer_observed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    catalog_source: Mapped[CatalogSource] = relationship(back_populates="records")
    rune_definition: Mapped[RuneDefinition | None] = relationship(back_populates="source_records")
    rune_tier: Mapped[RuneTier | None] = relationship(back_populates="source_records")
    incoming_conflicts: Mapped[list[CatalogConflict]] = relationship(
        back_populates="incoming_source_record",
        foreign_keys="CatalogConflict.incoming_source_record_id",
    )


class CatalogConflict(Base):
    __tablename__ = "catalog_conflicts"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'resolved', 'ignored')", name="ck_catalog_conflicts_status"),
        CheckConstraint(
            "resolution IS NULL OR resolution IN ('keep_existing', 'accept_incoming', 'store_as_alias', 'manually_edited', 'deferred')",
            name="ck_catalog_conflicts_resolution",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(30), index=True)
    rune_definition_id: Mapped[int | None] = mapped_column(ForeignKey("rune_definitions.id", ondelete="SET NULL"), nullable=True, index=True)
    rune_tier_id: Mapped[int | None] = mapped_column(ForeignKey("rune_tiers.id", ondelete="SET NULL"), nullable=True, index=True)
    field_name: Mapped[str] = mapped_column(String(80), index=True)
    existing_value_json: Mapped[str] = mapped_column(Text)
    incoming_value_json: Mapped[str] = mapped_column(Text)
    existing_source_record_id: Mapped[int | None] = mapped_column(ForeignKey("catalog_source_records.id", ondelete="SET NULL"), nullable=True)
    incoming_source_record_id: Mapped[int] = mapped_column(ForeignKey("catalog_source_records.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False, index=True)
    resolution: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    rune_definition: Mapped[RuneDefinition | None] = relationship(back_populates="conflicts")
    rune_tier: Mapped[RuneTier | None] = relationship(back_populates="conflicts")
    incoming_source_record: Mapped[CatalogSourceRecord] = relationship(
        back_populates="incoming_conflicts",
        foreign_keys=[incoming_source_record_id],
    )
    existing_source_record: Mapped[CatalogSourceRecord | None] = relationship(foreign_keys=[existing_source_record_id])


class AccountRune(TimestampMixin, Base):
    __tablename__ = "account_runes"
    __table_args__ = (
        CheckConstraint(
            "enchantment_inventory_status IN ('unknown', 'partially_recorded', 'complete', 'confirmed_none', 'not_applicable')",
            name="ck_account_runes_enchantment_inventory_status",
        ),
        CheckConstraint(
            "enchantment_inventory_verification_source IS NULL OR "
            "enchantment_inventory_verification_source IN ('user_confirmed', 'screenshot_confirmed', "
            "'video_confirmed', 'manual_entry', 'imported_manifest')",
            name="ck_account_runes_enchantment_inventory_verification_source",
        ),
        UniqueConstraint(
            "account_id",
            "rune_definition_id",
            "evolution_stage_id",
            name="uq_account_runes_evolution_identity",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("account_profiles.id", ondelete="CASCADE"), index=True)
    rune_definition_id: Mapped[int] = mapped_column(ForeignKey("rune_definitions.id", ondelete="RESTRICT"), index=True)
    evolution_stage_id: Mapped[int] = mapped_column(
        ForeignKey("rune_evolution_stages.id", ondelete="RESTRICT"), index=True
    )
    # Deprecated compatibility columns; always derived from evolution_stage.
    rarity: Mapped[str] = mapped_column(String(50), index=True)
    enhancement_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    equipped: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    equipped_slot: Mapped[str | None] = mapped_column(String(80), nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    detection_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    enchantment_inventory_status: Mapped[str] = mapped_column(
        String(30), default="unknown", nullable=False, index=True
    )
    enchantment_inventory_verification_source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    enchantment_inventory_source_capture_reference: Mapped[str | None] = mapped_column(String(160), nullable=True)
    enchantment_inventory_observed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    account: Mapped[AccountProfile] = relationship(back_populates="account_runes")
    rune_definition: Mapped[RuneDefinition] = relationship(back_populates="account_runes")
    evolution_stage: Mapped[RuneEvolutionStage] = relationship(back_populates="account_runes")
    build_links: Mapped[list[BuildRune]] = relationship(back_populates="account_rune", cascade="all, delete-orphan")
    enchantment_links: Mapped[list[AccountRuneEnchantment]] = relationship(
        back_populates="account_rune", cascade="all, delete-orphan"
    )


class AccountRuneEnchantment(TimestampMixin, Base):
    __tablename__ = "account_rune_enchantments"
    __table_args__ = (
        CheckConstraint("slot_index IS NULL OR slot_index > 0", name="ck_account_rune_enchantments_slot_positive"),
        CheckConstraint(
            "verification_source IN ('user_confirmed', 'screenshot_confirmed', 'video_confirmed', "
            "'manual_entry', 'imported_manifest')",
            name="ck_account_rune_enchantments_verification_source",
        ),
        UniqueConstraint(
            "account_rune_id", "rune_enchantment_id", name="uq_account_rune_enchantments_identity"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_rune_id: Mapped[int] = mapped_column(
        ForeignKey("account_runes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rune_enchantment_id: Mapped[int] = mapped_column(
        ForeignKey("rune_enchantments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slot_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verification_source: Mapped[str] = mapped_column(String(30), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_capture_reference: Mapped[str | None] = mapped_column(String(160), nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    observed_effect_text: Mapped[str] = mapped_column(Text, nullable=False)

    account_rune: Mapped[AccountRune] = relationship(back_populates="enchantment_links")
    rune_enchantment: Mapped[RuneEnchantment] = relationship(back_populates="account_links")


@event.listens_for(AccountRuneEnchantment, "before_insert")
@event.listens_for(AccountRuneEnchantment, "before_update")
def _validate_account_rune_enchantment(_mapper, connection, target: AccountRuneEnchantment) -> None:
    if not target.observed_effect_text:
        target.observed_effect_text = connection.scalar(
            select(RuneEnchantment.effect_text).where(RuneEnchantment.id == target.rune_enchantment_id)
        )
    account_definition_id = connection.scalar(
        select(AccountRune.rune_definition_id).where(AccountRune.id == target.account_rune_id)
    )
    enchantment = connection.execute(
        select(RuneEnchantment.rune_definition_id, RuneEnchantment.category).where(
            RuneEnchantment.id == target.rune_enchantment_id
        )
    ).one_or_none()
    account_category = connection.scalar(
        select(RuneDefinition.category)
        .join(AccountRune, AccountRune.rune_definition_id == RuneDefinition.id)
        .where(AccountRune.id == target.account_rune_id)
    )
    if (
        account_definition_id is None
        or enchantment is None
        or not (
            enchantment.rune_definition_id == account_definition_id
            or (enchantment.rune_definition_id is None and enchantment.category == account_category)
        )
    ):
        raise ValueError("The enchantment must belong to the account rune or its category")


def _legacy_display(rarity: str, enhancement_level: int) -> str:
    return f"{rarity.strip()} +{enhancement_level}" if enhancement_level else rarity.strip()


@event.listens_for(AccountRune, "before_insert")
def _derive_account_rune_stage(_mapper, connection, target: AccountRune) -> None:
    """Temporary write compatibility for callers that still submit legacy fields."""
    if target.evolution_stage_id is not None:
        return
    stage_id = connection.scalar(
        select(RuneEvolutionStage.id).where(
            RuneEvolutionStage.display_name == _legacy_display(target.rarity, target.enhancement_level or 0)
        )
    )
    if stage_id is None:
        raise ValueError(
            f"Invalid legacy rune progression: {target.rarity} +{target.enhancement_level or 0}"
        )
    target.evolution_stage_id = stage_id


@event.listens_for(RuneTier, "before_insert")
def _derive_rune_tier_stage(_mapper, connection, target: RuneTier) -> None:
    if target.evolution_stage_id is not None:
        return
    stage_id = connection.scalar(
        select(RuneEvolutionStage.id).where(RuneEvolutionStage.display_name == target.rarity.strip())
    )
    if stage_id is None:
        raise ValueError(f"Invalid RuneTier evolution stage: {target.rarity}")
    target.evolution_stage_id = stage_id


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
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'validated')", name="ck_builds_status"),
        CheckConstraint(
            "confidence IS NULL OR confidence IN ('low', 'medium', 'high')",
            name="ck_builds_confidence",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    purpose: Mapped[str] = mapped_column(String(100))
    hero_id: Mapped[int] = mapped_column(ForeignKey("heroes.id", ondelete="RESTRICT"), index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", nullable=False, index=True)
    confidence: Mapped[str | None] = mapped_column(String(20), nullable=True)

    hero: Mapped[Hero] = relationship(back_populates="builds")
    rune_links: Mapped[list[BuildRune]] = relationship(back_populates="build", cascade="all, delete-orphan")
    equipment_links: Mapped[list[BuildEquipment]] = relationship(back_populates="build", cascade="all, delete-orphan")
    relic_links: Mapped[list[BuildRelic]] = relationship(back_populates="build", cascade="all, delete-orphan")
    pet_links: Mapped[list[BuildPet]] = relationship(back_populates="build", cascade="all, delete-orphan")
    unknown_rune_slots: Mapped[list[BuildUnknownRuneSlot]] = relationship(
        back_populates="build", cascade="all, delete-orphan"
    )


class BuildRune(Base):
    __tablename__ = "build_runes"

    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"), primary_key=True)
    account_rune_id: Mapped[int] = mapped_column(ForeignKey("account_runes.id", ondelete="CASCADE"), primary_key=True)
    slot_label: Mapped[str | None] = mapped_column(String(80), nullable=True)

    build: Mapped[Build] = relationship(back_populates="rune_links")
    account_rune: Mapped[AccountRune] = relationship(back_populates="build_links")


class BuildUnknownRuneSlot(TimestampMixin, Base):
    __tablename__ = "build_unknown_rune_slots"
    __table_args__ = (
        CheckConstraint(
            "category IN ('Enhancement', 'Ability', 'Blessing', 'Etched')",
            name="ck_build_unknown_rune_slots_category",
        ),
        CheckConstraint("slot_index > 0", name="ck_build_unknown_rune_slots_index_positive"),
        UniqueConstraint("build_id", "category", "slot_index", name="uq_build_unknown_rune_slots_identity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(30), index=True)
    slot_index: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    build: Mapped[Build] = relationship(back_populates="unknown_rune_slots")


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


class ImportSession(TimestampMixin, Base):
    __tablename__ = "import_sessions"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'accepted', 'rejected', 'ambiguous')", name="ck_import_sessions_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("account_profiles.id", ondelete="CASCADE"), index=True)
    input_type: Mapped[str] = mapped_column(String(50))
    original_filename: Mapped[str] = mapped_column(String(255))
    file_hash: Mapped[str] = mapped_column(String(128), index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    account: Mapped[AccountProfile] = relationship(back_populates="import_sessions")
    candidates: Mapped[list[ImportCandidate]] = relationship(back_populates="import_session", cascade="all, delete-orphan")


class ImportCandidate(TimestampMixin, Base):
    __tablename__ = "import_candidates"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'accepted', 'rejected', 'ambiguous')", name="ck_import_candidates_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    import_session_id: Mapped[int] = mapped_column(ForeignKey("import_sessions.id", ondelete="CASCADE"), index=True)
    rune_definition_id: Mapped[int | None] = mapped_column(ForeignKey("rune_definitions.id", ondelete="SET NULL"), nullable=True, index=True)
    detected_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    detected_category: Mapped[str | None] = mapped_column(String(30), nullable=True)
    detected_rarity: Mapped[str | None] = mapped_column(String(50), nullable=True)
    detected_enhancement_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detected_equipped: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    frame_timestamp_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    import_session: Mapped[ImportSession] = relationship(back_populates="candidates")
    rune_definition: Mapped[RuneDefinition | None] = relationship(back_populates="import_candidates")
