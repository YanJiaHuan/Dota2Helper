# TASK T2-pipeline — 数据管道（od_client / sync / baselines / extract）

Kimi Code 作为外部执行 worker；Claude Code 是任务所有者与最终审查者。
仓库根目录：`/Users/yan/Desktop/workspace/Gamer/Dota2Helper`（只在此目录内工作）

## 0. 先读

- `CLAUDE.md`（本仓库约定，**优先级高于 PROJECT_BRIEF.md**）
- `PROJECT_PLAN.md` §2 V0.1 里程碑、§3 风险
- `PROJECT_BRIEF.md` §6（五个分析维度的定义）

## 1. 目标

实现 V0.1 的数据管道：从 OpenDota 拉数据落盘 → 计算个人基线 → 把大 JSON 抽成 slim JSON。
**本任务不写 dashboard、不写分析输入包生成器**（那是 T3）。

## 2. 允许改动的文件（白名单，多一个都不行）

- 新建 `scripts/od_client.py`
- 新建 `scripts/sync.py`
- 新建 `scripts/baselines.py`
- 新建 `scripts/extract.py`
- 新建 `config/heroes.yaml`
- 新建 `.gitignore`
- 新建/更新 `.ai/kimi/state/T2-pipeline.md`
- 运行脚本产生的数据文件（`data/**`、`.cache/**`）允许生成

禁止：修改 `CLAUDE.md` / `PROJECT_PLAN.md` / `PROJECT_BRIEF.md`；`git commit` / `git push` / `git reset` / `git clean` / `sudo` / `rm -rf`；安装任何 pip 包。

## 3. 运行环境（已验证，直接依赖）

- `python3` = `/Users/yan/miniconda3/bin/python3`，Python 3.10.14
- 已装可用：`yaml`(PyYAML 6.0.1)、`requests`。**不要再装别的包**，其余一律用标准库。
- 所有脚本从仓库根目录运行：`python3 scripts/xxx.py`
- 所有脚本必须能被重复运行且幂等

## 4. `.gitignore`

```
data/raw/
.cache/
dashboard/data.js
.ai/kimi/logs/
__pycache__/
*.pyc
```

## 5. `scripts/od_client.py`

一个薄 HTTP 层，**唯一允许联网的模块**。

- `BASE = "https://api.opendota.com/api"`
- 全局节流：任意两次请求间隔 ≥ `1.2` 秒（OpenDota 限流 60/min，留余量）。用模块级时间戳实现，不用 sleep 循环。
- `get(path, params=None) -> dict|list`：GET，超时 60s；对 429 和 5xx 做指数退避重试（最多 4 次，退避 2/4/8/16 秒）；4xx（除 429）直接抛 `ODError`。
- `post(path) -> dict`：同样的节流与重试策略。
- `constants(name) -> dict`：拉 `/constants/{name}`，缓存到 `.cache/constants_{name}.json`，缓存存在且 mtime 在 7 天内则直接读本地，不联网。需要支持 `heroes`、`items`、`abilities`（`abilities` 端点若返回非 200，记 warning 并返回 `{}`，不要让整个脚本崩）。
- `hero_name(hero_id) -> str`：走 `constants("heroes")`，key 是字符串化的 hero_id，取 `localized_name`；查不到返回 `f"hero_{hero_id}"`。
- `item_name_by_id(item_id) -> str`：`constants("items")` 是 `{item_key: {..., "id": int, "dname": str}}`，需要建一个 id→key 和 id→dname 的反向索引（模块级 lru_cache 或全局字典）。查不到返回 `f"item_{item_id}"`。
- 每次真实网络请求向 stderr 打印一行 `[od] GET /path (200) 1234ms`，便于 Claude 审查请求次数。

## 6. `scripts/sync.py`

CLI（用 argparse）：

```
python3 scripts/sync.py [--limit 20] [--baseline-limit 200] [--match ID ...]
                        [--request-parse] [--poll-parse] [--poll-timeout 600] [--force]
```

行为，按顺序：

1. 读 `config/heroes.yaml` 里的 `account_id`（默认 `181869781`，允许 yaml 覆盖）。
2. `GET /players/{id}/recentMatches` → 最近 20 场摘要。
3. `GET /players/{id}/matches` 带 `limit=<baseline-limit>` 和多个 `project` 参数
   （`project=gold_per_min&project=xp_per_min&project=last_hits&project=denies&project=lane_role&project=hero_damage&project=tower_damage&project=hero_healing&project=level&project=leaver_status`），
   结果原样写 `data/baseline/matches_index.json`（含 `fetched_at`、`account_id`、`matches` 三个键）。
   **已验证**：`project` 参数生效，返回对象里会出现 `gold_per_min` 等字段。
4. `GET /players/{id}/heroes` → `data/baseline/heroes_index.json`（每项含 `hero_id`、`games`、`win`、`last_played`）。
5. 决定要拉详情的 match_id 集合 = `--match` 指定的（若有），否则 recentMatches 的前 `--limit` 个。
6. 对每个 match_id：若 `data/raw/{id}.json` 已存在且对应 index 记录 `parsed == true` 且没有 `--force`，跳过（不发请求）；否则 `GET /matches/{id}` 写入 `data/raw/{id}.json`。
7. 解析状态判定**写死**为：
   ```python
   def is_parsed(match: dict) -> bool:
       return match.get("version") is not None and bool(match.get("od_data", {}).get("has_parsed"))
   ```
8. `--request-parse`：对集合中 `parsed == false` 的比赛 `POST /request/{match_id}`，把返回的 `job.jobId` 记进 index。
   **幂等要求**：若该 match 的 index 记录里已有 `parse_requested_at` 且距今 < 30 分钟，跳过，不重复提交（除非 `--force`）。
9. `--poll-parse`：在 `--poll-timeout` 秒内轮询，每 60 秒一轮，**通过重新 `GET /matches/{id}` 回查 `is_parsed()` 判断**（不要只看 `/request/{jobId}`，因为任务完成后 job 记录会消失）。解析成功则覆盖写 `data/raw/{id}.json` 并更新 index。超时则记录 `parse_timeout: true`，正常退出（退出码 0），不算失败。
10. 写 `data/index.json`。

`data/index.json` 结构（严格照此）：

```json
{
  "account_id": 181869781,
  "updated_at": "2026-08-25T13:20:00+08:00",
  "matches": {
    "8963141125": {
      "match_id": 8963141125,
      "start_time": 1787581818,
      "start_time_local": "2026-08-24 22:30",
      "hero_id": 85,
      "hero_name": "Undying",
      "win": true,
      "duration": 2938,
      "game_mode": 22,
      "lobby_type": 0,
      "parsed": false,
      "raw_path": "data/raw/8963141125.json",
      "raw_fetched_at": "2026-08-25T13:20:00+08:00",
      "parse_requested_at": "2026-08-25T12:56:26+08:00",
      "parse_job_id": 487515480,
      "parse_timeout": false,
      "extracted": false,
      "slim_path": null,
      "reviewed": false,
      "ledger_path": null
    }
  }
}
```

- 已有记录的 `extracted` / `reviewed` / `ledger_path` 字段在重跑 sync 时**必须保留**，不许被重置。
- 胜负判定：`win = (player_slot < 128) == radiant_win`。
- `start_time_local` 用本机时区格式化为 `"%Y-%m-%d %H:%M"`。

结束时向 stdout 打印一张摘要表：match_id / 时间 / 英雄 / 胜负 / 时长 / parsed，以及一行 `真实网络请求数: N`。

## 7. `scripts/baselines.py`

**纯计算，不联网。** 读 `data/baseline/matches_index.json`，产出 `data/baseline/personal.json`。

只统计 `leaver_status == 0` 且 `duration >= 900` 的比赛（排除挂机局与秒退局；这个过滤条件必须写成注释说明理由）。

胜负同样用 `win = (player_slot < 128) == radiant_win` 推。

产出结构：

```json
{
  "generated_at": "...",
  "source": "data/baseline/matches_index.json",
  "sample_total": 187,
  "overall": {
    "games": 187, "wins": 96, "winrate": 0.513,
    "gold_per_min": {"n":187,"median":..., "p25":..., "p75":...},
    "xp_per_min": {...}, "last_hits": {...}, "kda_ratio": {...},
    "deaths": {...}, "duration_min": {...}
  },
  "by_hero": {
    "85": {
      "hero_id": 85, "hero_name": "Undying",
      "games": 12, "wins": 7, "winrate": 0.583,
      "all":  {"gold_per_min": {...}, "xp_per_min": {...}, "last_hits": {...}, "deaths": {...}, "kda_ratio": {...}, "duration_min": {...}},
      "wins_only":   {同上},
      "losses_only": {同上},
      "split_note": "样本不足" | null
    }
  }
}
```

- 每个指标块的结构固定为 `{"n": int, "median": float|null, "p25": float|null, "p75": float|null}`；`n < 3` 时 median/p25/p75 一律为 `null`（不是 0，不是猜的数）。
- `wins_only` / `losses_only` 任一边 `n < 3` 时，`split_note` 写 `"样本不足"`。**这是 CLAUDE.md Hard Rule 4 的落地，不许省。**
- 中位数与分位数自己用 `statistics` 标准库算，不要引入 numpy。
- `kda_ratio = (kills + assists) / max(deaths, 1)`。

## 8. `config/heroes.yaml`

```yaml
account_id: 181869781

# 核心装追踪表。item key 用 OpenDota /constants/items 的 key（英文小写下划线）。
# 这是起始值，不是权威，使用者跑几场后自行修正。
heroes:
  axe:            {hero_id: 2,   display: 斧王,   core_items: [phase_boots, blade_mail, blink]}
  tidehunter:     {hero_id: 29,  display: 潮汐,   core_items: [hood_of_defiance, blink, black_king_bar]}
  undying:        {hero_id: 85,  display: 尸王,   core_items: [helm_of_the_dominator, pipe, ultimate_scepter]}
  mars:           {hero_id: 129, display: 马尔斯, core_items: [platemail, blink, black_king_bar]}
  legion_commander: {hero_id: 104, display: 军团, core_items: [phase_boots, blink, black_king_bar]}
  broodmother:    {hero_id: 61,  display: 蜘蛛,   core_items: [phase_boots, hurricane_pike, radiance]}
  lycan:          {hero_id: 77,  display: 狼人,   core_items: [necronomicon, power_treads, ultimate_scepter]}
  meepo:          {hero_id: 82,  display: 米波,   core_items: [diffusal_blade, blink, monkey_king_bar]}
  centaur:        {hero_id: 96,  display: 半人马, core_items: []}   # 待使用者补充
```

**你必须用 `.cache/constants_items.json` 和 `.cache/constants_heroes.json` 逐个校验上面的 item key 和 hero_id 是否真实存在**（先跑一次 `python3 -c` 拉 constants 或直接跑 sync）。**校验不通过的必须改成真实存在的 key，并在 yaml 里用行内注释标注「Claude 契约给的 key 有误，已修正为 X」。** 不要沉默地保留错的 key。`centaur` 的 `core_items` 保持空数组。

## 9. `scripts/extract.py`

**纯计算，禁止联网**（只允许通过 `od_client.constants()` 读**本地缓存**；若缓存缺失才允许拉一次 constants，其余一律不联网）。

CLI：`python3 scripts/extract.py [--match ID ...] [--all] [--force]`
默认：抽取 `data/index.json` 里所有 `raw` 已存在的比赛。

输入 `data/raw/{id}.json` + `data/baseline/personal.json` + `config/heroes.yaml`
输出 `data/slim/{id}.json`，**每个文件必须 < 10KB**（超了要打 warning 并裁掉最长的数组：把每分钟数组降采样到每 2 分钟）。

### slim JSON 结构（严格照此，字段名一个都不许改）

```json
{
  "schema_version": "0.1",
  "match_id": 8963141125,
  "data_quality": "parsed",
  "generated_at": "...",
  "start_time": 1787581818,
  "start_time_local": "2026-08-24 22:30",
  "duration_sec": 2938,
  "duration_min": 49.0,
  "patch": 60,
  "game_mode": 22,
  "lobby_type": 0,
  "radiant_win": true,
  "missing_fields": ["gold_t", "purchase_log", "teamfights"],

  "me": {
    "hero_id": 85,
    "hero_name": "Undying",
    "hero_display": "尸王",
    "is_radiant": true,
    "win": true,
    "player_slot": 0,
    "rank_tier": 44,
    "lane_role": null,
    "lane_role_name": "lane_unknown",
    "level": 25,
    "kills": 13, "deaths": 11, "assists": 25,
    "kda_ratio": 3.45,
    "gold_per_min": 561, "xp_per_min": 942,
    "last_hits": 206, "denies": 12,
    "net_worth": 24000,
    "hero_damage": 35187, "tower_damage": 826, "hero_healing": 6525,
    "final_items": [{"key":"blink","display":"跳刀"}],
    "neutral_item": {"key":"...","display":"..."},
    "aghanims_scepter": 0, "aghanims_shard": 1,
    "benchmarks": {"gold_per_min":{"raw":561,"pct":0.931,"pct_bracket":0.936}, "...": {}},
    "ability_upgrades": [{"level":1,"ability_id":5442,"ability_name":"undying_decay"}]
  },

  "baseline": {
    "source": "data/baseline/personal.json",
    "hero_games": 12, "hero_winrate": 0.583,
    "hero_median": {"gold_per_min": 480, "xp_per_min": 620, "last_hits": 150, "deaths": 9, "kda_ratio": 2.4},
    "hero_wins_median": {"...": 0},
    "hero_losses_median": {"...": 0},
    "split_note": null,
    "sample_warning": "同英雄样本 12 场，达到模式认定门槛" | "同英雄样本 2 场，样本不足，仅可描述事实"
  },

  "timeline": {
    "available": true,
    "gold_t_at": {"10": 3800, "15": 6100, "20": 8900, "25": 11200, "30": 13500},
    "xp_t_at":   {"10": 4200, "...": 0},
    "lh_t_at":   {"10": 42,  "...": 0},
    "gold_t": [0, 200, 480],
    "xp_t": [],
    "lh_t": [],
    "stall_windows": [
      {"start_min": 14, "end_min": 21, "my_gpm_in_window": 210,
       "ref_gpm": 480, "pct_of_ref": 0.44,
       "ref_source": "本人该英雄历史 GPM 中位数"}
    ]
  },

  "items_timeline": {
    "available": true,
    "core_items": [{"key":"blink","display":"跳刀","time_sec":1180,"time_min":19.7,"bought":true}],
    "missing_core_items": [{"key":"black_king_bar","display":"黑王杖"}],
    "first_10_purchases": [{"key":"tango","display":"树","time_sec":-89}]
  },

  "teamfights": {
    "available": true,
    "total": 12,
    "participated": 9,
    "participation_rate": 0.75,
    "participation_rule": "团战时间窗内 damage>0 或 deaths>0 记为参与",
    "early_deaths": 4,
    "early_death_rule": "团战 start 后 3 秒内死亡记为早死",
    "net_gold": -1200,
    "per_fight": [{"start_min":12.5,"end_min":13.2,"my_deaths":1,"my_damage":2400,"my_gold_delta":-150,"early_death":true}]
  },

  "lane_matchup": {
    "available": false,
    "reason": "lane_role 未知（未解析）",
    "my_lane_role": null,
    "opponent": null
  },

  "team_economy": {
    "available": true,
    "my_team_is_radiant": true,
    "gold_adv_t": [0, -120, -400],
    "xp_adv_t": [],
    "gold_adv_at": {"10": -800, "15": -1500, "20": -2400, "25": 100, "30": 3000},
    "xp_adv_at": {"10": 0},
    "max_deficit": {"minute": 22, "gold": -4200},
    "max_lead": {"minute": 45, "gold": 12000},
    "final_networth": {"mine": 24000, "my_team": 98000, "enemy_team": 76000}
  },

  "win_probability_proxy": {
    "available": true,
    "disclaimer": "本地代理模型（proxy），非 Valve 官方预测；未经校准的启发式，只用于定位局势拐点，不得当作真实胜率引用",
    "formula": "p = 1 / (1 + exp(-(0.85*gold_adv + 0.55*xp_adv) / (2500 + 95*minute)))",
    "curve": [{"minute": 0, "p": 0.5}, {"minute": 1, "p": 0.48}],
    "trough": {"minute": 22, "p": 0.19},
    "peak": {"minute": 45, "p": 0.93},
    "final": {"minute": 49, "p": 0.95},
    "crossings": [{"minute": 26, "from": "below_50", "to": "above_50"}]
  },

  "all_players": [
    {"player_slot":0,"is_radiant":true,"is_me":true,"hero_id":85,"hero_name":"Undying",
     "lane_role":null,"kills":13,"deaths":11,"assists":25,
     "gold_per_min":561,"xp_per_min":942,"last_hits":206,"net_worth":24000,
     "hero_damage":35187,"benchmark_gpm_pct":0.931}
  ],

  "notes": ["未解析：缺少 gold_t / purchase_log / teamfights，本文件为降级数据"]
}
```

### 各块的计算规则

1. **`data_quality`**：`is_parsed()` 为真 → `"parsed"`；否则 `"unparsed_degraded"`，且 `missing_fields` 列出真实缺失的字段名，`notes` 加一条中文说明。
2. **降级时**：`timeline` / `items_timeline` / `teamfights` / `team_economy` / `win_probability_proxy` 的 `available` 一律 `false`，其余子字段为 `null` 或空数组。**绝对不许用 `gold_per_min * minute` 之类的方式伪造时间轴。** 这是 CLAUDE.md Hard Rule 6。
3. **`lane_role_name`**：`{1:"safe_lane", 2:"mid_lane", 3:"off_lane", 4:"jungle"}`；为 `null` 时写 `"lane_unknown"`，且 `lane_matchup.available = false`。
4. **`lane_matchup`**（仅当我方与敌方都有 `lane_role` 时可用）：找敌方同 `lane_role` 的玩家，输出 `{"hero_name":..., "gold_t_at":{"10":...}, "gold_diff_at_10": mine-theirs, "gold_diff_at_20": ...}`。找不到唯一对位则 `available=false`，`reason` 写清楚。
5. **`stall_windows`（经济停滞窗口）** —— 算法写死并在代码里注释：
   - 用 `gold_t` 逐分钟差分得到每分钟净增金；
   - 参考斜率 `ref_gpm` = 本人该英雄历史 GPM 中位数（来自 `personal.json` 的 `by_hero[hero].all.gold_per_min.median`）；若该值为 `null`（样本 <3），退回 `overall.gold_per_min.median`；若仍为 `null` 则本块输出空数组并在 `notes` 说明；
   - 找出所有「连续 ≥3 分钟、窗口内平均每分钟净增金 < `ref_gpm * 0.6`」的最长不重叠区间，最多输出 3 段，按 `pct_of_ref` 升序（最差的排前面）；
   - 只统计 5 分钟之后的区间（开局本来就低）。
6. **`core_items`**：从 `purchase_log`（元素形如 `{"time": int, "key": str}`）里取 `config/heroes.yaml` 中该英雄的 `core_items`，记录**首次**购买时间。yaml 里没配该英雄（如 centaur 空数组）时 `core_items` 为空数组，`missing_core_items` 为空数组，并在 `notes` 加一条「该英雄未配置核心装」。
7. **`teamfights`**：按契约里给出的 `participation_rule` 与 `early_death_rule` 实现，规则字符串必须原样写进输出。`teamfights[].players` 数组的下标与 `match["players"]` 的下标一一对应，用我的下标取自己的数据。`early_death` 判定用该玩家在这场团战里的 `deaths > 0` 且 `deaths_pos` 无法给出精确时间时——**OpenDota 的 teamfight player 对象没有逐次死亡时间戳**，因此 `early_deaths` 的定义降级为「该团战内我死亡 ≥1 次且该团战持续 ≤ 8 秒」，并把 `early_death_rule` 字符串相应改成这个真实实现的描述。**不许写一个实现不了的规则然后假装实现了。**
8. **`team_economy`**：`radiant_gold_adv` 是「天辉视角」的每分钟数组。若我方是夜魇，`gold_adv_t = [-x for x in radiant_gold_adv]`。`gold_adv_at` 取分钟 10/15/20/25/30/35/40（超出时长的键不输出）。
9. **`win_probability_proxy`**：按契约里给出的 formula 实现，逐分钟算。`crossings` 记录曲线穿过 0.5 的分钟。`disclaimer` 与 `formula` 字符串原样输出，**不许改写、不许删**。
10. **`benchmarks`**：原样搬运，float 保留 3 位小数。
11. **`ability_upgrades`**：用 `constants("abilities")` 把 ability_id 映射成名字；映射不到就写 `f"ability_{id}"`，不要留空。
12. **所有 float 保留 3 位小数**，避免 slim 文件被浮点噪声撑大。
13. 抽取成功后回写 `data/index.json` 的 `extracted: true` 和 `slim_path`。

## 10. 验收标准

- [ ] `python3 scripts/sync.py --limit 20 --request-parse` 跑通，退出码 0，`data/index.json` 生成且 20 场记录齐全
- [ ] 再跑一次 `python3 scripts/sync.py --limit 20 --request-parse`，stderr 里的 `[od]` 行数明显少于第一次（幂等生效），且 `extracted` 字段未被重置
- [ ] `data/baseline/matches_index.json`、`data/baseline/heroes_index.json` 存在且非空
- [ ] `python3 scripts/baselines.py` 跑通，`data/baseline/personal.json` 里 `by_hero["85"]`（Undying）存在且 `games > 0`
- [ ] `python3 scripts/extract.py --all` 跑通，`data/slim/` 下三场 8963141125 / 8962919784 / 8441439741 的文件都存在
- [ ] 每个 slim 文件 < 10KB（`ls -l` 验证）
- [ ] 三场当前均未解析 → 三个 slim 文件的 `data_quality` 都必须是 `"unparsed_degraded"`，且 `timeline.available` / `teamfights.available` / `win_probability_proxy.available` 全部为 `false`，**没有任何伪造的时间轴数字**
- [ ] `config/heroes.yaml` 里所有 item key 与 hero_id 都能在 `.cache/constants_*.json` 里查到（校验脚本见下）
- [ ] `git status --short` 只出现白名单内的文件 + `data/`、`.cache/` 下的生成物

## 11. 验证命令（你必须逐条跑并把输出记进状态文件）

```bash
python3 scripts/sync.py --limit 20 --request-parse
python3 scripts/sync.py --limit 20 --request-parse
python3 scripts/baselines.py
python3 scripts/extract.py --all
ls -l data/slim/
python3 - <<'PY'
import json,glob,os
for f in sorted(glob.glob("data/slim/*.json")):
    d=json.load(open(f))
    print(os.path.basename(f), os.path.getsize(f), d["data_quality"],
          "tl",d["timeline"]["available"], "tf",d["teamfights"]["available"],
          "wp",d["win_probability_proxy"]["available"], "hero",d["me"]["hero_name"],
          "win",d["me"]["win"])
PY
python3 - <<'PY'
import json,yaml
items=json.load(open(".cache/constants_items.json"))
heroes=json.load(open(".cache/constants_heroes.json"))
hid={int(k):v["localized_name"] for k,v in heroes.items()}
cfg=yaml.safe_load(open("config/heroes.yaml"))
bad=[]
for k,v in cfg["heroes"].items():
    if v["hero_id"] not in hid: bad.append(("hero_id",k,v["hero_id"]))
    for it in v.get("core_items") or []:
        if it not in items: bad.append(("item",k,it))
print("BAD:",bad if bad else "none")
PY
git status --short
```

## 12. 状态文件

`.ai/kimi/state/T2-pipeline.md`。动手前先写计划与 `status: in_progress`；每完成一个脚本就更新已完成/正在做/下一步/改动文件/验证结果；遇阻塞记录阻塞点与最小下一步，不要隐瞒未完成部分。
