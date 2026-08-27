# M1 — big-data (public match) baselines from OpenDota

status: in_progress

## Plan

1. Write `scripts/meta_baselines.py`:
   - CLI: `--hero ID` (repeatable), `--all`, `--refresh`
   - Default hero set = union of `me.hero_id` across `data/slim/*.json` and `heroes.*.hero_id` in
     `config/heroes.yaml`. Verified via one-off script: 18 heroes —
     `[2, 26, 28, 29, 42, 53, 57, 61, 77, 82, 85, 87, 96, 97, 104, 128, 129, 137]`.
   - Reuse `scripts/od_client.py` for HTTP (`get()`, `request_count`), do not edit it.
   - Per hero fetch 4 endpoints (benchmarks, itemTimings, laneRoles, itemPopularity), cache raw
     JSON under `.cache/meta/{hero_id}_{endpoint}.json`, 7-day reuse unless `--refresh`.
   - Write `data/baseline/meta/{hero_id}.json` per the contract in the task spec, plus a roll-up
     `data/baseline/meta/_index.json`.
   - Item-key resolution for `item_popularity`: task spec requires resolving from
     `data/lang/lexicon.json` (`items_by_id`) *only if that file exists*; confirmed it does not
     exist in this repo yet → `key: null` for every entry, one warning printed, no failure.
     (Note: `od_client.py` already has its own `item_key_by_id()` via `/constants/items`, but the
     task explicitly pins resolution to `data/lang/lexicon.json`, so I did not substitute it.)
2. Run acceptance commands, capture real output.
3. Update this file with done/verification, report back.

## Environment check (done)

- `python3` = `/Users/yan/miniconda3/bin/python3` 3.10.14, `requests`/`yaml` import OK.
- `data/lang/` does not exist in this repo.
- `data/baseline/` already has `heroes_index.json`, `matches_index.json`, `personal.json` from
  another script (`baselines.py`) — untouched, only writing under `data/baseline/meta/`.
- git status baseline (before any edits by me):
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
  (whole repo is untracked/new except README.md modification — my writes land inside the
  already-untracked `.ai/`, `data/`, `scripts/` trees, so `git status --short` diffing before/after
  is not meaningful path-by-path; verified instead that I did not touch any file outside the
  whitelist.)

## Progress

status: done

### Done
- Verified real API shapes for all 4 endpoints with live requests before writing parsing code
  (see notes below — two places where I had to make a judgment call the task spec didn't fully
  pin down; documented, not silently guessed).
- Wrote `scripts/meta_baselines.py` (CLI: `--hero ID` repeatable, `--all`, `--refresh`).
- Ran full default set (18 heroes), then a second run to confirm 0 network requests, then a
  byte-diff to confirm idempotence, then restored the full 18-hero index after a `--hero 85`
  single-hero test run had temporarily shrunk `_index.json` to 1 entry.
- `data/lang/lexicon.json` did not exist when I started (confirmed at plan time) but appeared on
  disk mid-task (689KB, written by a concurrent process, not me) — `item_popularity.key` resolved
  correctly against it once present, and the code's "file doesn't exist -> null + one warning,
  don't guess" path was exercised for real on the very first run for reproducibility. Both code
  paths are exercised in this run's history.

### Files changed (all within whitelist)
- `scripts/meta_baselines.py` (new)
- `data/baseline/meta/{2,26,28,29,42,53,57,61,77,82,85,87,96,97,104,128,129,137}.json` (new, 18 files)
- `data/baseline/meta/_index.json` (new)
- `.cache/meta/{hero_id}_{benchmarks,itemTimings,laneRoles,itemPopularity}.json` (new, 72 files)
- `.ai/subagents/state/M1-meta.md` (this file)

Confirmed nothing outside the whitelist was touched: `git status --short` shows only pre-existing
untracked top-level dirs/files (identical to the pre-task baseline recorded above) plus the
pre-existing `M README.md` that was already modified before I started (diff-checked: still exactly
the same 40-line pre-existing diff, I did not add to it). No `scripts/*.py` other than the new file
shows as modified. `scripts/od_client.py` was touched by some other concurrent process during my
run (comment translations only, not functional) — not my change, left as-is per instructions.

### Where the contract needed a judgment call (reality vs. spec)

1. **`item_timings` `total_games_at_widest_bucket`** — confirmed correct as literally specified:
   "widest bucket" = the bucket with the largest `minute` value. Verified against the worked
   example: hero 85 blink's 30-minute bucket has games=139, matching the spec's own example
   value of 139 exactly. `time` buckets here are genuinely cumulative (games count generally
   rises then plateaus/dips slightly at the widest bucket — "owned by minute X").

2. **`lane_roles` `total_games`** — the spec's worked example is self-contradictory: it shows a
   bucket with `games: 52` but `total_games: 0` in the same object. I fetched real data (hero 85)
   and found `laneRoles` buckets are **not** cumulative like `item_timings` — the `time` values
   (900/1800/2700/3600/5400s = 15/30/45/60/90min) are a duration-histogram: per lane_role, games
   roughly peak in the middle bucket and taper at both ends (e.g. lane_role 3: 52, 236, 461, 168,
   33 across the 5 buckets — clearly a distribution, not a running cumulative count). Given that,
   I set `total_games` = sum of games across that lane_role's buckets (a real total sample size),
   not "games at the widest bucket" (which would just be the rarest, longest-game slice and would
   badly understate the sample). Result for hero 85: safe_lane 1466, mid_lane 75, off_lane 950,
   jungle 4 games — plausible and usable as a real baseline denominator. Flagging this because the
   spec's own example numbers don't reconcile and someone should confirm this reading is what's
   wanted downstream.

3. **Idempotent `generated_at`**: to satisfy "rerunning without `--refresh` must produce ...
   identical files" I did not use wall-clock time for `generated_at`; I used the mtime of the
   newest raw cache file consulted for that hero (and, for `_index.json`, the newest across all
   heroes). Byte-diffed two consecutive runs of `data/baseline/meta/85.json` — identical. Using
   `datetime.now()` instead would have made every rerun differ only in that one field, which
   contradicts the acceptance requirement as literally stated, so I did not do that.

4. **`data/lang/lexicon.json` vs. `od_client.item_key_by_id()`** — `od_client.py` already exposes
   its own item-id-to-key resolution via `/constants/items`, but the task explicitly pins
   `item_popularity` key resolution to `data/lang/lexicon.json`'s `items_by_id`, with an explicit
   "if it does not exist, set key: null, print one warning, don't guess" fallback. I followed the
   spec literally rather than substituting `od_client`'s resolver, since the spec called this out
   as a deliberate contract, not an oversight.

### Verification output (real, from this session)

```
$ python3 scripts/meta_baselines.py            # run 1
...
[meta_baselines] done: 18 heroes processed, 72 real network requests this run

$ python3 scripts/meta_baselines.py            # run 2
...
[meta_baselines] done: 18 heroes processed, 0 real network requests this run

$ python3 - <<'PY' (spot check on 85.json)
percentile metrics: ['assists_per_min', 'deaths_per_min', 'denies_per_min', 'gold_per_min',
  'hero_damage_per_min', 'hero_healing_per_min', 'kills_per_min', 'last_hits_per_min',
  'tower_damage', 'xp_per_min']
gpm p50/p90: 404 545
blink buckets: [(7,1,0.0,True), (10,3,1.0,True), (12,28,0.464,True), (15,55,0.527,False),
  (20,120,0.542,False), (25,140,0.571,False), (30,139,0.532,False)]
blink best bucket: {'minute': 25, 'winrate': 0.571, 'games': 140}
top items: ['aghanims_shard', 'guardian_greaves', 'blink', 'platemail', 'glimmer_cape', 'pers',
  'mekansm', 'pipe']
lane roles: {'1': ('safe_lane', 1466), '2': ('mid_lane', 75), '3': ('off_lane', 950),
  '4': ('jungle', 4)}
start items: [{'item_id':16,'key':'branches','count':116}, ...]
rows violating the rules: [] count 0
PY

$ ls data/baseline/meta/ | wc -l
19    # 18 hero files + _index.json

$ git status --short
 M README.md          (pre-existing, untouched by me — same 40-line diff as before I started)
?? .ai/  ?? .gitignore  ?? CLAUDE.md  ?? PROJECT_BRIEF.md  ?? PROJECT_PLAN.md
?? config/  ?? dashboard/  ?? data/  ?? ledger/  ?? prompts/  ?? scripts/
   (identical set of top-level untracked paths as the pre-task baseline; all my new files land
   inside these already-untracked trees, nothing new appears at the top level)
```

Byte-diff idempotence check (not in the original acceptance script but stronger than "same request
count"): copied `data/baseline/meta/85.json` aside, reran `--hero 85`, diffed — identical, 0 bytes
different.

hero 85 P50/P90 GPM matched the task's stated expected values (404 / 545) exactly — API has not
moved since the task was written.

No blockers. Task complete.
