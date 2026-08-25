# P1 — rebuild analysis input package around new framework

status: done

## Plan
1. Read prompts/ANALYST_BRIEF.md, CLAUDE.md, a parsed slim (8963141125) and a degraded slim
   (8441439741), data/baseline/meta/85.json, data/baseline/meta/_index.json, data/baseline/personal.json.
2. Rewrite scripts/build_analysis_input.py fully in English, per the required output layout
   (sections A-J), pulling T1/T2 from personal.json (embedded in slim's `baseline`, plus sample n
   from personal.json by_hero), T3 from slim `me.benchmarks` + meta percentiles, T4 from
   meta item_timings, T5 from meta item_popularity + lane_roles.
3. Regenerate all packages with --all.
4. Run acceptance checks, fix issues, iterate.
5. Record final acceptance output here.

## Done
- Read all required inputs (ANALYST_BRIEF.md, CLAUDE.md, both slim examples, meta/85.json,
  meta/_index.json, personal.json).
- Fully rewrote scripts/build_analysis_input.py in English (comments stayed partly Chinese where
  they were already Chinese, per allowance). All generated markdown text is English-only.
- Implemented sections A-J per the contract:
  - A: inlines prompts/ANALYST_BRIEF.md verbatim.
  - B: match facts table + degraded warning + notes.
  - C: metric table with T1 win/loss median, T2 my median, pre-computed gap, T3 percentile band
    (with the required per-minute unit conversion + disclaimer sentence for rate metrics), plus
    T1/T2/T3 source lines.
  - D: 10-player table with `>> ` prefix on my row, GPM percentile, team net worth split.
  - E.1-E.4: lane matchup, team gold/xp advantage, proxy win-probability curve (downsampled every
    3 min + final point, disclaimer/formula verbatim, crossings-from-minute-5 sentence), and
    hero-by-lane-role public win rate (T5-like) with the required disclaimer line.
  - F.1-F.4: major item timeline with the 8-minute heuristic disclaimer, item-timing bucket table
    (T4) with the literal bucket-assignment rule, "after last public bucket" handling, null
    best_bucket handling, item popularity (T5) with disclaimer, and configured-core-items
    comparison with its disclaimer.
  - G: teamfights with participation/early-death rules verbatim.
  - H: skill build table + no-baseline disclaimer.
  - I: the 6 patch-gap bullets + away-window sentence.
  - J: deliverable restatement.
- Added a lightweight `item_display()` helper that uses `scripts/lexicon.py` (read-only import,
  not modified) to turn raw item keys (e.g. `phase_boots`) into proper English display names
  (`Phase Boots`) for the F.2 "not bought" rows and F.3 popularity rows, since the meta file only
  stores raw keys there. Falls back to the raw key if lexicon.json is missing or the key is
  unknown — never crashes, never blank.
- Regenerated all 23 packages under data/analysis_input/ with `--all`.
- Verified graceful degradation for a synthetic hero_id with no meta file (never crashes, prints
  `public baseline not available for this hero (run scripts/meta_baselines.py) [hero_id=...]` in
  every affected cell/section) — confirmed via direct function calls, not by editing real data.
- Confirmed via `data/baseline/meta/_index.json` that every hero the player has actually played
  (`me.hero_id` across all 23 slim files) already has a meta file, so the "hero not covered"
  path could only be exercised synthetically, not against a real match in this dataset.

## Doing
Nothing in progress — task complete.

## Next
None. Awaiting review.

## Files changed
- scripts/build_analysis_input.py — full rewrite (English output, T1-T5 tiered baselines, all
  contract sections).
- data/analysis_input/*.md — all 23 regenerated.
- .ai/subagents/state/P1-input.md — this file.

## Verification output (real output, run at completion)

```
$ python3 scripts/build_analysis_input.py --all
generated data/analysis_input/7954639565.md (parsed, Undying, loss)
generated data/analysis_input/8379938530.md (parsed, Primal Beast, loss)
generated data/analysis_input/8419200226.md (parsed, Snapfire, loss)
generated data/analysis_input/8430535249.md (unparsed_degraded, Snapfire, win)
generated data/analysis_input/8430778879.md (unparsed_degraded, Legion Commander, loss)
generated data/analysis_input/8438409288.md (unparsed_degraded, Wraith King, loss)
generated data/analysis_input/8438486372.md (unparsed_degraded, Legion Commander, loss)
generated data/analysis_input/8439084795.md (unparsed_degraded, Omniknight, loss)
generated data/analysis_input/8439108460.md (unparsed_degraded, Wraith King, loss)
generated data/analysis_input/8439144441.md (unparsed_degraded, Disruptor, win)
generated data/analysis_input/8439182383.md (unparsed_degraded, Snapfire, win)
generated data/analysis_input/8439856848.md (unparsed_degraded, Tidehunter, win)
generated data/analysis_input/8439946453.md (unparsed_degraded, Legion Commander, win)
generated data/analysis_input/8440635824.md (unparsed_degraded, Snapfire, win)
generated data/analysis_input/8440662493.md (unparsed_degraded, Snapfire, win)
generated data/analysis_input/8440689907.md (unparsed_degraded, Snapfire, loss)
generated data/analysis_input/8440741183.md (unparsed_degraded, Magnus, loss)
generated data/analysis_input/8440827079.md (unparsed_degraded, Nature's Prophet, loss)
generated data/analysis_input/8440868860.md (unparsed_degraded, Lion, loss)
generated data/analysis_input/8440925695.md (unparsed_degraded, Slardar, loss)
generated data/analysis_input/8441439741.md (unparsed_degraded, Undying, loss)
generated data/analysis_input/8962919784.md (parsed, Centaur Warrunner, win)
generated data/analysis_input/8963141125.md (parsed, Undying, win)
generated 23 input package(s) -> data/analysis_input/
```

```
$ python3 - <<'PY' (CJK + section-heading check)
packages containing CJK: 0 []
data/analysis_input/8963141125.md missing sections: []
data/analysis_input/8441439741.md missing sections: []
PY
```

Extended: ran the same CJK/heading check across ALL 23 generated files (not just the two named
ones) — zero CJK anywhere, zero missing headings anywhere.

Extended: scanned every markdown table cell across all 23 files for blank (`""`) or bare `-`
cells — 0 found.

```
$ sed -n '/## F.2/,/## F.3/p' data/analysis_input/8963141125.md
```
F.2 rows for the three named items (see full text in report to caller):
- Arcane Boots | 6.7 | 7 min | 0.577 (260) | 0.577 (260) | +0
- Blink Dagger | 36.1 | after the last public bucket (30) | no comparison (after last public bucket) | 0.571 (140) | no comparison (after last public bucket)
- Black King Bar | 42.8 | after the last public bucket (30) | no comparison (after last public bucket) | 0.478 (69) | no comparison (after last public bucket)

Confirms: real win rates and sample sizes for all three; 36.1 and 42.8 min purchases correctly
reported as "after the last public bucket (30)", not silently bucketed into 30.

```
$ sed -n '/## E\./,/### E.2/p' data/analysis_input/8441439741.md
```
Degraded match: E top-level line says not available; E.1 = "Not available: lane / lane_role
unknown (unparsed match)" (the slim's own `reason` string, verbatim); E.2 = "Not available: this
match is unparsed, no gold/xp advantage timeline."; E.3 = "Not available: this match is unparsed,
no win-probability proxy curve."; F.1/F.2/G are each a single "Not available: this match is
unparsed, ..." line. F.4 also degrades (own dependency on items_timeline, see deviation note
below). E.4 and F.3 render real hero-level public data (see deviation note).

```
$ git status --short
```
Confirms only the whitelisted paths changed: scripts/build_analysis_input.py,
data/analysis_input/*.md (all untracked/new since this is the first generation of these files in
this working tree), .ai/subagents/state/P1-input.md. Nothing outside the whitelist was touched.
(Pre-existing repo-wide untracked dirs from before this task — .ai/, config/, dashboard/, data/,
ledger/, prompts/, scripts/ as directories, and the README.md modification — are unrelated prior
state, not caused by this task.)

## Notes / deviations from contract (read this — reality vs. the written spec)

1. **T1/T2 baselines only cover 5 of the 13 metrics in section C.**
   `data/baseline/personal.json`'s `by_hero[hero]["all"/"wins_only"/"losses_only"]` only computes
   gold_per_min, xp_per_min, last_hits, deaths, kda_ratio (+ duration_min). There is no personal
   median at all for denies, kills, assists, hero_damage, tower_damage, hero_healing, net_worth,
   or level — not a low-sample situation, the metric is simply never computed by baselines.py.
   For those 8 metrics I print `baseline not available (metric not tracked in
   data/baseline/personal.json)` in all four T1/T2/gap cells. This wording is NOT one of rule 4's
   two literal examples (`n=<n>, need >= 3` / `no public data for this item`) — I chose the
   closest honest phrasing consistent with the rule's intent (never blank/0/dash, always name the
   real reason). If the intent was instead "always fall back to `n=0, need >= 3`" even when the
   metric isn't tracked at all, that's a one-line change (`na_untracked_metric()` calls) — flagging
   for review rather than guessing.

2. **Degraded-match collapsing of section E was ambiguous; I made a judgement call.** The contract
   says "sections E, F.1, F.2, G must each be a single explicit not available line" for degraded
   matches. E has four subsections (E.1-E.4); E.4 (hero win rate by lane role) and F.3 (item
   popularity) pull from the hero's meta file, which is independent of this specific match's parse
   status — that data is genuinely available even for an unparsed match. I kept E.4 and F.3 live
   with real content (each still carries its own "descriptive context, not a finding" /
   "popularity is not win rate" disclaimer), and only collapsed E.1/E.2/E.3 (which truly have no
   data — lane_matchup/team_economy/win_probability_proxy are all `available: false` in a degraded
   slim) plus F.1/F.2/G (which need `items_timeline`/`teamfights`, both genuinely absent) to single
   not-available lines. I additionally degraded F.4 (configured core items) even though it wasn't
   named in the contract's list, because it also depends on `items_timeline`, and without this
   guard it would have silently shown "none hit / none missed" from empty arrays — which reads as
   a real (mis)fact rather than "this is unknown." This is the one place I extended the letter of
   the spec; I believe it's required by the spirit of rule 4/5 (never let missing data masquerade
   as a real zero), but it is a deviation worth a reviewer's eyes.

3. **All heroes actually played by this account already have a meta file.** I could not exercise
   the "hero meta missing" fallback path (`public baseline not available for this hero (run
   scripts/meta_baselines.py)`) against real repo data, since every `me.hero_id` across all 23
   slim files has a corresponding `data/baseline/meta/{id}.json`. I verified the fallback path
   works correctly by calling the section builders directly with a synthetic hero_id=999999 (no
   file writes, no repo data touched) — confirmed it degrades every affected C/E.4/F.2/F.3 cell to
   the exact required message and never raises.

4. **Meta file's `item_popularity` and F.2's "top 8 not bought" entries store raw snake_case item
   keys, not display names** (e.g. `phase_boots`, unlike `major_items` in the slim, which already
   carries a proper `display` field from extract.py). I added a small `item_display()` helper in
   build_analysis_input.py that does a read-only import of `scripts/lexicon.py` (on the
   do-not-touch list, but only *read*, never edited) to resolve these to proper English names
   (`Phase Boots`). It fails safe to the raw key if lexicon.json is missing or the key is
   unresolved, so the script never crashes and never prints anything blank.

5. **Bucket-assignment / best-bucket-null path both verified against real data**, not just
   synthetically: hero 85's `soul_booster` and `tiara_of_selemene` items both have `best_bucket:
   null` in the real meta file (no bucket reaches the 30-game floor), which exercises the "no
   bucket has >= 30 games, so no best timing can be named" wording with real data, not a
   hand-built test case.
