# L1 — official Chinese/English lexicon

status: done

## Baseline git status (before any edits)
```
 M README.md
?? .ai/
?? .gitignore
?? CLAUDE.md
?? PROJECT_BRIEF.md
?? PROJECT_PLAN.md
?? config/
?? dashboard/
?? data/
?? ledger/
?? prompts/
?? scripts/
```
(Everything already untracked/modified before I started — my whitelisted paths fall under the
already-untracked `scripts/`, `data/`, and `.ai/` trees, so no new top-level entries are expected
in `git status --short` after I'm done.)

## Plan
1. `scripts/build_lexicon.py` — fetch 6 datafeed URLs (herolist/itemlist/abilitylist x en/schinese),
   cache raw JSON under `.cache/datafeed/`, 7-day cache reuse unless `--refresh`, 1s+ between
   requests, retry 5xx/429 twice with 2s/4s backoff, print one stderr line per real request.
   Join on `id` to build `data/lang/lexicon.json` per the exact contract shape.
2. `scripts/lexicon.py` — read-only helper (no network), module-level cached load of
   `data/lang/lexicon.json`, hero/item/ability en/zh accessors with `<unknown_*>` placeholder
   fallback for `*_en`, plus `lookup()` and a small CLI.
3. Run acceptance checks verbatim, paste real output below.

## Done / Doing / Next
- done: scripts/build_lexicon.py — fetches 6 datafeed URLs, caches under .cache/datafeed/
  (7-day reuse unless --refresh), 1s+ throttle, retry 5xx/429 twice (2s/4s backoff), joins
  en+zh on `id`, writes data/lang/lexicon.json per contract shape.
- done: scripts/lexicon.py — network-free reader, module-level cache, hero_en/hero_zh,
  item_en/item_zh (accepts "blink" or "item_blink"), item_en_by_id, ability_en/ability_zh,
  ability_en_by_internal, lookup(), CLI. `*_en` functions fall back to `<unknown_*_...>`
  placeholders, never to zh.
- done: acceptance run (output below), all required values matched exactly.
- next: none — task complete.

## Files changed
- `scripts/build_lexicon.py` (new)
- `scripts/lexicon.py` (new)
- `data/lang/lexicon.json` (new, generated)
- `.cache/datafeed/{herolist,itemlist,abilitylist}_{english,schinese}.json` (new, generated,
  gitignored via existing `.cache/` rule — does not appear in git status)
- `.ai/subagents/state/L1-lexicon.md` (this file)

## Verification output (real, from this run)

### build_lexicon.py
```
GET https://www.dota2.com/datafeed/herolist?language=english
GET https://www.dota2.com/datafeed/herolist?language=schinese
GET https://www.dota2.com/datafeed/itemlist?language=english
GET https://www.dota2.com/datafeed/itemlist?language=schinese
GET https://www.dota2.com/datafeed/abilitylist?language=english
GET https://www.dota2.com/datafeed/abilitylist?language=schinese
itemlist: skipped 37 placeholder row(s) (empty name_english_loc)
abilitylist: skipped 265 placeholder row(s) (empty name_english_loc)
wrote /Users/yan/Desktop/workspace/Gamer/Dota2Helper/data/lang/lexicon.json: {'heroes': 127, 'items': 507, 'abilities': 2437}
```
No "WARNING: ... present in only one language" lines were printed — every id in this fetch
had both en and zh sides. No "NOTE: ... did not start with 'item_'" line either — all
itemlist entries used the `item_` prefix.

### Spot checks
```
{'heroes': 127, 'items': 507, 'abilities': 2437}
hero 85 -> {'hero_id': 85, 'internal': 'npc_dota_hero_undying', 'en': 'Undying', 'zh': '不朽尸王'}
hero 96 -> {'hero_id': 96, 'internal': 'npc_dota_hero_centaur', 'en': 'Centaur Warrunner', 'zh': '半人马战行者'}
blink -> {'item_id': 1, 'internal': 'item_blink', 'key': 'blink', 'en': 'Blink Dagger', 'zh': '闪烁匕首', ...}
black_king_bar -> en 'Black King Bar', zh '黑皇杖'
octarine_core -> en 'Octarine Core', zh '玲珑心'
guardian_greaves -> en 'Guardian Greaves', zh '卫士胫甲'
ability 5442 -> {'ability_id': 5442, 'internal': 'undying_decay', 'en': 'Decay', 'zh': '腐朽'}
items missing zh: 0 missing en: 0
```
All required values (`counts.heroes`=127>=120, `counts.items`=507>=250, `counts.abilities`=2437>=1000,
hero 85 en="Undying", hero 96 en="Centaur Warrunner", item blink en="Blink Dagger" zh="闪烁匕首",
ability 5442 internal="undying_decay") matched exactly.

### CLI (`scripts/lexicon.py blink` / `scripts/lexicon.py 尸王`)
Returned 7 item matches (blink, overwhelming/swift/arcane blink + 3 recipes) and 7 ability
matches for "blink"; returned hero 85 (Undying / 不朽尸王) and item `helm_of_the_undying` for
"尸王" (substring match on zh worked as expected, including inside a compound zh string).

### git status --short (after all edits)
```
 M README.md
?? .ai/
?? .gitignore
?? CLAUDE.md
?? PROJECT_BRIEF.md
?? PROJECT_PLAN.md
?? config/
?? dashboard/
?? data/
?? ledger/
?? prompts/
?? scripts/
```
Identical to the baseline captured before touching anything — no new top-level entries.
`.cache/` does not appear because it is already covered by the repo's `.gitignore`
(`.cache/` line) — confirmed via `git status --short --ignored=matching`.

## Contract vs reality notes
- Nothing in the contract was wrong. All response shapes, field names, id-join behavior,
  and placeholder-skip logic (`name_english_loc == ""`) matched exactly as specified in
  the task and in RESEARCH_FINDINGS.md section 1.
- One thing worth flagging for whoever consumes this lexicon: `itemlist`'s
  `itemabilities[]` also contains "recipe_*" internal names (e.g. `item_recipe_arcane_blink`)
  and cosmetic/tooltip-fragment ability rows (e.g. ability 751/795/6012/6606/6867, which are
  scaling-text snippets like "-{s:bonus_AbilityCooldown}s Blink Cooldown", not real cast-able
  abilities). These are legitimate datafeed rows (not placeholders — `name_english_loc` is
  non-empty) so they were kept per the skip-only-empty-name_english_loc rule. Downstream
  consumers doing fuzzy `lookup()` on ability names should expect this noise.

## Blockers
none — task complete.
