# TASK T3-present — 分析输入包生成器 + 静态 dashboard

Kimi Code 作为外部执行 worker；Claude Code 是任务所有者与最终审查者。
仓库根目录：`/Users/yan/Desktop/workspace/Gamer/Dota2Helper`

## 0. 先读

- `CLAUDE.md`（尤其 §4 Hard Rules、§6 胜率曲线诚实性、§7 dashboard 约定、§8 AI 分析管线约定）
- `.ai/kimi/tasks/T2-pipeline.md` §9 —— **slim JSON 的字段结构以那里为准，不要凭印象猜字段名**
- 实际的 `data/slim/*.json`（跑 `ls data/slim/` 看有哪些，直接读一个确认结构）

## 1. 目标

1. `scripts/build_analysis_input.py`：把 slim JSON 变成一个**自包含的分析输入包** `data/analysis_input/{match_id}.md`，交给隔离的 sonnet subagent 分析。
2. `prompts/ANALYST_BRIEF.md`：分析框架与输出契约模板，被上面的脚本内联进输入包。
3. `scripts/build_dashboard.py` + `dashboard/index.html`：macOS 上双击就能看的静态看板。

## 2. 允许改动的文件（白名单）

- 新建 `scripts/build_analysis_input.py`
- 新建 `scripts/build_dashboard.py`
- 新建 `prompts/ANALYST_BRIEF.md`
- 新建 `dashboard/index.html`
- 新建/更新 `.ai/kimi/state/T3-present.md`
- 生成物：`data/analysis_input/*.md`、`dashboard/data.js`

禁止：改动 `scripts/od_client.py` / `sync.py` / `baselines.py` / `extract.py` / `config/heroes.yaml` / 任何 `.md` 文档（除白名单内的）。禁止 `git commit`/`push`/`reset`/`clean`/`sudo`/`rm -rf`。禁止装 pip 包。禁止联网。

## 3. `prompts/ANALYST_BRIEF.md`

给分析 subagent 的框架与输出契约。中文。必须包含：

### 3.1 角色与边界
- 你是一个**隔离的**单场比赛分析器。你只有本文件提供的数据，不能联网，不能读仓库其他文件，不能假设任何本文件没写的数字。
- 读者是传奇分段的老玩家，主玩三号位，断层一年（跨 7.40/7.41）。**不要解释基础概念**，不要写教学。

### 3.2 唯一要回答的问题
> **这局我做好哪几个具体的点，就能翻盘（或把优势稳住）？**

按「杠杆大小 × 可控性」排序，最多给 **3 条**。少而准优于多而泛。

### 3.3 输出格式（强制）
每条发现必须是这一行结构，五段齐全，缺任何一段就不许输出这条：
```
[维度] 观测值 | 基线 | 差距 | 可控性 | 下一把怎么做
```
- 维度 ∈ {出装, 打钱, 加点, 团战, 时间窗口}
- 基线必须引用输入包里**真实给出的数字**，并注明来源（本人同英雄中位数 / 本人赢局中位数 / OpenDota benchmarks 百分位）
- 可控性 ∈ {可控, 部分可控, 不可控}；**只对「可控」和「部分可控」给「下一把怎么做」**，不可控项只记录

### 3.4 硬性禁令
1. 禁止编造输入包里没有的数字。需要某个数但输入包没给 → 写 `数据缺失，无法判断`
2. 禁止从数字倒推心理活动或意图（「你可能是心态崩了」这类一律禁止）。原因不明写 `原因待确认`
3. 禁止跨场推断（本次只看这一场）
4. 禁止甩锅队友。队友数据只作为「我当时的决策上下文」
5. 引用胜率曲线时，**必须**带上输入包里给出的 `disclaimer` 原文
6. `data_quality: unparsed_degraded` 时，禁止对出装时间点、经济曲线、团战、翻盘时间窗做任何判断；只允许基于终局数据与 benchmarks 百分位做事实描述，并在开头显著写明缺什么

### 3.5 输出文件模板
subagent 必须产出一个 markdown，结构如下（原样使用，标题不许改）：
```markdown
---
match_id: <id>
date: <YYYY-MM-DD>
hero: <英雄名>
result: <胜/负>
data_quality: <parsed | unparsed_degraded>
---

# <日期> <英雄> <胜/负> · <时长>

## 数据可信度
<一句话说明本次分析基于什么数据，缺什么。降级时必须写「本次分析缺少时间轴数据（回放未解析），以下不涉及出装时间点/经济曲线/团战」>

## 翻盘点（最多 3 条）
1. [维度] 观测值 | 基线 | 差距 | 可控性 | 下一把怎么做
2. ...

## 局势走向
<结合 gold_adv_at 与胜率代理曲线描述这局怎么走的；必须带 disclaimer 原文；数据不可用时写「数据缺失」>

## 事实记录（不下结论）
<列出与基线的关键差异，可控/不可控分开标注>

## 版本提醒
<仅当输入包的版本变动清单里有某条与本场行为直接相关时才写；无则写「本场无明显版本相关问题」>

## 我的补充
<留空，给使用者手写。此栏内容优先级高于以上任何推断。>
```

## 4. `scripts/build_analysis_input.py`

CLI：`python3 scripts/build_analysis_input.py [--match ID ...] [--all]`
默认对 `data/slim/*.json` 全部生成。

读 `data/slim/{id}.json` + `prompts/ANALYST_BRIEF.md`，输出 `data/analysis_input/{id}.md`。

### 核心设计原则（必须遵守）
**所有算术在 Python 里做完，subagent 只做判断不做计算。** 输入包里凡是「差距」都要预先算好并写成 `观测值 vs 基线 = 差值（±X%）` 的形式。基线为 `null` 时写 `基线不可用（样本 n=<n>，不足 3 场）`，**不要留空、不要写 0**。

### 输入包结构（严格照此）

```markdown
# 单场分析输入包 · match <id>

> 本文件是自包含的。你看到的所有数字都在这里，没写的就是没有。

## A. 分析任务与输出契约
<原样内联 prompts/ANALYST_BRIEF.md 全文>

## B. 比赛基本事实
| 项 | 值 |
（match_id / 日期时间 / 英雄(中英文) / 我方阵营 / 结果 / 时长 / 段位 rank_tier / 分路 lane_role_name / data_quality）
若 data_quality 是 unparsed_degraded，紧接着一行加粗警告：
**⚠️ 本场回放未解析。缺失字段：<missing_fields 逗号分隔>。涉及这些字段的维度一律不得分析。**

## C. 我的终局数据 vs 我的历史基线
| 指标 | 本场 | 我该英雄中位数 | 差值 | 我赢局中位数 | 我输局中位数 | OpenDota 同英雄百分位 |
（GPM / XPM / 正补 / 反补 / 击杀 / 死亡 / 助攻 / KDA / 英雄伤害 / 建筑伤害 / 治疗 / 净资产 / 等级）
- 差值列写成 `+81 (+17%)` 或 `-30 (-6%)`；基线为 null 时该行差值列写 `基线不可用（n=<n>）`
- 百分位列取 slim 的 `me.benchmarks.<key>.pct`，格式化成 `78%（同英雄近期表现中，你高于 78% 的人）`；没有该项则写 `—`
- 表格下方一行：`同英雄样本：<hero_games> 场，胜率 <hero_winrate>。<sample_warning 原文>`

## D. 双方阵容与经济
| 阵营 | 英雄 | K/D/A | GPM | XPM | 正补 | 净资产 | GPM百分位 |
（10 人全列，我自己那行行首加 `→ `）
下方两行：`我方总净资产 X / 敌方总净资产 Y / 差值 Z`

## E. 局势曲线
- 若 `team_economy.available`：给出 `gold_adv_at` 与 `xp_adv_at` 的表格（分钟 → 数值，正数=我方领先），加上 `max_deficit` / `max_lead`
- 若 `win_probability_proxy.available`：给出**降采样到每 3 分钟**的胜率曲线表格 + `trough` / `peak` / `crossings`，并**原样引用 disclaimer 与 formula**
- 两者任一不可用时，本节只写：`数据缺失：本场未解析，没有逐分钟经济与胜率曲线。禁止对翻盘时间窗做任何判断。`

## F. 出装
- 可用时：核心装达成时间表 + 缺失的核心装 + 25 分钟装备栏
- 不可用时：只列终局六格 + 中立装，并写 `无购买时间轴，禁止评价出装节奏`

## G. 团战
- 可用时：参团率（含 participation_rule 原文）、early_deaths（含 early_death_rule 原文）、团战净经济、逐场团战表
- 不可用时：`数据缺失：本场未解析，没有团战数据。`

## H. 加点
本场 `ability_upgrades` 按等级列出（1–25）。附一句：`基线说明：OpenDota 没有「按加点顺序的胜率」数据。本维度只允许与你自己的历史加点对比；若做版本层面的定性判断，必须显式标注「这是模型判断，不是数据结论」。`

## I. 版本上下文（7.41e）
原样列出 CLAUDE.md §2 的五条已知重大变动，并注明：`使用者断层期 2025-08 → 2026-08。只有当本场数据能直接指向其中某条时才提，不要泛泛而谈。`

## J. 交付要求
- 你的产出必须**只有**一个 markdown 文档，严格按 A 节模板
- 文件写到：`ledger/<YYYY-MM-DD>-<match_id>.md`
- 写完后不要做任何其他事
```

## 5. `scripts/build_dashboard.py`

CLI：`python3 scripts/build_dashboard.py`

读 `data/index.json` + `data/slim/*.json` + `data/baseline/personal.json` + `ledger/*.md`，输出 `dashboard/data.js`：

```javascript
window.DOTA_DATA = { ... };
```

**必须是 `data.js` 不是 `data.json`**（`file://` 下 fetch 被 CORS 拦截，见 CLAUDE.md §7）。用 `json.dumps(obj, ensure_ascii=False)` 生成对象字面量，写成 `window.DOTA_DATA = <json>;\n`。

`window.DOTA_DATA` 结构：

```json
{
  "generated_at": "...",
  "account_id": 181869781,
  "summary": {"total_matches": 20, "extracted": 3, "parsed": 0, "reviewed": 0,
              "overall_winrate": 0.513, "sample_total": 187},
  "matches": [ <每场一份，见下> ],
  "heroes": [ {"hero_id":85,"hero_name":"Undying","hero_display":"尸王","games":12,"wins":7,
               "winrate":0.583,"median":{...},"wins_median":{...},"losses_median":{...},
               "split_note":null} ],
  "patterns_md": "<ledger/PATTERNS.md 原文，不存在则空串>"
}
```

每场 match 对象：
```json
{"match_id":..., "date":"2026-08-24 22:30", "hero_name":"Undying","hero_display":"尸王",
 "win":true,"duration_min":49.0,"data_quality":"unparsed_degraded",
 "kills":13,"deaths":11,"assists":25,"gpm":561,"xpm":942,"last_hits":206,"denies":12,
 "net_worth":24000,"hero_damage":35187,"level":25,
 "benchmarks":{"gold_per_min":0.931,"xp_per_min":0.949,"last_hits_per_min":0.731},
 "gold_adv_at":{...}|null, "win_prob_curve":[...]|null,
 "core_items":[...]|null, "final_items":[...],
 "baseline_delta":{"gold_per_min":{"value":561,"base":480,"diff":81,"pct":0.169}|null, ...},
 "ledger_md":"<对应 ledger 文件原文，没有则 null>",
 "ledger_path":"ledger/2026-08-24-8963141125.md"|null}
```

`ledger` 文件按 `ledger/*-{match_id}.md` glob 匹配。

## 6. `dashboard/index.html`

**硬约束**：
- 单文件，`<script src="data.js"></script>` 同步加载，**不用 fetch、不用 XHR、不用 import**
- **零第三方依赖**：不引 Chart.js，不引任何 CDN，不引任何 vendor 文件。折线图用**手写内联 SVG**（自己算坐标，生成 `<polyline>` / `<path>` / `<text>`）
- 深色主题（背景 `#0f1115` 级别的深色，文字浅灰，强调色用 Dota 感的橙红 `#e04b2a` 与青 `#4dd0c1`）
- 响应式：宽表格用 `overflow-x:auto` 包住，页面本身不许横向滚动
- 全中文界面

**三个视图**（顶部 tab 切换，纯 JS 显隐，不用路由）：

1. **趋势** —— 按时间排序的比赛列表折线：GPM 百分位、KDA、经济曲线。数据点不足 2 个时显示「样本不足，至少需要 2 场」而不是画一个空图。
2. **英雄** —— 每英雄一张卡片：场次 / 胜率 / 关键指标中位数 / **赢局 vs 输局分裂对比**（两列并排，差异用颜色标出）。`split_note == "样本不足"` 时卡片上必须显示「样本不足，继续观察」徽章。
3. **单场** —— 左侧比赛列表，右侧详情：基本信息 + 终局数据表 + 与基线的差值 + 经济/胜率曲线（可用时）+ 渲染对应的 ledger markdown。

**顶部固定条**：显示 `patterns_md` 的高频问题清单；为空时显示「尚无累积模式（需同英雄 ≥5 场或同分路 ≥10 场）」。

**降级标记（不许省）**：`data_quality == "unparsed_degraded"` 的比赛，在列表和详情里都必须带一个显眼的橙色徽章 `未解析·降级数据`，详情页顶部还要有一行说明「本场缺少时间轴数据，出装时间点/经济曲线/团战数据不可用」。

**markdown 渲染**：自己写一个极简渲染器（支持 `#`~`###` 标题、`**粗体**`、`-` 列表、有序列表、表格、代码块、`---` frontmatter 折叠即可）。**不许引入第三方 markdown 库。** 渲染前必须对内容做 HTML 转义（`&<>"`），防止 markdown 里的字符破坏页面。

## 7. 验收标准

- [ ] `python3 scripts/build_analysis_input.py --all` 跑通，`data/analysis_input/` 下每个 slim 对应一个 md
- [ ] 输入包里 A–J 十个小节齐全，且 C 节表格里没有任何空的差值单元格（基线缺失必须写明原因）
- [ ] 降级比赛的输入包 E/F/G 节都是明确的「数据缺失」措辞，**没有任何伪造数字**
- [ ] `python3 scripts/build_dashboard.py` 跑通，`dashboard/data.js` 首行以 `window.DOTA_DATA = ` 开头
- [ ] `grep -n "fetch(\|XMLHttpRequest\|cdn\.\|https://" dashboard/index.html` 无命中（除注释外）
- [ ] `open dashboard/index.html` 能看到三个 tab，比赛数据正常渲染，降级徽章可见
- [ ] `git status --short` 只出现白名单内文件 + 生成物

## 8. 验证命令

```bash
python3 scripts/build_analysis_input.py --all
ls -l data/analysis_input/
head -60 data/analysis_input/$(ls data/analysis_input | head -1)
python3 scripts/build_dashboard.py
head -c 200 dashboard/data.js
grep -n "fetch(\|XMLHttpRequest\|cdn\.\|<script src=\"http" dashboard/index.html || echo "OK: 无外部依赖"
python3 -c "
import re
h=open('dashboard/index.html').read()
print('has data.js script tag:', 'data.js' in h)
print('len', len(h))
"
git status --short
```

## 9. 状态文件

`.ai/kimi/state/T3-present.md`。规则同 T2。

---

## 10. 契约修订（Claude 于 2026-08-25 13:40 追加，优先级高于上文）

### 10.1 数据状态已变化
最近三场的解析请求，两场已完成解析：

| match_id | 英雄 | 结果 | 时长 | data_quality |
|---|---|---|---|---|
| 8963141125 | Undying（三号位/上路） | 胜 | 48.97 min | **parsed** |
| 8962919784 | Centaur Warrunner（三号位/上路） | 胜 | 30.37 min | **parsed** |
| 8441439741 | Undying | 负 | 69.25 min | **unparsed_degraded**（2025-08 的比赛，Valve 回放已过期，解析任务已被队列丢弃，永久无法解析） |

另有 4 场历史已解析比赛也在 `data/slim/`（8419200226 / 8379938530 / 7954639565 等），可用于验证 parsed 代码路径。

**因此 build_analysis_input.py 与 dashboard 必须同时正确处理 parsed 与 unparsed_degraded 两种情况**，不能只按降级写。

### 10.2 `lane_matchup` 结构已变更（Claude 直接改了 extract.py）
原因：三号位（`lane_role=3`）打的是敌方优势路（`lane_role=1`），按 `lane_role` 配对永远匹配不上。已改为按物理路 `lane`（1=下路 2=中路 3=上路）配对。新结构：

```json
"lane_matchup": {
  "available": true, "reason": null,
  "my_lane_role": 3, "my_lane": 3, "my_lane_name": "上路",
  "opponent": {"hero_name":"Kez","lane_role":1,"net_worth":25533,
               "gold_t_at":{"10":3463,"15":...},
               "gold_diff_at_10":-682,"gold_diff_at_15":...,"gold_diff_at_20":-2737},
  "opponents": [ <该路敌方全部玩家，结构同 opponent> ],
  "opponent_note": "主对位 = 该路敌方终局净资产最高者；该路敌方共 2 人，全部列在 opponents",
  "lane_gold_at_10": {"my_lane_total":4617,"enemy_lane_total":4845,"diff":-228,
                      "note":"整条路全员 10 分钟累计经济合计，正数=我方这条路赢线"}
}
```

**输入包 §4 的 E 节必须新增一个「对位」小节**，把 `my_lane_name`、主对位英雄、`gold_diff_at_10/15/20`、`lane_gold_at_10` 全部列出，并原样带上 `opponent_note` 与 `lane_gold_at_10.note`。这是三号位最重要的对线指标，不许省。`available=false` 时写 `reason` 原文。

### 10.3 slim 的其它变化
- 现在是紧凑 JSON（无缩进），体积预算上调到 12KB
- `teamfights` 可能出现 `per_fight_note` 字段（体积压缩时只列最差 6 场），**若存在必须原样带进输入包的 G 节**
- `notes` 可能含「体积超限：...」条目，输入包 B 节要把 `notes` 全部列出
- `win_probability_proxy.crossings` 只统计第 5 分钟起的穿越（开局抖动已过滤）；输入包 E 节要注明这一点

### 10.4 重点：这两场是「翻盘局」，正是使用者最想看的
`8963141125`：第 40 分钟经济差 **-13713**（代理胜率 0.008），第 47 分钟穿回 50% 以上，第 48 分钟 +13025 获胜。
`8962919784`：第 10 分钟 -500，之后一路扩大到第 30 分钟 +26900。

输入包的 E 节必须把 `max_deficit` / `max_lead` / `crossings` / `trough` / `peak` 摆在显眼位置，让 subagent 能围绕「哪几个点决定了这个拐点」作答。
