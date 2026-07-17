# ArcheroArmory

ArcheroArmory is a LAN-only Archero 2 catalog, account inventory, import-review, and build manager. It separates global game knowledge from runes actually owned by the local account, stores confirmed account data in SQLite, and uses FastAPI, Jinja, and HTMX for a responsive interface.

The application cannot read or modify the game. Saved builds are reference records only.

## Current milestone

Implemented:

- one local account profile model;
- global `RuneDefinition` and rarity-specific `RuneTier` catalog records;
- account-owned `AccountRune` records that reference stable catalog definitions;
- normalized, version-controlled catalog data in `catalog/runes.json`;
- complete offline Game Vault catalog data: 46 definitions, 295 tier/effect cells, 40 category base stats, 216 enchantments, and icon availability metadata;
- transactional `import_game_vault_offline` dry-run/apply workflow with strict count validation and idempotency;
- idempotent source synchronization with content hashes, provenance, dry-run/apply modes, aliases, attribution, and conflict review;
- `CatalogSource`, `CatalogSourceRecord`, and `CatalogConflict` administration pages;
- verification states (`single_source`, `corroborated`, and reserved `in_game_verified`);
- separate Rune Catalog and My Runes interfaces;
- catalog administration restricted by the local `CATALOG_ADMIN` setting;
- import sessions, review candidates, corrections, acceptance/rejection, and idempotent application to My Runes;
- Archero 2 hero records, with Thor as the only initially confirmed active hero;
- dedicated rune, equipment, relic, and pet models;
- rune categories constrained to Enhancement, Ability, Blessing, and Etched;
- HTMX create/edit/delete flows for heroes, runes, equipment, and builds;
- inline server-side validation and accessible form labels;
- rune search, category tabs, rarity/equipped/verified filters, and sorting;
- saved builds with actual hero, rune, equipment, relic, and pet associations;
- real dashboard counts with no invented progress percentages;
- Alembic schema migrations and local database backups;
- deterministic, schema-versioned public JSON account snapshots;
- snapshot export UI, export/import CLI, dry-run validation, and publishing script;
- automated endpoint, CRUD, filtering, build, snapshot, and migration tests;
- configurable LAN listener and optional Private-profile Windows Firewall rule.

Deferred:

- account profile editing UI;
- relic and pet CRUD (their domain models and build associations are ready);
- authentication and authorization;
- CSRF tokens (write routes already share a same-origin validation gate);
- locally bundled frontend assets;
- screenshot/video decoding and OCR candidate generation;
- website-specific production adapters until exact URLs, robots policy, terms, license, attribution, API/feed, and rate limits are reviewed;
- AI recommendations and DPS simulation.

## Architecture

### Canonical rune evolution

Owned rune progression is represented by one ordered `RuneEvolutionStage`, sourced from the offline Game Vault `Rune Workshop` table (revision 1848). The verified sequence is Normal, Fine, Rare, Epic, Epic +1, Epic +2, Legendary, Legendary +1, Legendary +2, Legendary +3, and Mythic. `AccountRune.evolution_stage_id` is the source of truth; the legacy `rarity` and `enhancement_level` columns are retained temporarily only as derived compatibility fields. Catalog `RuneTier` rows reference the same global stage, so inventory, effects, builds, comparison, and exports use the same ordinal progression.

The Boszmeg account manifest stores Etched unlock observations separately from global rules: the first two Etched slots use minimum non-Etched evolution levels 6 and 7 respectively; the third condition remains unknown. `Current Equipped — 2026-07-14` is validated with high confidence at 12/12 identified slots.

```text
Browser / iPhone
       |
       | HTTP on the private LAN
       v
FastAPI routes + HTMX write flows
       |
       +-- Jinja2 templates / Bootstrap 5
       +-- Pydantic server-side form validation
       +-- SQLAlchemy domain models
       |       +-- Global catalog: RuneDefinition -> RuneTier / RuneEnchantment
       |       +-- Category facts: RuneBaseStat
       |       +-- Local icon index: RuneIconMetadata (no image blobs)
       |       +-- Account inventory: AccountRune -> RuneDefinition
       |       +-- Import review: ImportSession -> ImportCandidate
       |       `-- Saved builds -> owned AccountRune entries
       +-- Alembic migrations
       +-- Catalog adapters -> catalog/runes.json
       `-- Snapshot service -> shared/account_snapshot.json
```

Important project paths:

```text
app/main.py                 FastAPI routes and HTMX controllers
app/models.py               Archero 2 domain and build models
app/validation.py           form validation models
app/snapshot.py             deterministic export/import logic
app/export_snapshot.py      export CLI
app/import_snapshot.py      validated import CLI
app/catalog_sources/        strict source-neutral adapter interface and local JSON adapter
app/catalog/                sync, provenance, conflict, export, snapshot, and CLI services
docs/catalog-*.md           adapter, data model, and conflict runbooks
app/templates/              pages and reusable HTMX partials
alembic/versions/           immutable migration history
tests/                      isolated tests with temporary SQLite files
shared/account_snapshot.json public account snapshot
catalog/runes.json           global normalized catalog
start.ps1                   migration + settings-aware Uvicorn startup
publish_snapshot.ps1        snapshot-only commit and push workflow
```

## Windows installation

Requirements: Python 3.11 or newer and Git.

```powershell
git clone https://github.com/BerciMihai/ArcheroArmory.git
cd ArcheroArmory
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

For tests and linting:

```powershell
python -m pip install -r requirements-dev.txt
```

If PowerShell blocks the activation script, allow locally created scripts for the current user:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## Configuration

The application works with defaults. To customize local settings:

```powershell
Copy-Item .env.example .env
```

Default example:

```dotenv
APP_NAME=ArcheroArmory
DATABASE_URL=sqlite:///./archero_armory.db
HOST=0.0.0.0
PORT=8092
CATALOG_ADMIN=false
COMMIT_CATALOG_SOURCE_SNAPSHOTS=false
```

`CATALOG_ADMIN=false` hides catalog editing and makes catalog administration routes return HTTP 403. Enable it only for deliberate local catalog maintenance. Adding a catalog rune to My Runes remains available without administration mode.

`COMMIT_CATALOG_SOURCE_SNAPSHOTS=false` documents the default policy; raw source snapshots are also ignored by Git unless an approved source's license is reviewed and the ignore rule is deliberately changed.

`.env`, virtual environments, SQLite databases, backups, logs, imports, and editor settings are ignored by Git. Never put secrets in `.env.example`.

## Migrations

Apply all migrations before starting the application:

```powershell
python -m alembic upgrade head
python -m alembic current
```

Check that SQLAlchemy metadata matches the migrated schema:

```powershell
python -m alembic check
```

## Rune progression and local icons

Rune ownership uses one canonical `RuneEvolutionStage`, not independent rarity and enhancement values. Game Vault revision 1848 defines 11 ordered stages from Normal through Mythic and ten consecutive transitions. The offline Rune Workshop table identifies two exact duplicate runes as the requirement for each transition; unlisted gold and material costs remain unknown.

Apply or verify the normalized Workshop data without network access:

```powershell
python -m app.catalog.import_rune_workshop --dry-run
python -m app.catalog.import_rune_workshop --apply
python -m app.catalog.export_progression_context
```

Rune icons are intentionally absent from the public repository. Install the verified images from a local extracted source directory:

```powershell
python -m app.catalog.install_local_icons --source-root "C:\path\to\extracted-source" --dry-run
python -m app.catalog.install_local_icons --source-root "C:\path\to\extracted-source" --apply
```

The installer validates image signatures, dimensions, and indexed SHA-256 hashes, then copies only matched assets into the Git-ignored `instance/catalog_icons/runes/` runtime directory. It never deletes unknown local icons. The app serves icons through a slug-restricted route and uses an accessible placeholder for missing images. Echo Scythe is currently absent from the offline archive.

The Rune Upgrade Planner shows factual current/next stages, stat deltas, effect changes, known duplicate requirements, equipped status, and build usage. It does not recommend an upgrade, infer DPS, or claim affordability because account materials are not tracked. See `docs/catalog/rune-workshop-progression.md` for provenance and coverage.

Migration `20260714_0002` moves the application from the original generic demo schema to dedicated Archero 2 tables. Migration `20260714_0003` separates global rune definitions and tiers from account-owned runes, migrates every existing rune, and rewires build associations to `AccountRune`. Published legacy tables remain available for validated downgrade/recovery and are not used by the live application.

Migration `20260715_0006` adds separate tables for category base stats, rune/category enchantments, and the local icon metadata index. It does not store image blobs or absolute paths.

Normal startup never seeds or changes account records. Thor is inserted once by the v2 database migration because it is the only confirmed active hero.

## Start on Windows

The recommended command verifies `.venv`, applies migrations, reads `HOST` and `PORT` from application settings, and starts Uvicorn:

```powershell
.\start.ps1
```

`run_server.cmd` calls the same PowerShell script and therefore never bypasses migrations.

Local access from the laptop:

- http://127.0.0.1:8092
- API documentation: http://127.0.0.1:8092/docs
- health check: http://127.0.0.1:8092/health

## Access from an iPhone on the home LAN

1. Connect the laptop and iPhone to the same trusted Wi-Fi network.
2. On the laptop, run:

   ```powershell
   ipconfig
   ```

3. Find the Wi-Fi adapter's `IPv4 Address`, for example `192.168.1.25`.
4. Start ArcheroArmory with `.\start.ps1`.
5. On the iPhone, open Safari and browse to:

   ```text
   http://<laptop-ip>:8092
   ```

   Example: `http://192.168.1.25:8092`

If Windows Firewall blocks the connection, open PowerShell as Administrator and explicitly run the optional script:

```powershell
.\configure_private_firewall.ps1
```

The rule permits TCP 8092 only on the Windows **Private** network profile. The script is never executed automatically.

### LAN security limitation

Authentication is not implemented. Use ArcheroArmory only on a trusted private LAN. **Never configure router port forwarding, a public reverse proxy, or a public tunnel for port 8092.** Anyone who can reach the service can currently view and change inventory data.

## Account snapshot workflow

The SQLite database stays on the laptop and is never committed. A deterministic public snapshot can be generated at `shared/account_snapshot.json`:

```powershell
python -m app.export_snapshot
```

Snapshot schema v3 includes a catalog schema version, represents owned runes with stable catalog slugs, records account-specific rune slot configuration and unidentified observed build slots, and makes builds reference account inventory entry IDs. It does not duplicate full catalog descriptions or tier effects inside every owned rune. The importer remains compatible with snapshot schemas v1 and v2 and upgrades old rune/build references during validation.

The exporter:

- includes snapshot/catalog schema versions, account profile, heroes, equipment, account rune references, relics, pets, builds, and build associations;
- sorts arrays deterministically for readable Git diffs;
- does not include database URLs, file paths, IP addresses, environment variables, credentials, tokens, or Git configuration;
- does not rewrite the file when semantic content has not changed.

The Settings page also provides an **Export shared snapshot** button.

Validate an existing snapshot without changing SQLite:

```powershell
python -m app.import_snapshot shared/account_snapshot.json --dry-run
```

Import a validated snapshot intentionally:

```powershell
python -m app.import_snapshot shared/account_snapshot.json
```

Import replaces the live account inventory tables with the validated snapshot content. Create a database backup first.

### Publish only the snapshot

```powershell
.\publish_snapshot.ps1
```

This script regenerates the snapshot, stages only `shared/account_snapshot.json`, commits only if it changed, and pushes with the already configured Git credentials. It never requests, prints, or stores a GitHub token.

**This repository is public, so `shared/account_snapshot.json` is public account data. Review its diff before publishing.** Do not put private notes or identifying information into fields intended for the shared snapshot.

### Verified account manifest and build context

The public manifest `shared/import_manifests/boszmeg-runes-2026-07-14.json` records a manually reviewed in-game inventory observation. It contains only deliberate game-account facts: stable catalog slugs, owned rarity and enhancement values, equipment state, verification state, and two review notes. It does not contain the source video, captures, device metadata, local paths, network addresses, or media hashes.

Preview the transactional import without modifying SQLite:

```powershell
python -m app.account.import_manifest shared\import_manifests\boszmeg-runes-2026-07-14.json --dry-run
```

Apply it explicitly:

```powershell
python -m app.account.import_manifest shared\import_manifests\boszmeg-runes-2026-07-14.json --apply
```

The importer requires every stable slug to exist in the global catalog, preserves existing `AccountRune` IDs and saved-build associations, never deletes unlisted inventory, and stops on ambiguous duplicate inventory records. Reapplying an unchanged manifest is idempotent.

The manifest also records account-specific rune slot capacity. Boszmeg currently has 4 Enhancement, 4 Ability, 2 Blessing, and 2 Etched slots unlocked. The game maximum recorded for Etched is 3, but the third slot is still locked for this account. Etched unlock conditions are retained as account observation notes rather than global rules.

The observed `Current Equipped — 2026-07-14` build is **validated** with **high** confidence. All 12 unlocked slots are identified: Enhancement 4/4, Ability 4/4, Blessing 2/2, and Etched 2/2. The authoritative manifest contains 38 owned runes and preserves stable catalog slugs and canonical evolution stages.

Build validation uses the current account configuration: at most 4 Enhancement, 4 Ability, 2 Blessing, and 2 Etched runes. Drafts may leave slots empty. A build cannot be marked validated until every currently unlocked rune slot has an identified inventory rune.

Generate the deterministic analysis input used for future user-directed build work:

```powershell
python -m app.builds.export_context
```

This writes `shared/build_context.json`, joining each owned rune to its matching rarity effect, category base stats, available enchantments, aliases, verification, and source attribution. It also lists equipped runes and unowned catalog alternatives. The export deliberately contains no recommendations, scoring, database IDs, local paths, media, credentials, or private network details. The **My Runes** page provides the same export action.

## Global rune catalog workflow

The catalog and account inventory are intentionally different:

- **Rune Catalog** contains global `RuneDefinition` records and rarity-specific `RuneTier` effects. It is shared knowledge and version controlled.
- **My Runes** contains only `AccountRune` records owned by the local account, including rarity, enhancement, quantity, equipment state, verification, confidence, and notes.
- **Import Candidates** are untrusted observations awaiting review. They do not enter inventory until matched, corrected, accepted, and explicitly applied.
- **Saved Builds** reference owned `AccountRune` rows, never global definitions directly.

Supported source types in the registry are `official`, `fan_database`, `wiki`, `community`, and `manual_json`. There is no live Game Vault adapter and no HTML scraper. The Game Vault catalog was imported from user-supplied offline archives without network access; only normalized facts and source attribution are published.

Offline Game Vault dry-run:

```powershell
python -m app.catalog.import_game_vault_offline `
  --candidates catalog/bootstrap/game_vault_offline_candidates_1848.json `
  --dry-run
```

Explicit transactional apply:

```powershell
python -m app.catalog.import_game_vault_offline `
  --candidates catalog/bootstrap/game_vault_offline_candidates_1848.json `
  --apply
```

Create a SQLite backup and run `python -m alembic upgrade head` before applying. The command never performs network access, validates the complete 46/295/40/216 dataset before writes, rolls back on failure, preserves account/build associations, and is idempotent. See `docs/sources/game-vault-catalog-import.md`.

List configured sources:

```powershell
python -m app.catalog.sources list
```

External source synchronization is always dry-run unless `--apply` is explicit:

```powershell
python -m app.catalog.sync --source <source-slug> --dry-run
python -m app.catalog.sync --source <source-slug> --apply
python -m app.catalog.sync --all --dry-run
```

Validate the committed normalized catalog:

```powershell
python -m app.catalog.validate
```

Preview an import without changing SQLite or the committed catalog:

```powershell
python -m app.catalog.import_json .\path\to\catalog.json --dry-run
```

Apply an idempotent manual import:

```powershell
python -m app.catalog.import_json .\path\to\catalog.json
```

Export the current database catalog deterministically:

```powershell
python -m app.catalog.export_json
```

Sync reports added, changed, unchanged, conflicted, and invalid counts. Missing records are marked no longer observed; definitions and tiers are never deleted implicitly. Source priority controls ordering but never suppresses a disagreement. Two matching independent sources produce `corroborated`; one produces `single_source`.

The **Catalog Sources** page provides POST-only dry-run, explicit apply, enable, and disable controls. **Catalog Import Review** shows source records and attribution. **Catalog Conflicts** requires an explicit keep, accept, alias, manual, or deferred resolution. A questionable source can also be disabled from PowerShell with `python -m app.catalog.sources disable <source-slug>` and re-enabled with the corresponding `enable` command.

All approved adapters must use structured APIs/feeds where available, a descriptive User-Agent, conservative rate limiting, minimal snapshots, fixture-only network tests, and concise factual text. Never bypass authentication or anti-bot controls and never republish third-party images without permission. See [catalog source adapters](docs/catalog-source-adapters.md), [catalog data model](docs/catalog-data-model.md), and [conflict resolution](docs/catalog-conflict-resolution.md).

Raw snapshots live under `catalog/source_snapshots/<source-slug>/` and are ignored by Git by default. `COMMIT_CATALOG_SOURCE_SNAPSHOTS=false` records this default. To recover from a bad sync, disable the source, review conflicts, and restore a timestamped SQLite backup if necessary; then rerun migrations and dry-run the corrected source.

### Curated Game Vault bootstrap

The initial 46-definition Archero 2 rune catalog is stored in `catalog/bootstrap/game_vault_runes_1848.json`. It was supplied as a curated factual manifest and was not fetched automatically. The source terms prohibit automated access without written permission, so ArcheroArmory has no live Game Vault adapter.

Preview without changing SQLite:

```powershell
python -m app.catalog.import_json catalog\bootstrap\game_vault_runes_1848.json --dry-run
```

Apply explicitly and export the normalized catalog:

```powershell
python -m app.catalog.import_json catalog\bootstrap\game_vault_runes_1848.json --apply
python -m app.catalog.export_json
```

The bootstrap contains 46 stable definitions and seven explicit aliases. Detailed rarity effects are intentionally absent and appear in the UI as **Effect details pending**. Applying the same revision again is idempotent. Explicit former-name aliases reuse existing definitions so account rune fields and build associations remain attached; unmatched account runes are reported and never deleted.

### Owned rune enchantments

`RuneEnchantment` describes effects available in the global catalog. `AccountRuneEnchantment`
records a separate, account-specific observation and is never populated from catalog availability.
Every owned rune has an explicit inventory status: `unknown`, `partially_recorded`, `complete`, or
`confirmed_none`. An empty list with status `unknown` does not mean that the rune has no active
enchantments.

The public starter manifest intentionally contains all 38 Boszmeg rune slugs with `unknown` status
and no invented associations:

```powershell
python -m app.account.import_enchantments_manifest shared/import_manifests/boszmeg-rune-enchantments.json --dry-run
python -m app.account.import_enchantments_manifest shared/import_manifests/boszmeg-rune-enchantments.json --apply
```

Use **Rune Enchantments** in the sidebar to review owned runes. Build analysis treats only links
with both `active=true` and `verified=true` as confirmed effects. Active but unverified observations
are displayed separately, while catalog enchantments remain merely available. Capture references
must be opaque labels, never private filenames or local paths. OCR and media processing are not
implemented.

The verified 2026-07-14 account observation is stored separately from the initial unknown-state
manifest:

```powershell
python -m app.account.import_enchantments_manifest shared/import_manifests/boszmeg-rune-enchantments-2026-07-14.json --dry-run
python -m app.account.import_enchantments_manifest shared/import_manifests/boszmeg-rune-enchantments-2026-07-14.json --apply
```

The importer matches an observed effect against individual structured effects in compatible catalog
cells. A compatible cell is either rune-specific or a category-wide `All Enhancement`, `All Ability`,
or `All Blessing` record; a cell attached to another rune is rejected. It requires exactly one
semantic match after conservative whitespace/case/operator-spacing normalization. Etched runes use
`not_applicable` only because the catalog contains no compatible enchantment records for that
category. Shared exports contain only the sanitized capture label
`screen-recording-2026-07-14`, never media filenames, paths, frames, or hashes.

## Import review and future video recognition

`ImportSession` stores file-level metadata and a hash. `ImportCandidate` stores a tentative rune match, detected fields, frame timestamp, confidence, status, and reviewer notes. The review screen supports matching unknown candidates, correcting rarity/enhancement/equipped state, accepting or rejecting them, and applying all accepted candidates idempotently.

Video recognition still requires deliberately deferred work:

- confirm supported capture formats and device resolutions;
- define safe upload size, storage, cleanup, and privacy policies;
- sample video frames and deduplicate near-identical frames;
- build icon/text detection and OCR adapters with measured confidence;
- create labeled fixtures across languages and game UI versions;
- define ambiguity thresholds and never auto-accept low-confidence detections;
- confirm any external model or service privacy terms before integration.

## Backup and restore

Before applying a migration to an existing local database:

```powershell
$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
New-Item -ItemType Directory -Path backups -Force | Out-Null
Copy-Item .\archero_armory.db ".\backups\archero_armory_$Timestamp.db"
```

`backups/` is ignored by Git.

To restore:

1. Stop ArcheroArmory.
2. Make one more copy of the current database.
3. Copy the chosen backup over `archero_armory.db`.
4. Run `python -m alembic upgrade head`.
5. Start the application and verify the inventory.

Example restore command:

```powershell
Copy-Item .\backups\archero_armory_YYYYMMDD_HHMMSS.db .\archero_armory.db -Force
python -m alembic upgrade head
```

## Quality checks

```powershell
python -m ruff check app tests
python -m pytest -q
python -m alembic check
```
