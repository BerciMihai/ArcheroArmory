# ArcheroArmory

ArcheroArmory is a LAN-only Archero 2 account inventory and build manager. It stores confirmed account data in a local SQLite database, renders a responsive FastAPI/Jinja dashboard, and uses HTMX for inventory changes without full-page reloads.

The application cannot read or modify the game. Saved builds are reference records only.

## Current milestone

Implemented:

- one local account profile model;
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
- OCR, AI recommendations, and DPS simulation.

## Architecture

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
       |       `-- SQLite (local and ignored by Git)
       +-- Alembic migrations
       `-- Snapshot service
               `-- shared/account_snapshot.json (public and tracked)
```

Important project paths:

```text
app/main.py                 FastAPI routes and HTMX controllers
app/models.py               Archero 2 domain and build models
app/validation.py           form validation models
app/snapshot.py             deterministic export/import logic
app/export_snapshot.py      export CLI
app/import_snapshot.py      validated import CLI
app/templates/              pages and reusable HTMX partials
alembic/versions/           immutable migration history
tests/                      isolated tests with temporary SQLite files
shared/account_snapshot.json public account snapshot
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
```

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

Migration `20260714_0002` moves the application from the original generic demo schema to dedicated Archero 2 tables. The published v1 tables are retained as `legacy_*` tables for safe downgrade/recovery, but are not used by the application. Known Archero 1 demo records are not copied into the live inventory.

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

The exporter:

- includes `schema_version`, account profile, heroes, equipment, runes, relics, pets, builds, and build associations;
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
