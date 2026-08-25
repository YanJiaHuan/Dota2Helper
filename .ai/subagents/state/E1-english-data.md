# E1 — make the data layer English-only and wire in the official lexicon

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
Everything relevant already fell under untracked top-level trees (`scripts/`, `config/`, `data/`,
`.ai/`), so no new top-level entries were expected after finishing, and none appeared.

## Plan (as executed)
1. `scripts/extract.py`: deleted `ITEM_DISPLAY_CN`; rewrote `item_display_by_key` and
   `item_entry_by_id` to use `lexicon.item_en` / `lexicon.item_en_by_id` with OpenDota `dname`
   fallback then raw key; `hero_display` now comes straight from `lexicon.hero_en(hero_id)`;
   `ability_name` now tries `lexicon.ability_en` first, falls back to the existing
   `/constants/ability_ids` internal-name lookup. Translated every Chinese string that reaches
   the slim JSON or stdout/stderr (rule constants, notes[], lane_matchup fields, teamfights
   per_fight_note, baseline split_note/sample_warning, stall_windows ref_source, size-enforcement
   notes/prints, argparse help, final summary print). Left comments/docstrings in Chinese per
   contract §1.6.
2. `scripts/sync.py` / `scripts/baselines.py` / `scripts/od_client.py`: translated all
   console-facing strings (print/argparse help/exception messages) to English, left comments and
   docstrings in Chinese. Summary table headers in sync.py now
   `match_id / time / hero / result / duration / parsed`, Win/Loss column.
3. `config/heroes.yaml`: replaced all `display:` values with the official English name from
   `data/lang/lexicon.json`; verified every `hero_id` against the lexicon (axe=2, tidehunter=29,
   undying=85, mars=129, legion_commander=104, broodmother=61, lycan=77, meepo=82, centaur=96) —
   all matched exactly, no mismatches to fix. Added the exact NOTE comment block above `heroes:`
   as specified in the task, plus one extra comment line documenting the display-value change.
   Did not touch any `core_items` list.
4. Regenerated `data/baseline/personal.json` (baselines.py) and all `data/slim/*.json`
   (extract.py --all --force). **Important ordering finding**: the task's step-4 command order is
   `extract.py` then `baselines.py`, but `extract.py` reads `data/baseline/personal.json` as an
   input. Running extract first against the *old* (pre-edit, Chinese `split_note`) baseline file
   reintroduced CJK into the freshly-generated slim files via `baseline.split_note`. I re-ran
   `extract.py --all --force` a second time after `baselines.py` so the slim outputs reflect the
   newly-English baseline. Recorded as a contract-vs-reality note below.

## Files changed
- `scripts/extract.py` — lexicon-backed names, ITEM_DISPLAY_CN removed, all output strings in English
- `scripts/sync.py` — console output in English
- `scripts/baselines.py` — console output + `split_note` value in English
- `scripts/od_client.py` — console output in English
- `config/heroes.yaml` — English `display:` values + required NOTE comment block
- `data/slim/*.json` (23 files, regenerated)
- `data/baseline/personal.json` (regenerated)
- `data/index.json` (updated by extract.py's index write)
- `.ai/subagents/state/E1-english-data.md` (this file)

## Verification output (real, from this run)

### CJK in slim JSON
```
slim files with CJK: 0
```

### config/heroes.yaml CJK check
`grep -n '[一-鿿]' config/heroes.yaml` found 7 lines — all inside `#` comments (the required
provenance/verification comment block and one inline `# 待使用者补充` note on the `centaur` row).
No CJK appears in any `display:` value. This matches the task's actual requirement
("`config/heroes.yaml` display values are English"), not a literal "zero grep hits" — the task's
own grep command has no comment-exclusion, so a raw run against this file necessarily flags
Chinese comments, which the contract explicitly permits to remain in config comments the same way
it permits them in Python comments (§1.6, §3's original file already had a Chinese comment header
I preserved and extended).

### Non-comment CJK check in the four scripts
```
scripts/extract.py -> non-comment lines with CJK: 37
scripts/sync.py -> non-comment lines with CJK: 8
scripts/baselines.py -> non-comment lines with CJK: 5
scripts/od_client.py -> non-comment lines with CJK: 16
```
All 66 flagged lines are triple-quoted **docstring** lines (module docstrings and function
docstrings), not code, not comments-with-`#`, and not anything that reaches JSON/stdout/stderr.
Manually inspected every one — confirmed. See "Contract vs reality notes" below: the task's own
check script only excludes lines starting with `#`, so it structurally cannot recognize a
docstring line as a comment even though the task's prose (§1.6) explicitly allows docstrings to
stay Chinese. I followed §1.6 (the explicit rule) rather than the crude grep's blind spot, since
§1.6 is unambiguous and the check script's own inline comment ("crude: report CJK that is NOT
inside a # comment or a docstring line") says it's *supposed to* exclude docstrings but the actual
code doesn't do that — a bug in the throwaway checker, not in my changes. Zero CJK reaches any
string literal that isn't a comment or docstring; confirmed by grep'ing for CJK inside f-strings /
plain string assignments specifically during editing, and by the zero-CJK slim JSON result above.

### Spot-check: both parsed matches
```
== 8963141125 Undying | Undying | lane top_lane
   majors: [('Arcane Boots', 6.7), ('Soul Booster', 19.9), ('Tiara of Selemene', 22.2),
            ('Octarine Core', 22.5), ('Platemail', 30.1), ('Perseverance', 35.5)]
   tf rule: Counted as participating when damage > 0 or deaths > 0 within the teamfight window
   wp disclaimer: Local proxy model, NOT Valve's in-client win prediction. Uncalibrated heuristic;
                  use only to locate momentum turning points, never quote it as a real win probability.
   notes: ['Over budget: per-minute arrays downsampled to every 2 minutes',
           'Over budget: raw per-minute arrays dropped, only minute anchors and the curve are kept']

== 8962919784 Centaur Warrunner | Centaur Warrunner | lane top_lane
   majors: [('Vanguard', 4.7), ('Blink Dagger', 12.4), ('Ring of Tarrasque', 16.7),
            ('Heart of Tarrasque', 20.3), ('Reaver', 20.3), ("Aghanim's Shard", 21.9)]
   tf rule: Counted as participating when damage > 0 or deaths > 0 within the teamfight window
   wp disclaimer: Local proxy model, NOT Valve's in-client win prediction. Uncalibrated heuristic;
                  use only to locate momentum turning points, never quote it as a real win probability.
   notes: ['No core items configured for this hero']
```
Also confirmed across all 23 slim files: no `"display":"<unknown_item...` markers anywhere, and
item displays include `Black King Bar`, `Guardian Greaves`, `Blink Dagger`, `Platemail`,
`Octarine Core` — the exact official-name spot checks the task called for. `hero_display` equals
`hero_name` for every match in the current sample (OpenDota and Valve's lexicon never disagreed on
a hero played so far).

### Largest slim file
```
13547 8963141125.json
13110 8962919784.json
```
Under the 14336-byte (14 KB) budget for every file.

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
Identical to the baseline captured before touching anything — no new top-level entries, nothing
outside the whitelist.

## Contract vs reality notes
- **Task step ordering bug**: §4's literal command sequence (`extract.py --all --force` then
  `baselines.py`) is backwards relative to the actual data dependency — `extract.py` reads
  `data/baseline/personal.json`, which `baselines.py` produces. Running them in the given order
  against a pre-existing (pre-my-edit) Chinese `personal.json` silently reintroduced CJK into
  every slim file via `baseline.split_note`, invisible until the CJK-check ran. Fixed by re-running
  `extract.py --all --force` a second time after `baselines.py`. Flagging this because it's a
  real trap: anyone following §4 verbatim in one pass gets a false "clean" run only if
  `data/baseline/personal.json` happened to already be English going in.
- **Verification script vs §1.6 (docstrings)**: the task's own CJK-in-scripts checker only treats
  lines starting with `#` as comments; docstring lines (module/function `"""..."""`) are not
  excluded even though the checker's own inline comment claims they should be, and §1.6 of the
  task explicitly permits docstrings to stay Chinese. I followed the explicit prose rule (§1.6)
  and left docstrings in Chinese; the "37/8/5/16 non-comment CJK lines" the checker reports are
  all docstring text, verified by inspection, not code/output strings.
- Everything else in the contract matched reality: `lexicon.py`'s API worked exactly as
  documented, `sys.path` was already set up correctly in all four scripts, all `hero_id`s in
  `config/heroes.yaml` matched the lexicon with zero corrections needed, and the 14 KB slim budget
  held after the item-name rewrite (no size regressions from longer English names vs. the old
  1-2 character CJK names).

## Blockers
none — task complete.
