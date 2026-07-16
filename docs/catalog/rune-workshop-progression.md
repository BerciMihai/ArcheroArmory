# Rune Workshop progression

This analysis uses only the user-supplied offline copy of the Game Vault Runes page, revision 1848. No live request was made.

The Rune Workshop table defines 11 ordered stages: Normal, Fine, Rare, Epic, Epic +1, Epic +2, Legendary, Legendary +1, Legendary +2, Legendary +3, and Mythic. This agrees with the previously confirmed first seven stages and with the existing `RuneEvolutionStage` model.

Each of the ten consecutive upgrades is shown as requiring two exact duplicate runes at the current stage. The saved table does not list gold costs, material costs, or Rune Workshop slot-unlock rules. Those values therefore remain unavailable rather than being inferred.

| From | To | Copies | Match | Gold | Materials |
|---|---|---:|---|---|---|
| Normal | Fine | 2 | Exact duplicate at Normal | Not listed | Not listed |
| Fine | Rare | 2 | Exact duplicate at Fine | Not listed | Not listed |
| Rare | Epic | 2 | Exact duplicate at Rare | Not listed | Not listed |
| Epic | Epic +1 | 2 | Exact duplicate at Epic | Not listed | Not listed |
| Epic +1 | Epic +2 | 2 | Exact duplicate at Epic +1 | Not listed | Not listed |
| Epic +2 | Legendary | 2 | Exact duplicate at Epic +2 | Not listed | Not listed |
| Legendary | Legendary +1 | 2 | Exact duplicate at Legendary | Not listed | Not listed |
| Legendary +1 | Legendary +2 | 2 | Exact duplicate at Legendary +1 | Not listed | Not listed |
| Legendary +2 | Legendary +3 | 2 | Exact duplicate at Legendary +2 | Not listed | Not listed |
| Legendary +3 | Mythic | 2 | Exact duplicate at Legendary +3 | Not listed | Not listed |

The machine-readable counterpart is `reports/rune_workshop_progression_analysis.json`. Account material quantities are not tracked, so the application can show requirements but cannot claim an upgrade is currently affordable.

## Base-stat coverage

| Category | Evolution stages with stats | Missing/ambiguous |
|---|---:|---|
| Ability | 11 | None |
| Blessing | 9 | Normal, Fine |
| Enhancement | 11 | None |
| Etched | 9 | Normal, Fine |

The 40 records are category-level statistics linked to an evolution stage. Missing cells are displayed as “Not listed in source”; they are never converted to zero.

## Effect semantics and icons

Rune-specific tier cells retain their source text and are conservatively labeled `unlock_delta`, `upgrade_delta`, `absolute_state`, or `ambiguous`. Cumulative effects are not persisted or shown as authoritative when the source wording is ambiguous. Enchantments remain a separate `available` catalog collection and are not treated as active account effects.

The local archive provides 45 verified rune PNGs. A full inventory scan contains no filename or image reference for Echo Scythe, so it keeps `missing_from_offline_archive` and uses the application placeholder. Real images remain in the ignored runtime directory; only the deterministic availability manifest is public.
