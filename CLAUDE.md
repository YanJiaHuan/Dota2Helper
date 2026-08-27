# CLAUDE.md — Dota2Helper AI 协作约定

## 1. 项目定位

单人本地的 Dota 2 上分分析台账。**唯一目标是提高使用者的天梯胜率。** 每一条输出都要能回答「这让我下一把打得更好了吗」，答不上来的功能砍掉。

## 1.5 输出语言（2026-08-25 定稿）

**工具产出的一切文字都是中文。** slim JSON、分析输入包、ledger 复盘、dashboard 界面、脚本控制台输出，全部中文。

保留英文原文的只有两类，它们是**键不是文案**：
- 字段名与枚举值：`data_quality`、`lane_role`、`off_lane`、`match_id`、item key（`blink`）
- 术语缩写：`GPM`、`XPM`、`KDA`、`T1`–`T5`、`P90`

英雄 / 装备 / 技能的中文名**只有一个权威来源**：`data/lang/lexicon.json`，由 `scripts/build_lexicon.py`
从 Valve 官方 datafeed 拉取（见 §5.3）。取名一律调 `scripts/lexicon.py` 的
`hero_display / item_display / item_display_by_id / ability_display`。

**禁止在代码里手写任何名称映射表。** 「中英混用」这个 bug 就是这么来的：`extract.py` 曾有一个手写的、
**只覆盖一部分装备**的 `ITEM_DISPLAY_CN`，查不到就静默退回英文，于是一半中文一半英文。
现在的回退是**显式的**：中文缺失时返回 `英文名（词典缺中文名）`，彻底查不到才返回 `<未知装备_xxx>`——
无论哪种都能一眼看出是词典缺项，不会伪装成正常输出。

注意用官方名，不要用社区习惯叫法：hero 85 是 `不朽尸王` 不是「尸王」，
`black_king_bar` 是 `黑皇杖` 不是「黑王杖」。

历史记录：2026-08-25 曾按当时的要求把全部输出改成英文，同日使用者纠正为中文，已改回。
词典是那一轮的产物，在中文方案下继续用——它本来就是为了消灭中英混用而建的。

## 2. 使用者档案

| 项 | 值 |
|---|---|
| OpenDota account_id | `181869781` |
| 分段 | 传奇三（约一年前），刚回归，实际水平待重新校准 |
| 主玩位置 | 三号位（劣势路） |
| 三号位英雄池 | Undying / Axe / Tidehunter / Mars / Legion Commander / Broodmother |
| 副玩 | 中单：Lycan / Meepo |
| 断层期 | 2025-08 → 2026-08，跨越 7.40 / 7.41 两个大版本 |
| 当前版本 | 7.41e |

**断层期的含义**：使用者的肌肉记忆停留在旧版本。凡是「旧版本对、新版本错」的行为，分析时必须显式标出，这是高价值发现。

已知重大版本变动（分析时对照检查）：
- 命石（Facets）全部移除
- 天赋不再消耗技能点
- 先天技能改为按英雄等级成长
- 刷新球不再刷新装备 CD
- 一级中立装从 0:00 开始掉

**出装维度的口径**：只看散件没有分析价值（开局购买永远是树/护腕）。`extract.py` 输出 `major_items`（单价 ≥1400 金的成型装 + 时间点）、`first_major_item`、`major_items_before_25min`，出装节奏一律基于这几项判断。

## 3. 目录职责

| 路径 | 内容 | 谁能读写 |
|---|---|---|
| `config/heroes.yaml` | 每英雄追踪的核心装 / 关键技能。**目前是手写占位，未经胜率验证**，见文件头 NOTE | 脚本与 Claude 可读 |
| `data/lang/lexicon.json` | Valve 官方中英对照词典（英雄/装备/技能），命名的唯一权威 | `build_lexicon.py` 写，其余只读 |
| `data/baseline/personal.json` | 本人历史基线（T1/T2） | `baselines.py` 写 |
| `data/baseline/meta/{hero_id}.json` | 公开对局基线（T3/T4/T5） | `meta_baselines.py` 写 |
| `prompts/ANALYST_BRIEF.md` | **分析框架**：阶段问题、基线层级、输出契约。改分析质量先改这里 | Claude 维护 |
| `.ai/subagents/` | sonnet subagent 的任务状态与调研记录 | Claude 维护 |
| `scripts/` | 数据管道脚本 | 由 shell 执行 |
| `data/raw/` | 完整比赛 JSON（1–2MB/场，gitignore） | **Claude Code 禁止读**；只有脚本读写 |
| `data/slim/` | 抽取后的指标（几 KB/场，提交 git） | Claude 分析的唯一比赛数据源 |
| `data/analysis_input/` | 自包含分析输入包 `{match_id}.md` | 分析 subagent 的唯一输入 |
| `data/index.json` | match_id → 解析/抽取/复盘状态 | 脚本读写 |
| `ledger/` | `PATTERNS.md` + `{date}-{match_id}.md` 单场复盘 | Claude 写，核心资产 |
| `dashboard/` | 静态展示 | 生成物，不手改 |

硬性断言：
- Claude Code 不得打开 `data/raw/` 下任何文件。
- 分析只允许读 `data/slim/` 和 `data/analysis_input/`。
- `sync.py` 不做任何分析判断；`extract.py` 不联网、不做主观判断；dashboard 不做计算。
- **算术在 Python 里做完，subagent 只做判断。** 输入包里凡是「差距」必须是预先算好的数值，不许让模型现算。

## 4. 不可违背的规则（Hard Rules）

1. **每条建议必须挂基线，且必须写明基线的层级、来源、样本量。** 无基线不许输出。
   基线分五层（完整定义见 `prompts/ANALYST_BRIEF.md` §2，那份是给分析模型看的权威版）：

   | 层 | 是什么 | 来源 | 能证明什么 |
   |---|---|---|---|
   | T1 | 本人该英雄「赢局中位数 vs 输局中位数」分裂 | `data/baseline/personal.json` | 最强的因果**候选**。指标落在输局那一侧 = 全场最高价值的发现 |
   | T2 | 本人该英雄中位数（不足则退回总体中位数） | 同上 | 只能回答「这对他来说正常吗」 |
   | T3 | 该英雄的公开分位数曲线 | OpenDota `/benchmarks?hero_id=` | 他在所有玩这个英雄的人里排哪 |
   | T4 | **装备成型时间 → 胜率** | OpenDota `/scenarios/itemTimings?hero_id=` | 唯一一个**和胜负直接挂钩**的外部基线 |
   | T5 | 各阶段出装流行度 | OpenDota `/heroes/{id}/itemPopularity` | 只描述「大家在出什么」。**流行 ≠ 正确，永远不许说成「这样更好」** |

   同时适用时的优先级：**T1 > T2 > T4 > T3 > T5**。
   **没有样本量的比率不算基线。** 样本 <30 的比率必须当场标注 low sample。
2. **输出格式强制**：每条发现必须写成
   `[维度] 观测值 | 基线 | 差距 | 可控性 | 下一把怎么做`
3. **只对可控项给建议**。不可控项（队友、匹配运气）只记录，不进 `PATTERNS.md`。
4. **样本门槛**：单场复盘只描述事实 + 对比基线，不下结论；模式认定需同英雄 ≥5 场或同分路 ≥10 场，不足时写「样本不足，继续观察」。
5. **禁止从数字倒推心理活动或意图**。原因不明标 `原因待确认`，复盘文件保留 `## 我的补充` 区块给使用者手写，该栏优先级高于任何推断。
6. **禁止编造基线数字**。不许出现「跳刀标准时间是 15 分钟」这类无来源断言。
   现在这类问题有了真数据答案：T4 能给出「该英雄在第 N 分钟窗口拿到跳刀的那批对局，胜率 X%，样本 n」。
   工具内部为了给出可视化提示而设的阈值（例如「大件空档 ≥8 分钟标红」）**必须在出现的每一处显式标注「本工具设定的启发式阈值，不是数据结论」**，且不许被引用为「基线」。已落地位置：`build_analysis_input.py` 的 F.1 节、`dashboard/index.html` 的大件时间轴。
7. **禁止把未解析比赛纳入分析**（解析判定见 §5）。唯一例外是明确标注的降级模式（见 §5）。
8. **禁止在单场复盘里做跨场推断**，跨场模式只属于 `PATTERNS.md`。
9. **禁止把分析写成教学文章**。读者会玩 Dota，不解释基础概念。
10. **禁止引入 MCP server 拉数据**。数据一律经 `scripts/` 落盘。

## 5. 数据与解析约定（2026-08-25 实测验证）

OpenDota base URL：`https://api.opendota.com/api`，限流 60 次/分钟，公开端点无需 API key。

已验证的连通性事实：
- `GET /players/181869781/recentMatches` → 200，返回 20 条
- `GET /matches/{match_id}` → 200
- `POST /request/{match_id}` → 200，返回 `{"job":{"jobId":<int>}}`
- `GET /request/{jobId}` → 队列中返回 job 对象（含 `attempts`、`next_attempt_time`）；**任务完成后 job 记录消失**。因此不能只靠 job 端点判断成功，必须回查比赛本身
- `GET /constants/heroes` → 200，127 个英雄，key 为 hero_id 字符串，值含 `localized_name`、`roles`
- `GET /constants/ability_ids` → id→内部名映射。**注意里面混了一个非纯数字的 key（`"3060,1617"`）**，解析时要先 `isdigit()` 过滤，否则 `int()` 会崩

**解析状态判定（写死，不许改）**：

```
parsed == (match.get("version") is not None) and match.get("od_data", {}).get("has_parsed", False)
```

两个字段都要看：`version` 为 `null` = 未解析；`od_data.has_parsed` 为 False 也不算解析完成。

**未解析比赛里仍然可用的字段**（player 对象级）：
`benchmarks`（各项含 `raw`、`pct`、`pct_bracket`）、`ability_upgrades_arr`、`kills/deaths/assists`、`item_0..item_5`、`net_worth`、`gold_per_min`、`xp_per_min`、`hero_damage`、`tower_damage`、`hero_healing`、`last_hits`、`denies`、`level`、`isRadiant`、`win`、`rank_tier`、`hero_variant`、`aghanims_scepter`、`aghanims_shard`、`permanent_buffs`。

**未解析时没有的字段**（涉及这些字段的分析一律跳过）：
`gold_t`、`xp_t`、`lh_t`、`purchase_log`、`teamfights`、`radiant_gold_adv`、`radiant_xp_adv`、`lane_role`、`lane_efficiency_pct`、`obs_log`、`kills_log`。

**未解析比赛的处理**：
- 默认：跳过，不纳入分析。
- 例外（降级模式）：只用上面「仍然可用」的字段做分析，产出文件头部必须写 `data_quality: unparsed_degraded`，并在 dashboard 与 ledger 显著标注「本次分析缺少时间轴数据」。
- 分路未知时（`lane_role == null`）不做三号位专用指标，标 `lane_unknown`。

**解析队列的实测行为（2026-08-25）**：
- 该账号 400 场历史里只有 7 场自带解析。`POST /request/{id}` 后进的是低优先级队列（`priority: -2`），实测**约 40 分钟**才轮到。轮询要按分钟级、不要按秒级。
- 回放会过期：2025-08-31 的 `8441439741` 提交后 job 记录在几分钟内消失且比赛仍未解析 = 解析永久失败。**job 记录消失既可能是成功也可能是失败，判定一律回查 `GET /matches/{id}`。**

### 5.3 官方中英对照 datafeed（2026-08-25 实测）

Valve 官网自带的 datafeed，无需 key，一个语言一次请求：

```
https://www.dota2.com/datafeed/herolist?language={english,schinese}
https://www.dota2.com/datafeed/itemlist?language={english,schinese}
https://www.dota2.com/datafeed/abilitylist?language={english,schinese}
```
herolist → `result.data.heroes[]` = `{id, name, name_loc, name_english_loc, ...}`；
itemlist / abilitylist → `result.data.itemabilities[]`，同样的字段形状。
`name_loc` 是请求语言的本地化名，`id` 与 OpenDota 的 item/ability id 一致，
`name`（`item_blink`）去掉 `item_` 前缀就是 OpenDota 的 item key。
实测覆盖 127 英雄 / 507 装备 / 2437 技能，中英两侧**零缺失**。

**但 `abilitylist` 不返回天赋（`special_bonus_*`）。** 天赋要从 Valve 官方本地化文件补：
`https://raw.githubusercontent.com/dotabuff/d2vpkr/master/dota/resource/localization/abilities_{english,schinese}.txt`
（UTF-8 with BOM，用 `utf-8-sig` 打开；Valve KeyValues 格式；天赋 key 形如
`DOTA_Tooltip_ability_special_bonus_unique_undying`，值里带 `{s:bonus_xxx}` 模板占位符——**保留原样，不要删也不要自己填值**；
注意装备用大写 `Ability` 而技能用小写 `ability`，匹配前缀必须大小写不敏感）。
合并后 abilities 达 2784 条（datafeed 2437 + 官方本地化 347，其中 329 条是天赋），
每条带 `source` 字段标明出处，**datafeed 的条目优先，不许被覆盖**。
仍有 1 个 id 补不上（`1620` / `special_bonus_unique_furion_8`）——两个来源都只有它的命石变体，
应是命石移除后遗留的旧 id，如实标 `<未知技能_1620>`，不做模糊匹配去凑。

被否决的方案（查过，别再走）：`SteamDatabase/GameTracking-Dota2` 的本地化 `.txt` 在 VPK 里没解包出来；
`dotabuff/d2vpkr` 解包了 `abilities_*.txt` / `dota_*.txt`（且更新到当天），但**英雄显示名不在这两个文件里**
（在 panorama 本地化里，该仓库没解包），而且 item 的 key 大小写不一致（`DOTA_Tooltip_Ability_item_blink` 是大写 A）。

### 5.4 公开对局基线端点（2026-08-25 实测）

| 端点 | 返回 | 用途 |
|---|---|---|
| `GET /benchmarks?hero_id={id}` | `result.{metric}[] = {percentile, value}`，P10…P99 | T3。10 个指标，注意 `*_per_min` 系列是**每分钟**口径，拿总数比要先除时长 |
| `GET /scenarios/itemTimings?hero_id={id}` | `{hero_id, item, time, games, wins}`，`games`/`wins` 是**字符串** | T4 |
| `GET /scenarios/laneRoles?hero_id={id}` | 同上形状，`time` 是对局时长分箱 | 该英雄各分路胜率，仅作背景 |
| `GET /heroes/{id}/itemPopularity` | `{start,early,mid,late}_game_items = {item_id: count}` | T5 |

**`itemTimings` 的 time 桶不是累计，是「首次买到该装备的时间落在这一桶」的直方图。** 这一点我第一版写错了，
证据：拉下来的 18 个英雄共 1269 个 item 里，**473 个的桶计数中途下降**——累计口径下不可能。
例如英雄 85 的 `arcane_boots` 是 260/538/461/329/106/23/3，10 分钟见顶后一路掉。
所以：
- 某装备的总样本量 = **各桶之和**，不是最后一桶
- 正确说法是「在约 N 分钟窗口拿到该装备的那批对局，胜率 X%（n=…）」，**不是**「N 分钟前拥有该装备」
- 桶：450/600/720/900/1200/1500/1800 秒 = 7/10/12/15/20/25/30 分钟
- 归桶规则（本工具定义，需随输出标注）：取**第一个 ≥ 购买分钟**的桶；晚于 30 分钟的购买标注「超出最后一个公开桶」，不做比较

**对位判定（写死）**：用物理路 `lane`（1=下路 2=中路 3=上路）配对，**不要用 `lane_role`**。三号位 `lane_role=3` 打的是敌方 `lane_role=1`，按 lane_role 配对永远匹配不上。同路敌方多于一人时，主对位取该路敌方终局净资产最高者，其余全部列进 `opponents`。

**slim 体积预算 = 14KB**（不是简报里的 10KB）。理由：「不可用维度也要原样带上 disclaimer / participation_rule / formula」这些诚实性字符串就有 ~3.5KB 固定开销，再加上大件时间轴，10KB 会逼着删真实分析数据。14KB 仍比 raw 小两个数量级，「不要把大 JSON 塞进上下文」的原始意图完全成立。超预算时按三级阶梯压缩（紧凑序列化 → 每分钟数组降采样 → 丢弃逐分钟原始数组、团战只留最差 6 场），每一级只丢冗余，并在 `notes` 记录（**只有真的压缩了才记，否则 note 本身就是假话**）。

## 6. 胜率曲线的诚实性约定

- **OpenDota API 不提供 Valve 客户端的胜率预测曲线，任何端点都没有该字段。**
- 允许的自建替代：用 `radiant_gold_adv` / `radiant_xp_adv` / 比赛时间训练逻辑回归代理模型，输出每分钟估计胜率。
- 该曲线必须标注为 **「本地代理模型（proxy），非 Valve 官方预测」**，且是**未经校准的启发式**。
- 公式写死为 `p = 1 / (1 + exp(-(0.85*gold_adv + 0.55*xp_adv) / (2500 + 95*minute)))`，随输出原样带上。
- `crossings`（穿越 50% 的时刻）只统计**第 5 分钟起**：开局分母只有 2500，几百金的正常波动就能把 p 推过 0.5，产生一串没有战术含义的抖动。
- 任何引用该曲线的分析输出（ledger、dashboard、复盘）都必须带这个标注，一次不漏。

## 7. dashboard 约定

- 硬要求：macOS 上 `open dashboard/index.html` 直接可看，不起服务器、不 build、不 npm install。
- **不用 fetch、不用 XHR**：`file://` 协议下 Chrome/Safari 会因 CORS 拦截 `fetch('data.json')`，页面空白。
- 数据加载方式：`build_dashboard.py` 产出 `dashboard/data.js`，内容形如 `window.DOTA_DATA = { ... };`，由 `index.html` 用 `<script src="data.js"></script>` 同步加载。
- **零第三方依赖**：图表用手写内联 SVG 绘制，不引入 Chart.js，不 vendor 任何第三方 JS/CSS。理由：避免下载来源不可控的二进制/压缩脚本，且本项目图表复杂度不需要图表库。
- 深色主题；视图只有三个：趋势 / 英雄 / 单场；顶部固定展示 `PATTERNS.md` 高频问题清单。

## 8. AI 分析管线约定

- 本机**没有 `claude` CLI**，分析环节不是可被 shell 调用的脚本。
- 管线：
  1. `scripts/build_analysis_input.py` 生成自包含分析输入包 `data/analysis_input/{match_id}.md`（含指标、基线、分析框架、输出格式要求）
  2. Claude Code 会话派生一个隔离的 sonnet subagent，只喂这一个包
  3. subagent 产出 `ledger/{date}-{match_id}.md`
- subagent 约束：不联网、不读 `data/raw/`、不读仓库其他文件。
- 禁止假设存在 `claude -p` 之类的命令行调用方式。
- 完整管线命令见 `README.md`：
  `build_lexicon.py → sync.py → baselines.py → meta_baselines.py → extract.py → build_analysis_input.py →（subagent 写 ledger）→ build_dashboard.py`。
- **`baselines.py` 必须跑在 `extract.py` 之前。** slim 里的 `baseline.*` 字段是从 `personal.json` 抄进去的，
  顺序反了会把上一轮的旧基线（包括旧的中文 `split_note`）固化进 slim。这是实测踩过的坑。
- **分析质量的入口是 `prompts/ANALYST_BRIEF.md`，不是 subagent 的 prompt。** 想让分析更好，改框架文件；
  subagent 的调用 prompt 只负责「读哪个包、写到哪」，不承载分析方法。
- 改了 `extract.py` 的 slim 结构后，**必须**同步改 `build_analysis_input.py`（否则新字段进不了 subagent 的视野）和 `build_dashboard.py`。实测教训：`major_items` 只加进 slim 而没加进输入包时，subagent 仍然报「购买时间戳数据缺失」。

## 9. 外部 worker 协作约定

默认：代码与文档的生成交给 Kimi worker（协议见 `/Users/yan/Desktop/workspace/kimi-worker-kit/KIMI_WORKER.md`），
Claude 负责设计、审查、返工；任务记录落在 `.ai/kimi/`。

**Kimi 配额用尽时的接管方式（2026-08-25 起用）**：Claude 派 **sonnet subagent（medium 思考强度）** 顶上，
规则与 Kimi 协议保持一致，任务记录落在 `.ai/subagents/`：
- 每个 subagent 一份**文件白名单**，白名单外一律不许碰；并行的 subagent 白名单不许重叠
- 契约里必须写死：环境事实、数据结构、验收命令、以及「跑完把**真实输出**贴进状态文件」
- 每个 subagent 写 `.ai/subagents/state/{TASK}.md`，动手前先写计划和 `status: in_progress`
- 契约里必须明确告诉它：**契约说错了以实测为准，发现契约错了要直说**。实测有效——已有 subagent 分别纠正了
  「`project` 参数会覆盖默认字段」「`/constants/abilities` 没有 id 字段」「`laneRoles` 的 total_games 算法」
  「`extract` 与 `baselines` 的执行顺序」四处契约错误
- Claude 必须独立复跑验收命令，不能只信 subagent 的自述

## 10. 维护约定

出现以下情况必须更新本文件：
- 新增脚本或目录职责变化
- 新增/修改 Hard Rules
- §5 的 API 事实被真实请求推翻（字段变动、判定规则失效）

**更新 CLAUDE.md 时必须同步更新 `PROJECT_PLAN.md` 的阶段状态表**，两份文档不允许脱节。
