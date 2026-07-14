from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path


CATALOG_SCHEMA_VERSION = 1


class CatalogValidationError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("Catalog validation failed:\n- " + "\n- ".join(errors))


@dataclass(frozen=True)
class SourceMetadata:
    name: str
    attribution: str
    source_url: str | None = None
    synchronized_at: str | None = None


@dataclass(frozen=True)
class NormalizedTier:
    rarity: str
    effect_text: str | None = None
    effect_data_json: str | None = None


@dataclass(frozen=True)
class NormalizedRune:
    canonical_name: str
    slug: str
    category: str
    description: str | None = None
    icon_key: str | None = None
    active: bool = True
    introduced_in_version: str | None = None
    deprecated_in_version: str | None = None
    tiers: tuple[NormalizedTier, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class CatalogPayload:
    schema_version: int
    source: SourceMetadata
    runes: tuple[NormalizedRune, ...]


class BaseCatalogSource(ABC):
    @abstractmethod
    def load(self, path: Path) -> CatalogPayload:
        """Read source data and return normalized, validated catalog records."""
        raise NotImplementedError
