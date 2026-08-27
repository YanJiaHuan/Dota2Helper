## 这个 PR 做了什么

Dota2Helper V0.1：从 OpenDota 拉取比赛 → 抽取指标 → 挂基线 → 隔离 AI 复盘 → 静态看板，
全链路跑通，用最近三场比赛作为数据来源。

## 主要组成

**数据管道**（`scripts/`）
- `sync.py` 拉取比赛、维护 `data/index.json`、提交并轮询解析请求，幂等
- `extract.py` 1–2MB 的 raw JSON → <14KB 的 slim JSON，纯计算不联网
- `baselines.py` 个人基线（T1/T2），12 个指标的赢局/输局中位数分裂
- `meta_baselines.py` 公开对局基线（T3/T4/T5），18 个英雄
- `build_lexicon.py` / `lexicon.py` Valve 官方中英词典
- `build_analysis_input.py` 生成自包含的分析输入包
- `build_dashboard.py` + `dashboard/index.html` 零依赖静态看板

**分析框架**（`prompts/ANALYST_BRIEF.md`）—— 这是本 PR 的核心资产
- 四个阶段各一个问题：对线 0–10 / 首个装备时间点 10–20 / 团战 20–30 / 收尾 30+
- T1–T5 基线层级，每条论断必须写明层级、来源、样本量
- 可控性三分类，只有可控项才给行动建议
- 五段式输出契约：`[维度] 观测值 | 基线 | 差距 | 可控性 | 下一把怎么做`

**AI 复盘管线** —— 每场派一个隔离的 sonnet subagent，只喂
`data/analysis_input/{match_id}.md` 一个文件，不联网、不读 `data/raw/`、不读仓库其他文件，
产出 `ledger/{date}-{match_id}.md`。

## 为什么这么设计

**基线层级是为了不编数字。** 简报的硬规则是「禁止编造基线数字」。找到了两个真实的外部数据源：
- `GET /benchmarks?hero_id=` → 该英雄的公开分位数曲线（T3）
- `GET /scenarios/itemTimings?hero_id=` → **装备成型时间 → 胜率**，带样本量（T4）

T4 是唯一和胜负直接挂钩的外部基线，让「跳刀应该几分钟出」这类问题第一次有了数据答案，
而不是靠模型编一个「标准时间」。

**输出语言统一中文。** 之前中英混用的根因是 `extract.py` 里一张手写的、只覆盖部分装备的
映射表，查不到就静默退回英文。那张表已删除，改为从 Valve 官网 datafeed 构建官方词典
（127 英雄 / 507 装备 / 2784 技能），回退是显式的 `<未知装备_xxx>`，不会伪装成正常输出。

## 实测推翻了简报/契约的几处假设

1. **`/scenarios/itemTimings` 的时间桶不是累计，是直方图。** 我第一版调研写错了。
   证据：18 个英雄 1269 个 item 里 473 个的桶计数中途下降，累计口径下不可能。
   总样本量改为各桶之和；措辞改为「在约 N 分钟窗口首次拿到该装备的那批对局」。
2. **对位判定必须用物理路 `lane`，不能用 `lane_role`。** 三号位 `lane_role=3` 打的是敌方
   `lane_role=1`，按 lane_role 配对永远匹配不上——修复前两场都是 `available: false`。
3. **`file://` 下不能用 `fetch`**，会被 CORS 拦截导致页面空白。看板改用
   `data.js` 注入 `window.DOTA_DATA`，`<script src>` 同步加载。
4. **`/players/{id}/matches` 传 `project` 参数会覆盖默认字段集**，`hero_id` 不再返回。
5. **`baselines.py` 必须跑在 `extract.py` 之前**，否则旧基线会被固化进 slim。
6. **简报 §11 声称已存在的 `scripts/recent.py` 并不存在**，`sync.py` 是从零写的。

## 审阅时请注意

- **`config/heroes.yaml` 的核心装表是未经验证的占位。** T4 数据显示尸王的真实高频装是
  奥术鞋 / 阿哈利姆魔晶 / 梅肯斯姆 / 卫士胫甲 / 闪烁匕首 / 相位鞋，配置表里写的三件一件都不在。
  已在文件头加 NOTE，并要求分析时不得把「漏了核心装」当成缺点。**这张表需要使用者拍板。**
- **胜率代理曲线不是 Valve 的预测。** OpenDota 任何端点都不提供客户端里那条曲线。
  自建了一个逻辑回归代理模型，公式写死在代码里，每一处引用都强制带
  「本地代理模型，未经校准」的标注。
- **8441439741 永久无法解析**（2025-08-31 的比赛，Valve 回放已过期），走降级模式，
  产出标 `data_quality: unparsed_degraded`，看板上有橙色徽章。
- 词典还有 1 个 ability_id 补不上（`special_bonus_unique_furion_8`），两个官方来源都只有它的
  命石变体，应是命石移除后的遗留 id，如实标 `<未知技能_1620>`，没有做模糊匹配去凑。

## 怎么验

```bash
python3 scripts/build_lexicon.py
python3 scripts/sync.py --limit 20 --request-parse
python3 scripts/baselines.py
python3 scripts/meta_baselines.py
python3 scripts/extract.py --all
python3 scripts/build_analysis_input.py --all
python3 scripts/build_dashboard.py
open dashboard/index.html
```
重复跑是幂等的。看板不需要服务器、不需要 build。

🤖 Generated with [Claude Code](https://claude.com/claude-code)
