# TASK T1-docs — 生成 CLAUDE.md 与 PROJECT_PLAN.md

你是 Kimi Code，作为外部执行 worker。Claude Code 是任务所有者与最终审查者。
仓库根目录：/Users/yan/Desktop/workspace/Gamer/Dota2Helper

## 1. 目标

产出两个 Markdown 文档，**只写这两个文件，不要写任何代码**：

1. `CLAUDE.md` —— 本仓库的 AI 协作约定（每次会话自动进上下文，必须简洁、可执行、无废话）
2. `PROJECT_PLAN.md` —— 基于 `PROJECT_BRIEF.md` 的分阶段实施计划

## 2. 必读上下文

- `PROJECT_BRIEF.md`（仓库根目录，务必完整读完，这是需求唯一来源）
- 本任务文件第 4 节给出的「已验证事实」——这些是 Claude 用真实 API 请求验证过的，**优先级高于 PROJECT_BRIEF.md 中的任何描述**

## 3. 允许改动的范围

- 创建 `CLAUDE.md`
- 创建 `PROJECT_PLAN.md`
- 不得创建/修改/删除任何其他文件
- 不得运行 git commit / git push / git reset / git clean / sudo / rm -rf
- 不得联网

## 4. 已验证事实（Claude 于 2026-08-25 用真实请求验证，必须写进文档）

### 4.1 API 连通性
- `GET https://api.opendota.com/api/players/181869781/recentMatches` → HTTP 200，返回 20 条，无需 API key。
- `GET https://api.opendota.com/api/matches/{match_id}` → HTTP 200。
- `POST https://api.opendota.com/api/request/{match_id}` → HTTP 200，返回 `{"job":{"jobId":<int>}}`。
- `GET https://api.opendota.com/api/request/{jobId}` → 任务仍在队列时返回 job 对象（含 `attempts`、`next_attempt_time`）；任务完成后该 job 记录消失。**因此不能只靠 job 端点判断成功，必须回查比赛本身。**
- `GET https://api.opendota.com/api/constants/heroes` → HTTP 200，127 个英雄，key 是 hero_id 字符串，值含 `localized_name`、`roles`。

### 4.2 解析状态判定（重要修正）
比赛 JSON 有两个可用于判定解析状态的字段：
- `version`：`null` = 未解析
- `od_data`：例如 `{"has_api": true, "has_gcdata": true, "has_parsed": false, "has_archive": false}`

**判定规则写死为：`parsed == (match.get("version") is not None) and match.get("od_data", {}).get("has_parsed", False)`**，两者都要看。

### 4.3 该账号当前的真实数据状态（这是 V0.1 最大的风险，必须在计划里显式处理）
`players/181869781/recentMatches` 返回的 20 场比赛，**`version` 全部为 `null`，即全部未解析**。
最近三场（V0.1 的数据来源）：

| match_id | 时间 | 英雄 | 结果 | 时长 | 解析状态 |
|---|---|---|---|---|---|
| 8963141125 | 2026-08-24 22:30 | Undying (hero_id 85) | 胜 | 49.0 min | 未解析，已提交解析请求 |
| 8962919784 | 2026-08-24 20:51 | Centaur Warrunner (hero_id 96) | 胜 | 30.4 min | 未解析，已提交解析请求 |
| 8441439741 | 2025-08-31 21:22 | Undying (hero_id 85) | 负 | 69.2 min | 未解析，已提交解析请求，**回放可能已过期** |

注意：使用者自称主玩三号位，但最近三场是 Undying / Centaur / Undying，`recentMatches` 的 `lane_role` 字段为 `null`（未解析时拿不到分路）。**不要在文档里假设分路已知。**

### 4.4 未解析比赛里仍然可用的字段（Claude 实测 8963141125）
即使 `version == null`，`GET /matches/{id}` 的 player 对象里**仍然有**：
`benchmarks`（含 gold_per_min / xp_per_min / kills_per_min / deaths_per_min / assists_per_min / last_hits_per_min 等，每项含 `raw`、`pct`、`pct_bracket`）、`ability_upgrades_arr`（20 个 ability id 的数组）、`kills/deaths/assists`、`item_0..item_5`、`net_worth`、`gold_per_min`、`xp_per_min`、`hero_damage`、`tower_damage`、`hero_healing`、`last_hits`、`denies`、`level`、`isRadiant`、`win`、`rank_tier`、`hero_variant`、`aghanims_scepter`、`aghanims_shard`、`permanent_buffs`。

未解析时**没有**：`gold_t`、`xp_t`、`lh_t`、`purchase_log`、`teamfights`、`radiant_gold_adv`、`radiant_xp_adv`、`lane_role`、`lane_efficiency_pct`、`obs_log`、`kills_log`。

### 4.5 「大老师胜率预测」的真实情况（必须如实写进文档）
**OpenDota API 不提供 Valve 客户端里的那条胜率预测曲线，任何端点都没有这个字段。**
可行的替代是：用 `radiant_gold_adv` / `radiant_xp_adv` / 比赛时间自建一个逻辑回归代理模型，输出每分钟的估计胜率曲线。
文档里必须把它标注为 **「本地代理模型（proxy），非 Valve 官方预测」**，并要求任何引用它的分析输出都带这个标注。这条属于 PROJECT_BRIEF.md §10「禁止编造基线数字」的直接应用。

### 4.6 dashboard 的硬性技术约束（对 PROJECT_BRIEF.md §7 的修正）
PROJECT_BRIEF.md 要求 `open dashboard/index.html` 直接可看。
**在 macOS 的 Chrome / Safari 下，`file://` 协议的页面用 `fetch()` 读取同目录 `data.json` 会被 CORS 策略拦截，页面会空白。**
因此约定：`build_dashboard.py` 产出的是 `dashboard/data.js`，内容形如 `window.DOTA_DATA = { ... };`，由 `index.html` 用 `<script src="data.js"></script>` 同步加载。**不使用 fetch，不使用 XHR，不需要起服务器。**
Chart.js 必须 vendor 到 `dashboard/vendor/chart.min.js`，不用 CDN（离线可用）。

### 4.7 分析用的 AI 是「隔离的 Claude Code subagent（sonnet 模型）」
本机**没有安装 `claude` CLI**（`which claude` 为空）。因此分析环节不是一个可以被 shell 调用的脚本，而是：
- `scripts/build_analysis_input.py` 生成一个**自包含的分析输入包** `data/analysis_input/{match_id}.md`（含指标、基线、分析框架、输出格式要求）；
- 由 Claude Code 会话派生一个隔离的 sonnet subagent，只喂这一个包，subagent 产出 `ledger/{date}-{match_id}.md`；
- subagent 不联网、不读 `data/raw/`、不读仓库其他文件。
文档里按这个事实描述，**不要写「运行 claude -p」这类本机不存在的命令**。

## 5. `CLAUDE.md` 的具体要求

目标读者是每次新开会话的 Claude Code。要求：**中文、300 行以内、全是可执行约定，不要复述 PROJECT_BRIEF.md 的全文**。必须包含以下小节：

1. **项目一句话定位** —— 单人本地的 Dota 2 上分分析台账；唯一目标是提高天梯胜率。
2. **使用者档案** —— 用表格：OpenDota account_id `181869781`；分段传奇三（约一年前）；主玩三号位；三号位英雄池 Undying / Axe / Tidehunter / Mars / Legion Commander / Broodmother；副玩中单 Lycan / Meepo；断层期 2025-08 → 2026-08，跨 7.40 / 7.41；当前版本 7.41e。并写明「断层期含义：旧版本肌肉记忆，凡是『旧版本对、新版本错』的行为要显式标出」，列出已知重大变动（命石全移除、天赋不消耗技能点、先天技能按英雄等级成长、刷新球不再刷新装备CD、一级中立装 0:00 开始掉）。
3. **目录职责表** —— 谁能读写什么。特别写死：**Claude Code 禁止读 `data/raw/`**；分析只读 `data/slim/` 和 `data/analysis_input/`。
4. **不可违背的规则（Hard Rules）** —— 直接落地 PROJECT_BRIEF.md §5 与 §10：
   - 每条建议必须挂基线，基线优先级：本人同英雄历史中位数 > 本人赢局 vs 输局分裂对比 > OpenDota `benchmarks` 的 `pct` > `itemPopularity`
   - 输出格式强制为 `[维度] 观测值 | 基线 | 差距 | 可控性 | 下一把怎么做`
   - 区分可控 / 不可控，只对可控项给建议
   - 样本门槛：单场只描述事实+对比基线，不下结论；模式认定需同英雄 ≥5 场或同分路 ≥10 场
   - 禁止从数字倒推心理活动；原因不明标 `原因待确认`
   - 禁止编造基线数字；禁止把未解析比赛纳入分析；禁止跨场推断进单场复盘；禁止把分析写成教学文章；禁止引入 MCP server 拉数据
5. **数据与解析约定** —— 抄进 4.1 / 4.2 / 4.4 的事实，写明解析门槛与未解析比赛的处理方式（跳过，或走明确标注的降级模式，但降级模式产出的文件必须在头部写 `data_quality: unparsed_degraded`）。
6. **胜率曲线的诚实性约定** —— 抄进 4.5。
7. **dashboard 约定** —— 抄进 4.6。
8. **AI 分析管线约定** —— 抄进 4.7。
9. **Kimi 协作约定** —— 一句话：代码与文档的生成交给 Kimi worker（协议见 `/Users/yan/Desktop/workspace/kimi-worker-kit/KIMI_WORKER.md`），Claude 负责设计、审查、返工；任务记录落在 `.ai/kimi/`。
10. **维护约定** —— CLAUDE.md 何时需要更新（新增脚本 / 新增硬性规则 / API 事实被推翻时），以及「更新时必须同步更新 PROJECT_PLAN.md 的阶段状态」。

### 语气与格式硬要求
- 全中文，术语（字段名、端点、文件名）保留英文原文
- 用表格和短列表，不要长段落
- 不要出现「本项目旨在」「我们将会」这类空话
- 每一条规则都要是一个可以被检查是否违反的具体断言

## 6. `PROJECT_PLAN.md` 的具体要求

必须包含：

1. **现状快照** —— 仓库当前只有 `PROJECT_BRIEF.md` 和 `README.md`；**PROJECT_BRIEF.md §11 声称已有的 `scripts/recent.py` 在仓库和整个 workspace 里都不存在（Claude 已 find 确认）**，所以 `sync.py` 必须从零写。这一条必须写进计划，它推翻了简报的一个前提。
2. **V0.1 里程碑定义（本次要交付的东西）** —— 验收标准要写成可以逐条打勾的形式：
   - M0-1 打通 OpenDota，拉取 account_id 181869781 的比赛记录，`data/index.json` 正确记录每场的解析状态
   - M0-2 对最近三场（8963141125 / 8962919784 / 8441439741）抽取出 slim JSON
   - M0-3 生成 `dashboard/`，macOS 上双击 `index.html` 直接能看到精简后的比赛数据
   - M0-4 跑通「隔离 sonnet subagent 分析一场比赛」的管线，产出 `ledger/*.md`，内容回答「我做好哪些点能翻盘」，且结合胜率代理曲线与双方经济差
   - 每条都要写「验收命令 / 验收动作」
3. **V0.1 的已知风险与应对** —— 至少覆盖：
   - R1 三场比赛全部未解析（当前事实）。应对：已提交解析请求；若 T+N 分钟内未完成，走降级模式（只用 4.4 列出的字段），产出文件标 `data_quality: unparsed_degraded`，并在 dashboard 与 ledger 里显著标注「本次分析缺少时间轴数据」
   - R2 8441439741 是一年前的比赛，Valve 回放可能已过期，解析请求可能永久失败。应对：明确降级，不阻塞交付
   - R3 使用者主玩三号位，但最近三场英雄/分路不一定是三号位；未解析时 `lane_role` 为 null。应对：分路未知时不做三号位专用指标，标 `lane_unknown`
   - R4 胜率预测曲线无官方数据源（见 4.5）
   - R5 OpenDota 限流 60 次/分钟；sync 必须自带节流
4. **后续阶段（V0.2+）** —— 按 PROJECT_BRIEF.md §9 的 P0–P4 展开，但要和 V0.1 的实际交付对齐（哪些在 V0.1 已部分完成、哪些留到后面），每个阶段写交付物 + 验收标准 + 依赖。
5. **需要使用者确认的问题清单** —— PROJECT_BRIEF.md §0 要求过。至少列出：三场比赛若始终无法解析是否接受降级分析；`config/heroes.yaml` 里 Centaur Warrunner 不在简报的英雄池中，核心装要不要补；ledger 输出语言（默认中文）；dashboard 是否需要 vendor Chart.js 到仓库（默认是）。
6. **阶段状态表** —— 一张表，列：阶段 / 状态（未开始 / 进行中 / 已交付 / 已验收）/ 最后更新日期。V0.1 各项初始状态填「进行中」。

## 7. 验收标准

- `CLAUDE.md` 存在，≤300 行，包含第 5 节列出的全部 10 个小节
- `PROJECT_PLAN.md` 存在，包含第 6 节列出的全部 6 个部分
- 两份文档里出现的所有 API 事实与第 4 节完全一致，**没有任何一条与第 4 节矛盾**
- 没有出现 `claude -p`、`fetch('data.json')`、`scripts/recent.py 已存在` 这三类错误陈述
- 除这两个文件外 `git status --short` 无其他新增/修改
- 没有编造任何本任务文件未提供的 API 字段名或基线数字

## 8. 验证命令

```bash
git status --short
wc -l CLAUDE.md PROJECT_PLAN.md
grep -n "claude -p" CLAUDE.md PROJECT_PLAN.md || echo "OK: no claude -p"
grep -n "fetch(" CLAUDE.md PROJECT_PLAN.md || echo "OK: no fetch"
grep -c "181869781" CLAUDE.md
```

## 9. 状态文件

写入 `.ai/kimi/state/T1-docs.md`。

Checkpoint 规则：
- 动手改文件前，先把计划和 `status: in_progress` 写进状态文件
- 每完成一个连贯单元（例如写完 CLAUDE.md），更新：已完成 / 正在做 / 下一步 / 改动的文件 / 验证结果
- 保持每次改动小，任何时刻仓库都处于可恢复状态
- 遇到阻塞：记录阻塞点和最小的下一步动作，不要隐瞒未完成的部分
