# Catalog source adapters

ArcheroArmory currently enables only `LocalJsonCatalogSource`. `BaseCatalogSource` defines the strict `source_metadata()`, `fetch()`, `parse()`, `normalize()`, and `validate()` pipeline. No production website adapter, arbitrary-HTML scraper, MediaWiki adapter, or static-JSON network adapter is enabled because no exact source URL has been approved.

## Approval checklist for a real source

Provide all of the following before an adapter is implemented:

1. Exact source name, base URL, and the precise pages/API/feed endpoints containing Archero 2 rune data.
2. The source's published terms of use, content license, and required attribution text.
3. The applicable `robots.txt` URL, the date it was reviewed, and whether the relevant paths appear to allow automated access.
4. Details of any official API, MediaWiki API, JSON endpoint, static data file, export, or other structured feed. Structured interfaces are preferred over HTML.
5. Written confirmation of whether concise effect facts may be stored and redistributed in this public repository.
6. A requested rate limit or published API quota. Without one, the adapter will use a conservative minimum interval and caching.
7. Stable external identifiers, category/rarity conventions, update cadence, and a few manually saved minimal structured fixtures for parser tests.
8. Expected User-Agent/contact wording and any source-specific attribution link.

If automated collection is prohibited or ambiguous, the source receives only a `manual_json` registry entry. ArcheroArmory does not bypass authentication, anti-bot challenges, access controls, or quotas.

## Adapter implementation rules

- Put each approved website adapter in its own module under `app/catalog_sources/`.
- Return source-neutral `CatalogPayload`, `NormalizedRune`, `NormalizedTier`, and `NormalizedAlias` values.
- Use the descriptive ArcheroArmory User-Agent and `ConservativeRateLimiter`.
- Fetch only the minimum structured data required for rune definitions and tiers.
- Do not store full HTML, cookies, authentication headers, tracking parameters, personal data, images, or unrelated content.
- Do not copy substantial prose. Store concise factual effect text and attribution only.
- Add fixture-based parser tests; the test suite must never make a live network request.
- Never synchronize during application startup.

## Raw source snapshots

Minimal normalized snapshots are written to `catalog/source_snapshots/<source-slug>/`. Each snapshot contains source slug, fetch timestamp, source URL, content hash, adapter version, and the minimum normalized rune/tier records. The directory is ignored by Git by default and `COMMIT_CATALOG_SOURCE_SNAPSHOTS=false` documents that policy. Review licensing and remove the ignore rule deliberately before version-controlling any approved snapshots.

## Adding a manual JSON source

A `CatalogSource` with `source_type=manual_json` uses an `adapter_config_json` value shaped like:

```json
{"path":"catalog/incoming/reviewed-source.json"}
```

The path remains local and is never included in the normalized catalog export. Use `python -m app.catalog.import_json <path> --dry-run` for one-off imports or register the source for the source-sync UI/CLI.
