from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import threading
import time
from typing import Any


CATALOG_SCHEMA_VERSION = 2
ADAPTER_VERSION = "2.0"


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
    slug: str = "manual-json"
    source_type: str = "manual_json"
    adapter_version: str = ADAPTER_VERSION
    revision_id: str | None = None
    last_modified: str | None = None
    import_mode: str | None = None
    automated_fetch_performed: bool = False


@dataclass(frozen=True)
class NormalizedAlias:
    alias: str
    alias_type: str = "spelling_variant"
    language: str | None = None


@dataclass(frozen=True)
class NormalizedTier:
    rarity: str
    effect_text: str | None = None
    structured_effect_json: str | None = None
    external_id: str | None = None
    source_url: str | None = None


@dataclass(frozen=True)
class NormalizedRune:
    canonical_name: str
    slug: str
    category: str
    concise_description: str | None = None
    icon_key: str | None = None
    active: bool = True
    introduced_in_version: str | None = None
    deprecated_in_version: str | None = None
    verification_status: str = "unverified"
    aliases: tuple[NormalizedAlias, ...] = field(default_factory=tuple)
    tiers: tuple[NormalizedTier, ...] = field(default_factory=tuple)
    external_id: str | None = None
    source_url: str | None = None
    source_name: str | None = None
    effect_data_status: str = "pending_detailed_import"


@dataclass(frozen=True)
class CatalogPayload:
    schema_version: int
    source: SourceMetadata
    runes: tuple[NormalizedRune, ...]


class ConservativeRateLimiter:
    """Thread-safe minimum interval limiter for future network adapters."""

    def __init__(self, minimum_interval_seconds: float = 1.0, clock=time.monotonic, sleeper=time.sleep):
        if minimum_interval_seconds < 0:
            raise ValueError("minimum_interval_seconds cannot be negative")
        self.minimum_interval_seconds = minimum_interval_seconds
        self._clock = clock
        self._sleeper = sleeper
        self._last_request_at: float | None = None
        self._lock = threading.Lock()

    def wait(self) -> float:
        with self._lock:
            now = self._clock()
            delay = 0.0
            if self._last_request_at is not None:
                delay = max(0.0, self.minimum_interval_seconds - (now - self._last_request_at))
                if delay:
                    self._sleeper(delay)
                    now = self._clock()
            self._last_request_at = now
            return delay


class BaseCatalogSource(ABC):
    """Strict adapter pipeline. Network implementations must be source-specific."""

    user_agent = "ArcheroArmory/2.0 (LAN catalog maintainer; contact repository owner)"

    @abstractmethod
    def source_metadata(self) -> SourceMetadata:
        raise NotImplementedError

    @abstractmethod
    def fetch(self) -> Any:
        raise NotImplementedError

    @abstractmethod
    def parse(self, raw: Any) -> Any:
        raise NotImplementedError

    @abstractmethod
    def normalize(self, parsed: Any) -> CatalogPayload:
        raise NotImplementedError

    @abstractmethod
    def validate(self, payload: CatalogPayload) -> CatalogPayload:
        raise NotImplementedError

    def load(self) -> CatalogPayload:
        return self.validate(self.normalize(self.parse(self.fetch())))
