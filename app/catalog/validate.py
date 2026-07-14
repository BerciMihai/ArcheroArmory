from app.catalog.service import DEFAULT_CATALOG_PATH
from app.catalog_sources import CatalogValidationError, LocalJsonCatalogSource


def main() -> None:
    try:
        payload = LocalJsonCatalogSource().load(DEFAULT_CATALOG_PATH)
    except CatalogValidationError as exc:
        raise SystemExit(str(exc)) from exc
    tier_count = sum(len(item.tiers) for item in payload.runes)
    print(f"Valid catalog: definitions={len(payload.runes)}, tiers={tier_count}, schema_version={payload.schema_version}")


if __name__ == "__main__":
    main()
