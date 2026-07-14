# Game Vault Archero 2 rune source

Checked on: **2026-07-14**

## Source identity

- Source: Archero 2 Wiki and Guides — Game Vault community wiki
- Runes page: `https://archero-2.game-vault.net/wiki/Runes`
- MediaWiki API: `https://archero-2.game-vault.net/w/api.php`
- Site generator reported by API: MediaWiki 1.35.7
- Attribution used by ArcheroArmory: **Archero 2 Wiki and Guides — Game Vault community wiki**

## robots.txt

`https://archero-2.game-vault.net/robots.txt` returned HTTP 200. It allows `/w/load.php?`, `/w/resources`, `/w/skins`, `/w/extensions`, and `/w/sitemap`. It disallows `/w/index.php?`, `/Special:`, `/wiki/Special:`, `/MediaWiki:`, `/wiki/MediaWiki:`, and `/wiki/User_talk:`. It does not explicitly disallow `/w/api.php`, `/wiki/Runes`, or `/wiki/Runes?action=raw`.

The robots file alone therefore appears to permit the relevant API and article paths. This is not sufficient permission because the site's published terms are more restrictive.

## Endpoint discovery

The standard MediaWiki API responds without authentication:

- `action=query&meta=siteinfo&siprop=general|rightsinfo` returned site metadata;
- `action=parse&page=Runes&prop=revid|displaytitle` returned page ID 273 and revision ID 1848;
- `action=query&prop=revisions&titles=Runes&rvprop=ids|timestamp` returned revision ID 1848, parent 1823, timestamp `2026-03-10T18:59:03Z`;
- `/wiki/Runes?action=raw` returned `text/x-wiki`;
- the rendered page returned HTML, but HTML is not an approved ingestion method.

The API/raw methods are technically suitable and preferable to rendered HTML, but they are not used by ArcheroArmory because of the terms restriction below.

## Terms and license

The page footer links to Privacy policy, About, and Disclaimers. `Project:General_disclaimer` is titled “Terms of Use and General Disclaimer” and explicitly says users must not use a robot, spider, scraper, or other automated means to access the services for any purpose without express written permission. It also prohibits scraping, extracting, retrieving, or indexing content through automated retrieval applications.

The MediaWiki `rightsinfo` response contains an empty rights URL and empty rights text. The terms link to `Project:Licensing`, but that page returned 404 during the check. The footer contains a Game Vault copyright notice. **No explicit reusable content license was found for this wiki content.**

These findings prohibit a live network adapter unless Game Vault supplies express written permission and clarifies the applicable content license. The fact that the API is public and robots.txt does not disallow it is not treated as permission.

## Selected access method

The planned implementation is a **manually downloaded wikitext import adapter**. A user will open the raw page in a normal browser, save the wikitext locally, and place it at a configured ignored path. The application will never fetch Game Vault itself.

No live network adapter or manual wikitext adapter has been implemented yet. The future manual adapter will read only that local file, record revision metadata supplied alongside it, normalize concise rune facts, and attribute the source. It will not store rendered HTML, cookies, headers, tracking data, or personal information.

The initial catalog is instead populated from `catalog/bootstrap/game_vault_runes_1848.json`, a curated factual manifest supplied directly to the project owner. Its metadata explicitly records `import_mode=curated_bootstrap` and `automated_fetch_performed=false`. It contains names, categories, explicit aliases, source attribution, and revision metadata only; detailed effects remain pending and no article prose or images are included.

## Request frequency

Automated request frequency is **zero**. No scheduled or startup synchronization is permitted. A human may manually refresh the local wikitext file after reviewing the source terms. If written permission is later obtained, any live adapter would use the descriptive ArcheroArmory User-Agent, at most one request at a time, a conservative interval of at least two seconds, conditional requests, and revision-aware caching.

## Limitations

- No live API or raw-page fetch.
- No rendered-HTML fallback.
- No image download, mirroring, hotlinking, or image metadata beyond optional filename references already present in supplied wikitext.
- No claim that Game Vault data is in-game verified.
- Source effect wording and potentially meaningful numerical values are preserved; only clear whitespace and typographic punctuation are normalized in catalog display fields.
- The current observed revision is 1848 at `2026-03-10T18:59:03Z`, but a manually supplied file must be checked against that metadata before fixture assertions are accepted.
