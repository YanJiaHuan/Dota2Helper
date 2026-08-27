# B2 — widen personal baseline (5 -> 12 metrics)

status: done

## Plan
1. scripts/baselines.py: extend METRICS from 5 to 12 (add denies, kills, assists,
   hero_damage, tower_damage, hero_healing, level). Same n<3->null rule, same filters.
2. scripts/extract.py: widen MEDIAN_KEYS to all 12; round medians to <=1 decimal;
   drop null-median keys from emitted hero_median/hero_wins_median/hero_losses_median
   blocks instead of writing explicit null, to stay under MAX_SLIM_BYTES=14336.
3. scripts/build_analysis_input.py: METRIC_ROWS base_key column -- wire denies, kills,
   assists, hero_damage, tower_damage, hero_healing, level to their matching field names
   (matches_index.json field names == me_key names for these). Net worth stays
   base_key=None (no counterpart in matches_index.json).
4. Regenerate: baselines.py -> extract.py --all --force -> build_analysis_input.py --all.
5. Verify: personal.json by_hero["85"]["all"] has 12 metrics; slim files < 14336 bytes;
   no CJK in slim/packages; section C of 8963141125.md shows real numbers for the
   7 previously-empty rows; Net worth row still explains itself; git status only
   touches whitelisted paths.

## Baseline git status before edits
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
(everything untracked already -- first commit only had README/scripts baseline; treating
current working tree contents as the pre-task state for scope-checking purposes: only
scripts/baselines.py, scripts/extract.py, scripts/build_analysis_input.py, and
data/baseline, data/slim, data/analysis_input contents should change as a result of this task.)

## Progress
- done: step 1 -- scripts/baselines.py METRICS widened to 12 (+ duration_min = 13 keys
  computed); metric_values() reads the 7 new fields as-is (None stays None, no coercion
  to 0) so block_for's None filter gives each metric its own honest n.
- done: step 2 -- scripts/extract.py MEDIAN_KEYS widened to 12; medians() now rounds to
  <=1 decimal and drops any key whose median is null instead of emitting an explicit
  null (both branches -- hero_bl present and hero_bl absent -- now converge on "missing
  key == no baseline").
- done: step 3 -- scripts/build_analysis_input.py METRIC_ROWS base_key wired for Denies,
  Kills, Assists, Hero damage, Tower damage, Healing, Level (field names are identical
  between matches_index.json and the `me` dict, so base_key == me_key for all of them).
  Net worth left with base_key=None plus a code comment explaining why (no counterpart
  field in matches_index.json / not fetched from /recentMatches).
- done: step 4 -- regenerated in order: `python3 scripts/baselines.py` (200 matches ->
  199 valid, 34 heroes) -> `python3 scripts/extract.py --all --force` (23 files, one
  hit the tier-1/tier-2 compression ladder as before) -> `python3 scripts/build_analysis_input.py --all`
  (23 packages).
- done: step 5 verification (see "Final verification output" below). Everything in the
  contract's required-results list passed as specified.

## Final verification output

personal.json by_hero["85"]["all"] tracked keys:
assists, deaths, denies, duration_min, gold_per_min, hero_damage, hero_healing,
kda_ratio, kills, last_hits, level, tower_damage, xp_per_min  (13 = 12 required metrics
+ duration_min, as contracted)

denies   all n=20 median=5.0   wins n=14 median=5.5   losses n=6 median=4.5
kills    all n=20 median=7.0   wins n=14 median=8.0   losses n=6 median=6.0
assists  all n=20 median=19.5  wins n=14 median=20.5  losses n=6 median=16.5
hero_damage  all n=20 median=19621.5  wins n=14 median=19196.5  losses n=6 median=24178.5
tower_damage all n=20 median=1823.5   wins n=14 median=3023.0   losses n=6 median=368.5
hero_healing all n=20 median=2328.0   wins n=14 median=3664.0   losses n=6 median=1574.5
level    all n=20 median=22.0  wins n=14 median=21.5  losses n=6 median=22.5

Size / CJK check:
- largest slim: data/slim/8963141125.json = 13897 bytes (budget 14336) -- fits, same file
  that already needed the tier-1/tier-2 compression ladder before this task; still one
  compression tier below the limit after adding 7 metrics x 3 blocks.
- over budget: none
- CJK in any slim file: none
- CJK in any analysis_input package: none

git status --short after regeneration: identical top-level set to the pre-task baseline
recorded above (M README.md; ?? .ai .gitignore CLAUDE.md PROJECT_BRIEF.md PROJECT_PLAN.md
config dashboard data ledger prompts scripts) -- no new top-level paths, dashboard/ and
config/ untouched.

Section C of data/analysis_input/8963141125.md -- the 7 previously-empty rows now show
real T1/T2 numbers and a real gap:
- Denies:       4  | T1 win 5.5 | T1 loss 4.5 | T2 5   | Gap -1 (-20.0%)
- Kills:        13 | T1 win 8   | T1 loss 6   | T2 7   | Gap +6 (+85.7%)
- Assists:      25 | T1 win 20.5| T1 loss 16.5| T2 19.5| Gap +5.5 (+28.2%)
- Hero damage:  35187 | T1 win 19196.5 | T1 loss 24178.5 | T2 19621.5 | Gap +15565.5 (+79.3%)
- Tower damage: 826   | T1 win 3023    | T1 loss 368.5   | T2 1823.5  | Gap -997.5 (-54.7%)
- Healing:      6525  | T1 win 3664    | T1 loss 1574.5  | T2 2328    | Gap +4197 (+180.3%)
- Level:        27    | T1 win 21.5    | T1 loss 22.5    | T2 22      | Gap +5 (+22.7%)
Net worth row unchanged: still reads "baseline not available (metric not tracked in
data/baseline/personal.json)" in all four T1/T2 cells, honestly, because there is no
net_worth field in matches_index.json to build a baseline from.

## Notes / contract deviations
None found. Everything in the contract matched reality:
- field names in matches_index.json rows are identical to the `me` dict's me_key names
  for all 7 new metrics, so base_key == me_key with no translation needed.
- T3 per-minute conversion logic, T1/T2 na_* helper functions, and Net worth's existing
  explanation needed zero changes -- only the METRIC_ROWS base_key column changed in
  build_analysis_input.py.
