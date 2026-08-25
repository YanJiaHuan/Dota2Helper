# PROJECT_PLAN — Dota2Helper 分阶段实施计划

> 依据 `PROJECT_BRIEF.md` 制定；凡与实测 API 事实冲突处，以本文档和 `CLAUDE.md` §5–§8 为准（实测于 2026-08-25）。

## 1. 现状快照

- 仓库当前只有 `PROJECT_BRIEF.md`、`README.md` 和空目录（`config/`、`dashboard/`、`data/`、`ledger/`、`prompts/`、`scripts/`），没有任何代码。
- **PROJECT_BRIEF.md §11 声称已有的 `scripts/recent.py` 在仓库和整个 workspace 里都不存在（已 find 确认）。** 这推翻了简报「以 recent.py 为起点」的前提：`sync.py` 必须**从零写**。
- 数据侧现状（实测）：account `181869781` 的 recentMatches 返回 20 场，**`version` 全部为 `null`，即全部未解析**。最近三场均已提交解析请求（见 §3 R1/R2）。
- 本机无 `claude` CLI，分析走「隔离 sonnet subagent」管线（见 `CLAUDE.md` §8）。

## 2. V0.1 里程碑定义（本次交付）

| 编号 | 交付物 | 验收标准（逐条打勾） | 验收命令 / 动作 |
|---|---|---|---|
| M0-1 | `scripts/sync.py` + `data/index.json` | 打通 OpenDota，拉取 account_id `181869781` 的比赛记录落盘 `data/raw/`；`index.json` 按 `parsed == (version is not None) and od_data.has_parsed` 正确记录每场的解析状态；重复运行幂等，不重复提交解析请求；自带节流（< 60 次/分钟） | `python scripts/sync.py` 跑两次，第二次无新增网络请求；人工抽查 `index.json` 中 3 场的 parsed 标记与 `GET /matches/{id}` 实测一致 |
| M0-2 | `scripts/extract.py` + `config/heroes.yaml` + `data/slim/` | 对最近三场 8963141125 / 8962919784 / 8441439741 各产出 <14KB 的 slim JSON（预算由 10KB 上调，理由见 CLAUDE.md §5）；已解析场含全部时间轴指标，未解析场只含 §4.4 可用字段并标记降级 | `python scripts/extract.py`；`ls -la data/slim/` 确认三个文件存在且 <14KB；抽查字段 |
| M0-3 | `dashboard/` | macOS 上双击 `dashboard/index.html` 直接看到精简后的比赛数据；不使用 fetch/XHR（数据走 `data.js` + `window.DOTA_DATA`）；图表为手写内联 SVG，零第三方依赖，断网可看 | 断开网络后 `open dashboard/index.html`，三场比赛数据正常渲染 |
| M0-4 | `scripts/build_analysis_input.py` + 分析管线 + `ledger/*.md` | 跑通「隔离 sonnet subagent 分析一场比赛」：`build_analysis_input.py` 产出自包含 `data/analysis_input/{match_id}.md`；subagent 只读该包，产出 `ledger/{date}-{match_id}.md`；内容回答「我做好哪些点能翻盘」，结合胜率代理曲线与双方经济差，且胜率曲线带「本地代理模型（proxy），非 Valve 官方预测」标注 | 对一场已解析（或降级）比赛走完整管线；检查产出文件格式符合 `[维度] 观测值 \| 基线 \| 差距 \| 可控性 \| 下一把怎么做`，且带 proxy 标注 |

V0.1 全部四项验收通过即交付，停下来等使用者确认，不自动进入 V0.2。


## 2.5 V0.1 追加范围（2026-08-25，使用者第二轮要求）

| 编号 | 交付物 | 验收标准 | 状态 |
|---|---|---|---|
| M0-5 | **分析框架** `prompts/ANALYST_BRIEF.md` | 阶段化（对线 0-10 / 首个时间点 10-20 / 团战 20-30 / 收尾 30+），每个阶段一个问题、指定信号、指定基线层级；含 T1–T5 基线层级表与优先级；含可控性三分类；含 7.40/7.41 版本差清单；输出契约为五段式英文 | 已交付 |
| M0-6 | **官方中英词典** `data/lang/lexicon.json` + `scripts/build_lexicon.py` / `lexicon.py` | 来自 Valve 官网 datafeed；127 英雄 / 507 装备 / 2437 技能，中英两侧零缺失；`extract.py` 手写的 `ITEM_DISPLAY_CN` 已删除 | 已交付 |
| M0-7 | **统一输出语言** | 全链路统一为中文：slim JSON、分析输入包、dashboard、脚本控制台输出、ledger。英雄/装备/技能名走官方词典，禁止手写映射表 | 已交付 |
| M0-8 | **大数据基线** `data/baseline/meta/{hero_id}.json` + `scripts/meta_baselines.py` | 18 个英雄；T3 分位数曲线、T4 装备时间→胜率（含样本量与 low_sample 标注）、T5 出装流行度；输入包 F.2 与 dashboard 单场视图均已接入 | 已交付 |
| M0-9 | **个人基线扩展** | `personal.json` 由 5 个指标扩到 12 个，输入包 C 节 13 行里 12 行有真实 T1/T2 基线（`net_worth` 无数据源，如实标注） | 已交付 |

### 这一轮发现并修正的真实错误
1. **`/scenarios/itemTimings` 的时间桶不是累计，是直方图。** Claude 第一版调研写错了，据此写的契约也错了。
   证据：18 个英雄 1269 个 item 里 473 个的桶计数中途下降。已修正 `meta_baselines.py`、`RESEARCH_FINDINGS.md`、
   `ANALYST_BRIEF.md` 三处，总样本量改为各桶之和。
2. **`baselines.py` 必须跑在 `extract.py` 之前**（subagent 发现）。顺序反了会把旧基线固化进 slim。
3. **输出语言反复了一次（记录在案）。** 2026-08-25 先按当时要求把全链路改成英文，同日使用者纠正为中文，已全部改回。
   词典（M0-6）是英文那一轮的产物，在中文方案下继续用——它本来就是为了消灭「中英混用」而建的，
   现在提供的是官方中文名。返工成本主要落在 `extract.py` / `build_analysis_input.py` /
   `build_dashboard.py` / `index.html` / `ANALYST_BRIEF.md` 的文案层，分析结构与 T1–T5 接线一行未动。
4. **`config/heroes.yaml` 的核心装表是错的。** T4 数据显示尸王真实高频装是 arcane_boots / aghanims_shard /
   mekansm / guardian_greaves / blink / phase_boots，而配置表写的三件一件都不在里面。已在文件头加 NOTE，
   并要求分析时不得把「漏了核心装」当成缺点，改为对照 F.2。

## 3. V0.1 已知风险与应对

| 编号 | 风险 | 应对 |
|---|---|---|
| R1 | ~~最近三场全部未解析~~ **已部分解除（2026-08-25 13:34）**：8963141125 与 8962919784 提交解析请求后约 38 分钟完成解析，现为 `parsed`；8441439741 解析永久失败（见 R2）。原风险描述保留如下 | 已提交解析请求（`POST /request/{match_id}` 均已返回 200）。sync 轮询回查比赛本身判断解析完成（不能只看 job 端点，job 完成后记录会消失）。若提交后 T+30 分钟仍未解析，走降级模式：只用 benchmarks / KDA / 最终装备等非时间轴字段，产出文件头部写 `data_quality: unparsed_degraded`，dashboard 与 ledger 显著标注「本次分析缺少时间轴数据」 |
| R2 | **已确认发生**：8441439741（2025-08-31）解析 job 在几分钟内从队列消失且比赛仍未解析 = 回放已过期，永久无法解析 | 明确走降级模式，不阻塞 V0.1 交付；该场复盘只做事实描述 + benchmarks 百分位对比 |
| R3 | ~~分路未知~~ **已解除（对已解析的两场）**：8963141125 与 8962919784 的 `lane_role` 均为 3（三号位/上路），与使用者自述一致。另修正了一处真 bug：对位判定必须按物理路 `lane` 而非 `lane_role`（详见 CLAUDE.md §5）。8441439741 仍是 `lane_unknown` | **不假设分路已知**。分路未知时不做三号位专用指标（参团率、死亡时序、先手判定等），复盘标 `lane_unknown` |
| R4 | 「大老师胜率预测」无官方数据源：OpenDota 任何端点都不提供 Valve 客户端的胜率预测曲线 | 用 `radiant_gold_adv` / `radiant_xp_adv` / 比赛时间自建逻辑回归代理模型；所有引用处强制标注「本地代理模型（proxy），非 Valve 官方预测」。注意该模型的输入字段本身依赖解析数据，未解析比赛无曲线可画 |
| R5 | OpenDota 限流 60 次/分钟 | `sync.py` 必须自带节流（请求间隔 ≥1s 或令牌桶），批量提交解析请求时尤其注意 |

## 4. 后续阶段（V0.2+）

对齐 PROJECT_BRIEF.md §9 的 P0–P4。V0.1 已覆盖 P0、P1、P4 的基础版与 P2 的单场管线，下表只列剩余增量。

| 阶段 | 交付物 | 验收标准 | 依赖 |
|---|---|---|---|
| V0.2（对应 P2 完整版） | `.claude/skills/update-matches` 与 `.claude/skills/review-match` 两个 Skill；`ledger/` 结构定型 | `/update-matches` 只同步不分析；`/review-match` 输出符合 Hard Rules 的复盘，每条发现带基线 | V0.1 验收通过；至少 1 场已解析比赛 |
| V0.3（对应 P1 完整版 + P3） | `extract.py` 覆盖全部五个分析维度（含团战、停滞窗口、对位差）；`ledger/PATTERNS.md` 累积逻辑 | 跑满 10 场已解析比赛后，`PATTERNS.md` 产出至少一条满足样本门槛（同英雄 ≥5 或同分路 ≥10）的模式，且能标注「第 N 次出现」 | 累积 ≥10 场已解析 slim 数据 |
| V0.4（对应 P4 完整版） | dashboard 三个视图完整版：趋势 / 英雄（赢局 vs 输局分裂对比）/ 单场（渲染 ledger） | `open index.html` 三视图数据正确；顶部固定展示 `PATTERNS.md` 高频问题清单 | V0.3 的模式数据 |
| V1.0 | 胜率代理模型校准 + 断层期版本差异检查清单 | 代理模型在已解析比赛上回测，胜率曲线与最终结果方向一致率达标（阈值由使用者在 V0.4 验收时定）；复盘中「旧版本对、新版本错」行为能被显式标出 | 累积足够的已解析历史数据 |

每个阶段结束后停下来等使用者验收，不连续推进。

**2026-08-25 使用者明确指示：先只做 V0.1，看过工具展示后再讨论下一步。上表 V0.2+ 一律不启动。**

## 5. 需要使用者确认的问题清单

1. 三场比赛若始终无法解析（尤其 8441439741，回放可能已过期），是否接受按 R1/R2 的降级模式交付 V0.1？（默认：接受，显著标注降级）
2. 最近三场里有 Centaur Warrunner（hero_id 96），不在 PROJECT_BRIEF.md 的三号位英雄池里，`config/heroes.yaml` 要不要为它补核心装配置？补哪些？（默认：先留空，跑几场后由使用者补）
3. ledger 复盘文件输出语言：中文还是英文？（默认：中文）
4. dashboard 图表已改为手写内联 SVG（零依赖、不下载任何第三方脚本）。是否接受？（默认：接受）
5. 胜率代理模型的训练数据范围：只用本人比赛，还是允许拉取公开已解析比赛扩充样本？（默认：先只用本人比赛，样本不够再议）

## 6. 阶段状态表

| 阶段 | 状态 | 最后更新日期 |
|---|---|---|
| M0-1 sync + index.json | 已交付（待验收） | 2026-08-25 |
| M0-2 extract + slim | 已交付（待验收） | 2026-08-25 |
| M0-3 dashboard 基础版 | 已交付（待验收） | 2026-08-25 |
| M0-4 分析管线 + ledger | 已交付（待验收） | 2026-08-25 |
| M0-5 分析框架 ANALYST_BRIEF | 已交付（待验收） | 2026-08-25 |
| M0-6 官方中英词典 | 已交付（待验收） | 2026-08-25 |
| M0-7 统一输出语言（中文） | 已交付（待验收） | 2026-08-25 |
| M0-8 大数据基线 T3/T4/T5 | 已交付（待验收） | 2026-08-25 |
| M0-9 个人基线扩展到 12 指标 | 已交付（待验收） | 2026-08-25 |
| V0.2 Skills | 未开始 | 2026-08-25 |
| V0.3 全维度抽取 + PATTERNS | 未开始 | 2026-08-25 |
| V0.4 dashboard 完整版 | 未开始 | 2026-08-25 |
| V1.0 代理模型校准 | 未开始 | 2026-08-25 |

状态取值：未开始 / 进行中 / 已交付 / 已验收。
