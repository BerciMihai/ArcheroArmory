# Catalog conflict resolution

External synchronization is dry-run by default. Applying a source records provenance and additions, but disagreements become open conflicts instead of silently replacing catalog values.

Available resolutions:

- `keep_existing`: close the conflict and retain the catalog value;
- `accept_incoming`: explicitly replace the affected field with the incoming value;
- `store_as_alias`: for canonical-name disagreements, retain the current name and store the incoming name as a community alias;
- `manually_edited`: record that an administrator reconciled the value separately;
- `deferred`: leave the choice intentionally ignored for later review.

Use the **Catalog Conflicts** page. Every mutation is a POST request and passes the shared same-origin write gate. The application remains LAN-only and does not yet have authentication or full CSRF tokens.

## Recovery from a bad synchronization

1. Stop further syncs and disable the source (`enabled=false`).
2. Inspect **Catalog Import Review**, source records, hashes, attribution, and open conflicts.
3. Resolve incorrect fields with `keep_existing`, or restore a database backup for a broad accidental import.
4. If restoring, stop the server, preserve the current database, restore the chosen file from `backups/`, and run `python -m alembic upgrade head`.
5. Correct the adapter/fixture and run a dry-run before any new apply.

Definitions, tiers, and disappeared source records are never implicitly deleted, so an incorrect sync remains auditable. For additions that should be retired, mark the definition inactive after review rather than deleting it.
