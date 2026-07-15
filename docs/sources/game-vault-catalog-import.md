# Importul catalogului complet de rune Game Vault din sursa offline

Importul a fost realizat exclusiv din arhivele furnizate manual de utilizator și din rapoartele locale generate anterior. Nu au fost efectuate cereri HTTP, nu a fost executat JavaScript și nu a fost folosit un adaptor live.

## Proveniență

- Sursă: **Archero 2 Wiki and Guides — Game Vault community wiki**
- Pagină atribuită: `https://archero-2.game-vault.net/wiki/Runes`
- Revizie: `1848`
- Timestamp revizie: `2026-03-10T18:59:03Z`
- Mod import: `offline_user_supplied_archive`
- Verificare: `single_source`
- Fetch automat: `false`
- Arhiva cu pagina Runes: SHA-256 `7d92ec6717afa97ecd9720d70fdd0e49d1efc5ed21ca306452dee9478a0285b4`

Hash-urile tuturor celor șapte capturi unice sunt păstrate în `reports/game_vault_catalog_import_summary.json`. Arhivele duplicate, HTML-ul, JavaScript-ul și imaginile brute nu fac parte din catalogul public.

## Model și normalizare

Catalogul conține:

- 46 `RuneDefinition`: Etched 13, Blessing 7, Enhancement 13 și Ability 13;
- 295 `RuneTier`, câte unul pentru fiecare celulă rună–tier detectată;
- 40 `RuneBaseStat`, păstrate separat la nivel de categorie și raritate;
- 216 `RuneEnchantment`, inclusiv efectele `All <Category>` fără asociere artificială cu o rună;
- șapte aliasuri explicite;
- 45 mapping-uri locale de iconițe și un status lipsă pentru `echo-scythe`.

Efectele multiline sunt păstrate cu newline. `structured_effect_json` este o listă de efecte și completează statul, operația, valoarea și unitatea numai pentru expresii numerice neambigue. Textul sursă rămâne disponibil în `CatalogSourceRecord`.

Cele șase redenumiri cerute explicit sunt păstrate ca aliasuri și nume sursă. Mapping-ul istoric suplimentar `Flame-Poison Touch -> Flamenox Touch`, deja existent în bootstrap-ul publicat pe branch, este păstrat deoarece tabelul de enchantments folosește forma modernă. Nu se fac merge-uri fuzzy.

## Import tranzacțional

Dry-run:

```powershell
python -m app.catalog.import_game_vault_offline `
  --candidates catalog/bootstrap/game_vault_offline_candidates_1848.json `
  --dry-run
```

Apply explicit:

```powershell
python -m app.catalog.import_game_vault_offline `
  --candidates catalog/bootstrap/game_vault_offline_candidates_1848.json `
  --apply
```

Validarea completă are loc înaintea scrierilor. Orice eroare sau alias ambiguu produce rollback. Importul nu șterge definiții, `AccountRune` sau asocierile build-urilor. Inventarul este reconciliat numai prin slug, nume canonic normalizat ori alias explicit.

În baza locală evaluată nu existau încă `AccountRune` sau build-uri; numărătorile au rămas zero înainte și după import. Testele automate acoperă separat păstrarea ID-ului `AccountRune`, a tuturor câmpurilor de inventar și a legăturii `BuildRune` în cazul unei redenumiri.

## Idempotency și validare

Primul apply a actualizat cele 46 de definiții bootstrap și a adăugat 295 tier-uri, 40 base stats, 216 enchantments și 45 mapping-uri disponibile. Al doilea apply a raportat toate aceste înregistrări neschimbate și zero modificări semantice.

Validările finale confirmă:

- zero duplicate slugs;
- zero duplicate category/canonical-name;
- zero conflicte deschise;
- zero aliasuri cunoscute nerezolvate;
- `Echo Scythe` este singura rună cu `missing_from_offline_archive`;
- exportul nu conține HTML, JavaScript, imagini, căi locale, IP-uri sau credențiale.

## UI

Rune Catalog afișează numele canonic, aliasurile, categoria, numărul de tier-uri, atribuirea, verificarea, starea iconiței și warning-urile de conflict. Fiecare rună are o pagină de detaliu care separă efectele normale, base stats și enchantments. Echo Scythe folosește un placeholder neutru.

## Recuperare

Înaintea migrării locale a fost creat un backup timestamped în directorul ignorat `backups/`, iar SHA-256 a fost verificat. Pentru recuperare, oprește aplicația, păstrează baza curentă pentru diagnostic și copiază backup-ul peste fișierul SQLite configurat. Backup-ul și baza nu trebuie adăugate în Git.
