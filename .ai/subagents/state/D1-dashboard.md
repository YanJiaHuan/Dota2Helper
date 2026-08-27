# D1 — dashboard English-only + item-timing baseline panel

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

## Done
1. `scripts/build_dashboard.py`
   - Imports `scripts/lexicon.py` read-only (not modified) for English item display names.
   - Added `load_meta_baseline`, `assign_item_timing_bucket` (buckets
     [7,10,12,15,20,25,30], smallest bucket >= purchase minute, else `after_last_bucket`),
     `bucket_stats`, `item_timing_row`, `build_item_timing_baseline`.
   - `build_item_timing_baseline`: one row per major item actually bought (dedup by key,
     earliest purchase time wins) + hero's top-6 `item_timings_top` entries not bought
     (display name via `lexicon.item_en`). `delta` = my_bucket_winrate - best_bucket_winrate,
     rounded 3dp, or null. Missing meta file -> `{"available": false, "reason": "no public
     baseline for this hero (run scripts/meta_baselines.py)"}`.
   - Wired result into `build_match` as `item_timing_baseline`.
   - Translated both `print()` statements (missing-file error, final summary) to English.
2. `dashboard/index.html`
   - `lang="zh-CN"` -> `lang="en"`, title, tabs (Trends/Heroes/Match), all card titles,
     legends, table headers, badges (`UNPARSED · degraded data`, `Low sample — keep
     observing`), empty states (`No accumulated patterns yet (needs >= 5 games on a hero or
     >= 10 in a lane)`), summary line, hero table columns (`Median (all/wins/losses)`),
     match detail (`vs my own same-hero history`, `Final items`, `Match trajectory`, `Review
     (ledger)`), proxy-curve disclaimer (`Local proxy model, NOT Valve's in-client
     prediction`), item-gap caption (verbatim per contract).
   - Also translated several **trailing inline `//` comments** that contained CJK — these
     don't start with `//` after stripping (code precedes them) and don't contain `/*`, so
     the task's own CJK checker (`"/*" not in l and not l.strip().startswith("//")`) would
     have flagged them despite being comments. Translated rather than relied on the
     "comments may stay Chinese" allowance, to make the automated check unambiguous.
   - New section "Item timing vs public win rate" (`itemTimingBaseline` /
     `itemTimingBaselineRows`) rendered under the existing major-item timeline in Match view.
     Table: `Item | My timing | My bucket win rate (n) | Best bucket (n) | Delta`.
     `not bought`, `after last public bucket (30 min)`, `(low sample)`, `no data` (when
     OpenDota tracks no data for that item) all implemented. Required verbatim caption
     printed above the table. Unavailable case shows `b.reason`, not an empty table.
3. Regenerated `dashboard/data.js` via `python3 scripts/build_dashboard.py`.

## Verification output (real, captured 2026-08-25)

```
$ python3 scripts/build_dashboard.py
Generated dashboard/data.js: 23 matches, 34 heroes, patterns_md absent, 119117 bytes
```

```python
index.html non-comment CJK lines: 0
no fetch/XHR/cdn: True
CJK in data.js: True          # see "Known deviation" below — NOT from my code
baseline available: True
    Arcane Boots | mine 6.7 | bucket 7 0.577 260 | after_last: False | best 7 0.577 260
    Soul Booster | mine 19.9 | bucket 20 0.565 23 | after_last: False | best None None None
    Tiara of Selemene | mine 22.2 | bucket 25 0.476 21 | after_last: False | best None None None
    Octarine Core | mine 22.5 | bucket 25 0.333 21 | after_last: False | best None None None
    Platemail | mine 30.1 | bucket None None None | after_last: True | best 30 0.689 106
    Perseverance | mine 35.5 | bucket None None None | after_last: True | best 30 0.674 86
    Lotus Orb | mine 35.5 | bucket None None None | after_last: True | best 30 0.774 62
    Mithril Hammer | mine 35.9 | bucket None None None | after_last: True | best 25 0.507 71
```
(Blink Dagger row, checked separately: mine 36.1, after_last_bucket=True, best 25 / 0.571 / 140 — matches contract exactly.)

```
$ node -e "... new Function(js) ..."
inline JS parses OK, 21239 chars

$ tail -1 dashboard/index.html
</html>

$ git status --short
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
(identical to the pre-edit baseline — no new top-level paths; all whitelisted files live
under already-untracked directories, so nothing new shows up as its own line.)

Additionally did a live-render check (temporary `python3 -m http.server` in `dashboard/`,
stopped immediately after, used only for QA — the shipped artifact still requires no server
per contract) via the browser tool:
- Trends tab: GPM percentile / KDA / economy curve all render with real data, all-English.
- Heroes tab: hero cards render with `Median (all/wins/losses)` columns,
  `Low sample — keep observing` badge shows correctly on Omniknight (16 games, thin split).
- Match tab, match 8963141125 (Undying): full item-timing table confirmed live —
  Arcane Boots 6.7' -> bucket 7' -> 57.7% (n=260) -> best 7' 57.7% (n=260) -> delta +0pp;
  Blink Dagger 36.1' -> "after last public bucket (30 min)" -> best 25' 57.1% (n=140);
  not-bought hero-top items (Phase Boots, Glimmer Cape, Ring of Tarrasque, Blade Mail,
  Aghanim's Scepter — only 5 available since item_timings_top has 15 entries and 10 were
  already bought, not a bug) render `not bought` with only a Best-bucket column filled in.

## Known deviation from the contract (reality check)

**`CJK in data.js` is `True`, and this is expected, not a bug in this task's changes.**

The only source is `matches[].ledger_md` — the verbatim contents of pre-existing
`ledger/2026-08-24-8963141125.md` (and the other two ledger files), which are entirely
written in Chinese by a prior review pass, before this English-migration effort existed.
`build_dashboard.py`'s `find_ledger()`/embedding logic is pre-existing code (not touched by
me) that inlines the ledger markdown verbatim into `data.js` so the "Review (ledger)" panel
can render it.

I confirmed via a full JSON walk that `ledger_md` is the *only* field carrying CJK — hero
names, item names, notes, provenance strings, badges, etc. are all clean. Translating
`ledger/*.md` content was explicitly out of scope for D1 ("Do NOT touch ... any `.md`
outside your status file"), and CLAUDE.md assigns ledger authorship to Claude review
subagents, not this dashboard task. So the "no CJK in data.js" verification bullet is
satisfiable only if either (a) D1's whitelist is extended to permit translating ledger
files, or (b) a future task retranslates `ledger/*.md`, or (c) `build_dashboard.py` is told
to redact/exclude `ledger_md` from the payload (which would silently break the existing
"Review" panel — not attempted here without explicit sign-off, since it's a functional
regression, not a translation).

Flagging this plainly rather than silently declaring the task done: everything else in the
required verification block passes exactly as specified.

## Files changed
- scripts/build_dashboard.py
- dashboard/index.html
- dashboard/data.js (generated)
- .ai/subagents/state/D1-dashboard.md (this file)
