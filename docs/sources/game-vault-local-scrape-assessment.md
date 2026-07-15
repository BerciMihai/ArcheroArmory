# Evaluarea locală a arhivelor Game Vault pentru rune

Data evaluării: 2026-07-15. Analiza a fost efectuată exclusiv local; nu s-au făcut cereri HTTP și nu s-au executat fișiere extrase.

## 1. Arhive procesate

- `archero-2.game-vault.net-wiki-Main-Page-1784134786168 (1).zip` — `d54e0440ef59ae77b9eeffb12a43916f632d23516c52ed016b8f1e581d11a978`; 85 fișiere; 6169471 bytes decomprimați
- `archero-2.game-vault.net-wiki-Main-Page-1784134786168.zip` — `d54e0440ef59ae77b9eeffb12a43916f632d23516c52ed016b8f1e581d11a978`; 85 fișiere; 6169471 bytes decomprimați; duplicat al `archero-2.game-vault.net-wiki-Main-Page-1784134786168 (1).zip`
- `archero-2.game-vault.net-wiki-Main-Page-1784134863767 (1).zip` — `2e062779cfd0a8e959ce82e98f650e87208c8745b9996deac38e325d9d4a8847`; 201 fișiere; 6403518 bytes decomprimați
- `archero-2.game-vault.net-wiki-Main-Page-1784134863767.zip` — `2e062779cfd0a8e959ce82e98f650e87208c8745b9996deac38e325d9d4a8847`; 201 fișiere; 6403518 bytes decomprimați; duplicat al `archero-2.game-vault.net-wiki-Main-Page-1784134863767 (1).zip`
- `archero-2.game-vault.net-wiki-Main-Page-1784134944799 (1).zip` — `7d92ec6717afa97ecd9720d70fdd0e49d1efc5ed21ca306452dee9478a0285b4`; 220 fișiere; 6389255 bytes decomprimați
- `archero-2.game-vault.net-wiki-Main-Page-1784134944799.zip` — `7d92ec6717afa97ecd9720d70fdd0e49d1efc5ed21ca306452dee9478a0285b4`; 220 fișiere; 6389255 bytes decomprimați; duplicat al `archero-2.game-vault.net-wiki-Main-Page-1784134944799 (1).zip`
- `archero-2.game-vault.net-wiki-Main-Page-1784135031419 (1).zip` — `f255e739d7d21429e397f95e3a833b87658f5cb88774744b4be5cb93fa4fe248`; 372 fișiere; 6452508 bytes decomprimați
- `archero-2.game-vault.net-wiki-Main-Page-1784135031419.zip` — `f255e739d7d21429e397f95e3a833b87658f5cb88774744b4be5cb93fa4fe248`; 372 fișiere; 6452508 bytes decomprimați; duplicat al `archero-2.game-vault.net-wiki-Main-Page-1784135031419 (1).zip`
- `archero-2.game-vault.net-wiki-Main-Page-1784135137470 (1).zip` — `710f26d0e4679d94d1a91c5edbf7a0924c9b2505decad63641a84eb980adf1fa`; 225 fișiere; 6487499 bytes decomprimați
- `archero-2.game-vault.net-wiki-Main-Page-1784135137470.zip` — `710f26d0e4679d94d1a91c5edbf7a0924c9b2505decad63641a84eb980adf1fa`; 225 fișiere; 6487499 bytes decomprimați; duplicat al `archero-2.game-vault.net-wiki-Main-Page-1784135137470 (1).zip`
- `archero-2.game-vault.net-wiki-Main-Page-1784135200196 (1).zip` — `0acda0695999ef2066888a876e5e5e121117f93fbf1836d1512783a30c6011e6`; 120 fișiere; 1079229 bytes decomprimați
- `archero-2.game-vault.net-wiki-Main-Page-1784135200196.zip` — `0acda0695999ef2066888a876e5e5e121117f93fbf1836d1512783a30c6011e6`; 120 fișiere; 1079229 bytes decomprimați; duplicat al `archero-2.game-vault.net-wiki-Main-Page-1784135200196 (1).zip`
- `archero-2.game-vault.net-wiki-Main-Page-1784135246726 (1).zip` — `7466167dc73781f3da31775d55b1a1136e83ce98c0006e7b92fc4c15073e3ef6`; 71 fișiere; 7585763 bytes decomprimați
- `archero-2.game-vault.net-wiki-Main-Page-1784135246726.zip` — `7466167dc73781f3da31775d55b1a1136e83ce98c0006e7b92fc4c15073e3ef6`; 71 fișiere; 7585763 bytes decomprimați; duplicat al `archero-2.game-vault.net-wiki-Main-Page-1784135246726 (1).zip`

Cele 14 arhive formează 7 seturi unice după SHA-256; fiecare copie a fost extrasă separat și inventariată. Arhivele originale din Downloads nu au fost modificate.

## 2. Structura generală și fișiere relevante

Au fost inventariate 2586 fișiere extrase. 220 apar direct relevante pentru catalogul de rune: pagina `Runes`, imaginile referite de ea și fișierele al căror nume conține „rune”. Celelalte arhive salvează Main Page, Gear, Skills, Artifacts, Talent Cards și Events, plus CSS, JavaScript publicitar/analytics, fonturi și imagini de navigare. JavaScript a fost tratat numai ca text și nu a fost executat. Fișierul Runes relevant este `index.html` din setul cu hash scurt `7d92ec67`.

## 3. Tabele și secțiuni detectate

Pagina Runes conține 10 tabele HTML în total, dintre care 8 sunt relevante pentru catalog; tabelul Rune Workshop și tabelul de navigare sunt păstrate în inventarul JSON, dar excluse din numărătorile catalogului:

- **Etched Runes**: 13 rânduri; antete: Name, Type, Base, Normal, Fine, Rare, Epic, Legendary, Legendary +1, Legendary +2, Legendary +3, Mythic.
- **Blessing Runes**: 7 rânduri; antete: Name, Type, Base, Normal, Fine, Rare, Epic, Epic +2, Legendary, Mythic.
- **Enhancement Runes**: 13 rânduri; antete: Name, Type, Base, Normal, Fine, Rare, Epic, Epic +2, Legendary, Mythic.
- **Ability Runes**: 13 rânduri; antete: Name, Type, Base, Normal, Fine, Rare, Epic, Epic +2, Legendary, Mythic.
- **Rune Base Stats**: 4 rânduri; antete: , Normal, Fine, Rare, Epic, Epic+1, Epic+2, Legendary, Legendary+1, Legendary+2, Legendary+3, Mythic, .
- **Blessing Rune Enchantments**: 8 rânduri; antete: Name, Normal, Fine, Rare, Epic, Legendary, Mythic.
- **Enhancement Runes**: 14 rânduri; antete: Name, Normal, Fine, Rare, Epic, Legendary, Mythic.
- **Ability Rune Enchantments**: 14 rânduri; antete: Name, Normal, Fine, Rare, Epic, Legendary, Mythic.

Primele trei rânduri normalizate și câmpurile inferate pentru fiecare tabel se află în `reports/game_vault_scrape_file_inventory.json`.

## 4. Rune, categorii, tier-uri și efecte

Extractorul conservator estimează 46 definiții unice. Distribuția comparată cu așteptările 13/7/13/13 este: Etched: 13 (+0), Blessing: 7 (+0), Enhancement: 13 (+0), Ability: 13 (+0); total observat 46 față de 46. Diferențele pot proveni din celule cu `rowspan`, tabele cu antete pe mai multe niveluri ori euristici de extragere și trebuie validate înainte de import.

Au fost detectate 295 combinații potențiale rună/raritate/efect, 40 valori candidate de base stat și 216 intrări candidate de enchantment. Textul efectelor este limitat la conținutul celulelor, fără copierea textului editorial al paginii. Valorile numerice sunt doar extrase lexical, nu interpretate semantic.

## 5. Aliasuri și posibile redenumiri

- `Flame-Poison Seal` → `Flamenox Seal`: possible rename/alias, încredere 98%; nu a fost combinat automat.
- `Frost-Thunder Seal` → `Frostshock Seal`: possible rename/alias, încredere 98%; nu a fost combinat automat.
- `Frost-Thunder Touch` → `Frostshock Touch`: possible rename/alias, încredere 98%; nu a fost combinat automat.
- `Rotating SPD Up` → `Spin SPD Up`: possible rename/alias, încredere 98%; nu a fost combinat automat.
- `Ricocheting Strike` → `Ricochet Strike`: possible rename/alias, încredere 98%; nu a fost combinat automat.
- `Arrow Of Echoes` → `Arrow of Echoes`: case variant, încredere 90%; nu a fost combinat automat.

Perechile sunt propuneri; raportul machine-readable păstrează ambele forme și nu le combină automat.

## 6. Imagini și iconițe

Au fost identificate 45 imagini unice după conținut care par iconițe de rune și sunt asociate direct rândurilor din pagina Runes. Sunt 46 de rânduri de definiții, dar rândul `Echo Scythe` nu conține o referință de imagine recuperabilă în salvarea offline, deci acoperirea directă este 45/46. Rapoartele păstrează numele, dimensiunile, tipul, SHA-256 și relația cu secțiunea/rândul. Hash-ul perceptual este `null` deoarece mediul nu are un decodor raster disponibil; imaginile nu au fost copiate în `shared/` și rămân sub directorul ignorat de Git.

## 7. Metadate sursă și revizie

- Titlu: `Runes - Archero 2 Wiki and Guides`.
- URL/canonical detectat: https://archero-2.game-vault.net/wiki/Runes.
- Revision ID detectat: 1848.
- Revision timestamp/last modified: 2026-03-10T18:59:03Z.
- Atribuire textuală detectată: `Archero 2 Wiki and Guides`.
- Licență explicită în pagina salvată: nedetectată de extractor; documentația de conformitate existentă rămâne autoritatea pentru restricții.

## 8. Ce se poate importa și ce necesită validare

Numele, categoriile, ordinea rândurilor, referințele la iconițe și textul brut concis din celule sunt candidați de încredere ridicată. Maparea coloanelor de raritate, efectele multiline, base stats, enchantments și redenumirile necesită validare manuală față de tabelele raportate. Asset-urile publicitare, analytics, fonturile, elementele de navigare și paginile non-Runes nu sunt utile catalogului.

## 9. Riscuri și limitări

- Salvările offline pot fi incomplete sau pot omite asset-uri și metadate MediaWiki.
- Unele conținuturi pot fi construite ori modificate de JavaScript; scripturile nu au fost executate.
- `rowspan`/`colspan` și antetele multinivel pot face maparea rarităților ambiguă.
- Perechile ZIP duplicate multiplică inventarul brut, deși numărătorile de catalog sunt deduplicate semantic.
- Numele similare, cratimele, capitalizarea și redenumirile nu justifică singure o îmbinare.
- Encoding-ul probabil este euristic; fișierele binare cu extensii neobișnuite pot fi clasificate conservator.
- Arhivele includ mult conținut nerelevant (publicitate, analytics și alte pagini).

## 10. Recomandarea exactă pentru pasul următor

În următorul prompt, cere validarea manuală a celor nouă tabele din raportul JSON, corectarea mapării `rowspan`/`colspan`, confirmarea celor 46 de nume și a coloanelor de raritate, apoi generarea unui manifest de import în mod `--dry-run`. Nu autoriza încă modificarea bazei de date până când diferențele de număr, aliasurile și efectele numerice nu sunt confirmate.

## Rezumat importabil

| Tip informație | Găsit | Cantitate | Încredere | Poate fi importat |
|---|---:|---:|---|---|
| Rune names | Da | 46 | ridicată | Da, după validare |
| Categories | Da | 4 | ridicată | Da |
| Rarity tiers | Da | 295 | medie | Cu validare manuală |
| Effects | Da | 295 | medie | Cu validare manuală |
| Base stats | Da | 40 | medie | Cu validare manuală |
| Enchantments | Da | 216 | medie | Cu mapare alias |
| Aliases | Da | 6 | medie-ridicată | Nu automat |
| Icons | Da | 45 | ridicată pentru asociere | Nu în acest milestone |
| Revision metadata | Da | 2 | ridicată dacă prezentă | Da |
