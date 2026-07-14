import json
from dataclasses import replace

from app.catalog_sources import BaseCatalogSource, LocalJsonCatalogSource, SourceMetadata
from app.models import CatalogSource


class AdapterConfigurationError(ValueError):
    pass


def adapter_for_source(source: CatalogSource) -> BaseCatalogSource:
    """Resolve only approved adapter types; arbitrary URLs are never fetched."""
    if source.source_type != "manual_json":
        raise AdapterConfigurationError(
            f"Source type '{source.source_type}' has no approved production adapter. Use manual JSON after compliance review."
        )
    try:
        config = json.loads(source.adapter_config_json or "{}")
    except json.JSONDecodeError as exc:
        raise AdapterConfigurationError("adapter_config_json is malformed.") from exc
    path = config.get("path")
    if not isinstance(path, str) or not path.strip():
        raise AdapterConfigurationError("manual_json sources require adapter_config_json.path.")
    return LocalJsonCatalogSource(path)


def load_registered_source(source: CatalogSource):
    payload = adapter_for_source(source).load()
    return replace(
        payload,
        source=SourceMetadata(
            name=source.name,
            slug=source.slug,
            source_type=source.source_type,
            attribution=source.attribution_text,
            source_url=source.base_url,
            adapter_version=payload.source.adapter_version,
        ),
    )
