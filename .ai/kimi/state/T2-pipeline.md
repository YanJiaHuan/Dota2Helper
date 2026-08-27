# T2-pipeline 状态

- status: done
- 任务：实现 V0.1 数据管道：`scripts/od_client.py` / `scripts/sync.py` / `scripts/baselines.py` / `scripts/extract.py` + `config/heroes.yaml` + `.gitignore`

## 改动的文件（全部在白名单内）

- `.gitignore`（新建，按契约 §4 原文）
- `scripts/od_client.py`（新建）：节流 1.2s、429/5xx 指数退避 2/4/8/16 最多 4 次、constants 缓存 7 天、请求日志 `[od]` 打到 stderr、`request_count` 计数
- `scripts/sync.py`（新建）：CLI 齐全；幂等（已解析+raw 存在则跳过；解析请求 30 分钟冷却）；`extracted`/`reviewed`/`ledger_path` 重跑保留；结尾摘要表 + 真实网络请求数
- `scripts/baselines.py`（新建）：纯计算；过滤 `leaver_status==0 且 duration>=900`（注释写明理由）；n<3 时 median/p25/p75 为 null；split_note 落地 Hard Rule 4
- `scripts/extract.py`（新建）：纯计算（仅 constants 本地缓存）；slim 结构按契约 §9；降级时不伪造任何时间轴；10KB 上限 + 降采样兜底
- `config/heroes.yaml`（新建）：全部 9 个 hero_id 与 15 个 item key 经 `.cache/constants_*.json` 逐个校验，**全部存在，无需修正**；centaur 保持空数组
- `data/**`、`.cache/**`（运行生成物）
- `.ai/kimi/state/T2-pipeline.md`（本文件）

## 与契约的偏差（2 处，均为实测推翻契约假设后的最小修正）

1. **sync.py 的 project 参数**：契约列了 10 个 project 字段。实测（2026-08-25）`/players/{id}/matches` 传了 `project` 后**只返回投影字段**，`hero_id`/`kills`/`deaths`/`assists` 不会默认返回，而 baselines.py 需要它们。已在 `PROJECT_FIELDS` 追加 `hero_id, kills, deaths, assists, start_time`（追加，不删减），代码里有注释。
2. **extract.py 技能名映射**：契约 §9.11 说用 `constants("abilities")` 建 id→name 索引。实测该端点返回 200 但**条目里没有 `id` 字段**（如 undying_decay 条目只有 dname/attrib 等），无法建索引。改用 `/constants/ability_ids`（`{"5442": "undying_decay"}` 形式），已验证 5442 → undying_decay 正确。`abilities` 端点的容错逻辑保留在 od_client。

## 验证结果（契约 §11 逐条）

1. `python3 scripts/sync.py --limit 20 --request-parse`：退出码 0，`真实网络请求数: 43`（3 索引 + 20 详情 + 20 解析请求），`data/index.json` 20 场齐全，摘要表正常
2. 第二次同命令：`真实网络请求数: 23`（3 索引 + 20 详情重查，20 个解析请求全部因 30 分钟冷却跳过）→ 幂等生效
3. `data/baseline/matches_index.json`（200 场，含 fetched_at/account_id/matches）、`heroes_index.json`（127 英雄）存在且非空
4. `python3 scripts/baselines.py`：200 场 → 有效 199 场（排除 1 场挂机/秒退），总胜率 111/199=0.558，34 个英雄；`by_hero["85"]` = Undying，games=20，winrate=0.7，gpm median=490.0
5. `python3 scripts/extract.py --all`：抽取 20 场，三场目标 8963141125 / 8962919784 / 8441439741 全部产出；再跑一次无 `--force` → `抽取 0 场，幂等跳过 20 场`
6. `ls -l data/slim/`：20 个文件全部 < 10KB（最小 7971 B，最大 8476 B）
7. 降级校验脚本输出（节选，20 行全部同构）：
   `8963141125.json 8286 unparsed_degraded tl False tf False wp False hero Undying win True`
   `8962919784.json 8113 unparsed_degraded tl False tf False wp False hero Centaur Warrunner win True`
   `8441439741.json 8285 unparsed_degraded tl False tf False wp False hero Undying win False`
   三场当前均未解析 → 全部 `unparsed_degraded`，timeline/teamfights/win_probability_proxy 的 available 全为 false，timeline 数组为空、`gold_t_at` 等为 null，**无任何伪造时间轴**。missing_fields 如实列出 8 个缺失字段，notes 有中文降级说明
8. heroes.yaml 校验脚本输出：`BAD: none`
9. 第三次 sync（extract 之后）：`extracted: true` / `slim_path` 全部保留未被重置（20/20）
10. `git status --short -uall`：仅 `.ai/`（state/tasks/RUNS）、`.gitignore`、`CLAUDE.md`、`PROJECT_BRIEF.md`、`PROJECT_PLAN.md`、`config/`、`data/`（不含 raw，已确认 `git check-ignore` 命中 `data/raw/`、`.cache/`、`.ai/kimi/logs/`）、`scripts/`；无白名单外文件
11. slim 抽查（8963141125）：top-level 23 个键与契约一致；me.final_items 装备 key/display 正常；benchmarks 含 raw/pct/pct_bracket；ability_upgrades 映射出真名（undying_decay 等）；baseline.hero_median 来自 personal.json；all_players 10 人、is_me 正确；lane_matchup.available=false 且 reason="lane_role 未知（未解析）"

## 待 Claude 审查时注意

- `--poll-parse` 逻辑已实现（回查比赛本身判断，非 job 端点；超时记 parse_timeout:true 且退出码 0）但**未实跑验证**——解析何时完成不可控，未等待
- 解析完成后应重跑 `sync.py`（让 parsed 翻 true）→ `extract.py --force`（重抽为 parsed 版 slim）
- 阻塞：无
