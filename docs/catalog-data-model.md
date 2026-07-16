# Catalog data model

The global catalog is separate from the local account inventory.

```text
CatalogSource
  `-- CatalogSourceRecord --> RuneDefinition --> RuneTier
                                      |             |
                                      +-- RuneAlias +-- structured effect JSON
                                      |
                                      `-- AccountRune --> BuildRune

CatalogSourceRecord --> CatalogConflict --> explicit resolution
```

`RuneDefinition` holds a stable slug, canonical name, category, concise description, lifecycle versions, activity, and verification status. `RuneTier` holds one rarity-specific effect and optional structured JSON. `(category, canonical_name)`, `slug`, and `(rune_definition_id, rarity)` are unique.

`RuneAlias` stores spelling variants, translations, former names, OCR variants, and community terms. Matching normalizes whitespace, Unicode quotes, case, and stylistic punctuation. It is exact normalized matching, not fuzzy matching: similar names are never silently merged.

`CatalogSource` is the compliance and scheduling registry. It records type, enabled state, priority, attribution, terms notes, robots review, and sync timestamps. Priority controls processing order; it is not treated as proof of correctness.

`CatalogSourceRecord` stores the minimum normalized payload and SHA-256 content hash observed from one source. It links provenance to a definition or tier. Records that disappear are marked `observed=false` and timestamped, never deleted automatically.

`CatalogConflict` stores field-level disagreements for canonical name, category, rarity, effect text, and structured numerical values. Incoming data does not overwrite a verified or higher-priority value automatically.

`AccountRune` is owned inventory and references `RuneDefinition`. Adding a catalog entry to My Runes stores rarity, enhancement level, quantity, equipped state/slot, and notes without duplicating the global name or description.

## Verification states

- `unverified`: no external corroboration recorded;
- `single_source`: observed from one source;
- `corroborated`: matching observations from two independent registered sources;
- `in_game_verified`: reserved for a later explicit in-game confirmation workflow.

The stable export at `catalog/runes.json` uses schema version 2, stable slugs, sorted definitions/tiers/aliases, concise attribution, and no database IDs or private configuration.
