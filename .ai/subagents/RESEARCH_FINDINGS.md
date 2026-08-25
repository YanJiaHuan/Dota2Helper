# Research findings (Claude, 2026-08-25) — verified with real requests

## 1. Official bilingual (zh/en) source — FOUND

Valve's own website datafeed. No API key, no auth, one request per language.

| Endpoint | Returns |
|---|---|
| `https://www.dota2.com/datafeed/herolist?language=english` | `result.data.heroes[]` = `{id, name, name_loc, name_english_loc, primary_attr, complexity}` |
| `https://www.dota2.com/datafeed/herolist?language=schinese` | same shape, `name_loc` is Simplified Chinese |
| `https://www.dota2.com/datafeed/itemlist?language={english,schinese}` | `result.data.itemabilities[]` = `{id, name, name_loc, name_english_loc, neutral_item_tier, is_pregame_suggested, is_earlygame_suggested, is_lategame_suggested, recipes, is_innate}` |
| `https://www.dota2.com/datafeed/abilitylist?language={english,schinese}` | same shape as itemlist |

Verified samples:
- hero id 2 → `npc_dota_hero_axe` / en `Axe` / zh `斧王`
- hero id 85 → `npc_dota_hero_undying` / en `Undying` / zh 尸王 family
- item id 1 → `item_blink` / en `Blink Dagger` / zh `闪烁匕首`
- item id 600 → `item_overwhelming_blink` / en `Overwhelming Blink` / zh `盛势闪光`

`id` matches OpenDota's item/ability ids; `name` (`item_blink`) maps to OpenDota's item key by stripping the `item_` prefix (`blink`).

### Rejected alternatives (checked, do not use)
- `SteamDatabase/GameTracking-Dota2` — the localization `.txt` files live **inside** `pak01_dir.vpk`, not extracted in the repo.
- `dotabuff/d2vpkr` — HAS the extracted official `abilities_english.txt` / `abilities_schinese.txt` / `dota_english.txt` / `dota_schinese.txt` (updated 2026-08-25, "Client 6913"), UTF-8 with BOM, Valve KeyValues format. Item names use key `DOTA_Tooltip_Ability_item_blink` (**capital A** in `Ability`, inconsistent with ability keys which use lowercase `ability`). **But hero display names are NOT in these files** (they live in panorama localization, which d2vpkr does not extract). The datafeed above is strictly better: smaller, complete, includes hero_id.

## 2. Big-data win-rate baselines — FOUND (this is the "大数据" the user asked for)

All on OpenDota, no key needed. **These are real, sourced baselines — using them does not violate the "no fabricated baselines" rule, provided sample size and provenance travel with every number.**

### 2.1 `GET /benchmarks?hero_id={id}`
Returns `result.{metric}[] = {percentile, value}` for percentiles 0.1…0.99.
Metrics: `gold_per_min`, `xp_per_min`, `kills_per_min`, `deaths_per_min`, `assists_per_min`,
`last_hits_per_min`, `denies_per_min`, `hero_damage_per_min`, `hero_healing_per_min`, `tower_damage`.
Verified hero 85: GPM P50=404, P80=491, P90=545, P95=585, P99=660.
→ Lets us say "your 561 GPM sits between P90 (545) and P95 (585) for this hero", instead of just a bare `pct`.

### 2.2 `GET /scenarios/itemTimings?hero_id={id}`  ← the most valuable one
Returns rows `{hero_id, item, time, games, wins}`; `time` is a bucket in seconds.
Buckets verified: `450, 600, 720, 900, 1200, 1500, 1800` (= 7, 10, 12, 15, 20, 25, 30 min).

**CORRECTION (Claude, after building it): these buckets are NOT cumulative.** The first version of
this document said "cumulative — owned by that minute". That was wrong. They are a **histogram of
when the item was first acquired**. Proof: across the 18 heroes pulled, **473 of 1269 items have
bucket counts that decrease partway through** — impossible under a cumulative reading. Concretely,
hero 85 `arcane_boots` = 260 / 538 / 461 / 329 / 106 / 23 / 3 across the seven buckets: it peaks at
10 minutes and falls away.

So the correct sentence is: *"of the games where an Undying player first got a Blink Dagger in the
~20-minute window, 65 of 120 were won (54.2%)"* — not "owned by minute 20".

Verified hero 85 `blink`: 12min 13/28 (46.4%), 15min 29/55 (52.7%), 20min 65/120 (54.2%),
25min 80/140 (57.1%), 30min 74/139 (53.2%); total 486 games, overall 54.3%.
→ **Real win rate as a function of when an item lands, per hero, with sample sizes.** This replaces
every invented "a Blink by 15 minutes is standard" claim with a sourced number.
Total sample size for an item must be the **sum** across buckets, never the last bucket.

### 2.3 `GET /scenarios/laneRoles?hero_id={id}`
Rows `{hero_id, lane_role, time, games, wins}`; `time` is a game-duration bucket in seconds.
Verified hero 85: lane_role 3 @900s → 36/52; lane_role 1 @1800s → 169/315.
→ Win rate by role and game length: answers "is this hero actually good in the offlane, and does
its win rate decay as the game goes long?"

### 2.4 `GET /heroes/{id}/itemPopularity`
Keys: `start_game_items`, `early_game_items`, `mid_game_items`, `late_game_items`; values are
`{item_id_string: count}`. → what people actually build, by stage.

### Cross-check that matters
For hero 85 (Undying) the highest-volume items in `itemTimings` are
`arcane_boots (1720)`, `aghanims_shard (887)`, `mekansm (794)`, `guardian_greaves (566)`,
`blink (486)`, `phase_boots (485)`.
`config/heroes.yaml` currently declares Undying's core items as
`helm_of_the_dominator / pipe / ultimate_scepter` — **none of which appear near the top of the real
distribution**, while the user's own two games built Arcane Boots → Octarine → Greaves → Blink → BKB.
The hand-written core-item table is the thing that is wrong, not the player's build.

## 3. Domain framework sources (qualitative — never quote as numbers)

Consulted for role structure only. These are opinion pieces; nothing numeric from them may enter
an output as a "baseline".
- Position 3 phase objectives / success-failure signs: https://dota2picks.com/position-3-offlane-explained-dota-2/
- Offlane lane plan and first-timing framing: https://jeu.video/en/guide/dota-2-offlane-build-en
- What actually predicts wins (draft quality, gold *distribution* over raw gold, kills being
  deceptive): https://winio.ai/blog/articles/what-actually-predicts-wins-in-dota-2
- Dotabuff on reading your own stats: https://www.dotabuff.com/blog/2025-11-11-how-stats-can-help-you-win-games (403 to automated fetch; listed for the human)

## 4. Patch 7.41 confirmations (for the version-gap checks)
- Facets removed entirely (they existed 7.36 → 7.41, ~22 months).
- Innate abilities no longer scale off other abilities' levels; they are fixed or scale with hero level.
- Lifesteal now applies **after** damage reduction/amplification; health restoration applies to all life gain.
- Nine new items; Shiva's Guard and Bloodstone reworked.
Sources: https://www.gosugamers.net/dota2/news/78166-dota-2-patch-7-41-removes-facets-and-adds-nine-new-items ,
https://blast.tv/dota/news/facets-removed-in-dota-2-patch-741-gameplay-update
