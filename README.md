# Dota2Helper

单人本地的 Dota 2 上分分析台账。唯一目标：**提高天梯胜率。**

- 需求来源：[PROJECT_BRIEF.md](PROJECT_BRIEF.md)
- 实施计划与阶段状态：[PROJECT_PLAN.md](PROJECT_PLAN.md)
- AI 协作约定（每次会话必读）：[CLAUDE.md](CLAUDE.md)
- **分析框架：[prompts/ANALYST_BRIEF.md](prompts/ANALYST_BRIEF.md)** —— 阶段问题、基线层级、输出契约。
  复盘写得不好用，改的是这个文件。

## 输出语言

工具产出的一切文字都是**中文**。英雄 / 装备 / 技能名来自 `data/lang/lexicon.json`，
由 Valve 官网 datafeed 生成，所以用的是游戏里的官方译名（`黑皇杖` 而不是「黑王杖」，
`不朽尸王` 而不是「尸王」）。词典双语，可以互查：

```bash
python3 scripts/lexicon.py 闪烁匕首
python3 scripts/lexicon.py "Blink Dagger"
```

## 管线

```bash
# 0) 官方中英词典（跑一次；大版本更新后重跑）
python3 scripts/build_lexicon.py

# 1) 拉比赛。--request-parse 会给未解析的比赛提交解析请求
python3 scripts/sync.py --limit 20 --request-parse

# 2) 个人基线 T1/T2（纯计算）—— 必须跑在 extract.py 之前
python3 scripts/baselines.py

# 3) 公开对局基线 T3/T4/T5（联网，缓存 7 天）
python3 scripts/meta_baselines.py

# 4) 大 JSON → slim JSON（纯计算）
python3 scripts/extract.py --all

# 5) 每场生成一个自包含的分析输入包
python3 scripts/build_analysis_input.py --all

# 6) 看板数据
python3 scripts/build_dashboard.py

# 7) 直接看。不起服务器、不 build。
open dashboard/index.html
```

## 基线层级

没有基线就不许下论断，每个基线都要带来源和样本量。

| 层 | 基线 | 来源 |
|---|---|---|
| T1 | 我自己在这个英雄上的赢局中位数 vs 输局中位数 | 我自己的历史 |
| T2 | 我自己在这个英雄上的中位数 | 我自己的历史 |
| T3 | 该英雄的公开分位数曲线 | OpenDota `/benchmarks` |
| T4 | 装备成型时间 → 胜率 | OpenDota `/scenarios/itemTimings` |
| T5 | 各阶段出装流行度 | OpenDota `/heroes/{id}/itemPopularity` |

T4 是唯一与胜负直接挂钩的外部基线。读法要对：一个桶统计的是「在该时间窗口内**首次**拿到该装备」
的对局，是直方图，不是「第 X 分钟前拥有」。
T5 是流行度，流行度不是胜率，永远不能证明某个出装是对的。

## 分析环节

第 5 步产出 `data/analysis_input/{match_id}.md`，它是**自包含**的：指标、基线、分析框架、
输出契约全都在这一个文件里。由一个隔离的 sonnet subagent 只读这一个文件，产出
`ledger/{date}-{match_id}.md`。它不联网、不能读 `data/raw/`、不能读仓库里任何其他文件。

## 解析是硬门槛

OpenDota 的时间轴数据（经济曲线、出装时间、团战）**只有已解析的比赛才有**。
未解析的比赛走降级模式，标记 `data_quality: unparsed_degraded`，看板上带橙色徽章。
回放会在 Valve 服务器上过期，太老的比赛会永久无法解析。
