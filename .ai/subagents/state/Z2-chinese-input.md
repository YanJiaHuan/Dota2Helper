# Z2 — 分析输入包改回中文

status: done

## 计划
1. 读 prompts/ANALYST_BRIEF.md（已是中文，T1-T5 阶段化框架）
2. 读现状 scripts/build_analysis_input.py（英文版，结构正确）
3. 读真实 slim 样本 8963141125.json（parsed）、8441439741.json（unparsed_degraded）
4. 读 data/baseline/meta/85.json 确认 item_timings / lane_roles / item_popularity 字段形状
5. 检查 scripts/lexicon.py —— 发现另一个 worker（L1）已经落地 lexicon.item_display()，
   中文优先、词典缺项时显式标注（不是静默回退英文），直接改用它替换原来的 item_en()
6. 整体重写 scripts/build_analysis_input.py：全部输出文案改中文，章节标题用任务给定的原文，
   四条"原样保留语义"的关键句一字不差抄入，算术逻辑/T1-T5 接线/major_items 处理全部不动
7. 跑 --all 生成 data/analysis_input/*.md，跑验收脚本，人工核对 F.2 / C / E 节输出

## 已完成
- 全文重写 scripts/build_analysis_input.py（中文输出），改动点：
  - 模块 docstring 更新为中文，说明改用 lexicon 中文显示名
  - item_display() 改调 lexicon.item_display()（中文优先）而不是原来的 lexicon.item_en()
  - VERSION_CHANGES 六条译成中文，与 CLAUDE.md §2 / ANALYST_BRIEF.md §五 对齐
  - METRIC_ROWS 标签译中文（GPM/XPM/KDA 保留缩写）
  - 全部 na_* 占位函数、table 表头、章节标题（B~J，含 E.1-E.4、F.1-F.4）改中文
  - fmt_num/fmt_signed/fmt_min 的 "n/a" 统一改成"无数据"
  - percentile_band() 的 below/above/at/between 改中文，全角括号
  - 四条要求"意思一个字不许丢"的关键句按任务原文抄入：
    F.1 阈值声明、F.2 归桶规则、F.2 读法声明、F.3 声明、F.4 声明
  - E.3 追加"穿越点只从第 5 分钟起统计..."；E.4 追加"这是背景描述，不是判断..."；
    H 追加"加点顺序没有公开胜率基线..."；C 节 T3 rate 行追加"已按本场时长换算..."
  - 差值格式改用全角括号，如 +71（+14.5%），与任务示例一致
  - "是"/"否" 替代 yes/no；"天辉"/"夜魇" 替代 Radiant/Dire；"胜"/"负" 替代 Win/Loss
  - 保留英文原文的：match_id/lane_role/data_quality/rank_tier 等字段名；
    off_lane/top_lane/lane_unknown/parsed/unparsed_degraded 等枚举值；
    slim 里由 extract.py/meta_baselines.py 生成的说明字符串（disclaimer、formula、
    participation_rule、early_death_rule、opponent_note、item_timings 的 note 等）——
    这些原样引用，不做翻译，因为脚本不碰这些文件的输出内容
- 跑 `python3 scripts/build_analysis_input.py --all` 成功，生成 2 个文件
- 跑验收脚本：两个文件都含全部章节标题，都含中文
- 空单元格 / `-` 占位检查：0 处

## 正在做
（无，主体已完成，等待最终人工审阅结果记录）

## 下一步
无阻塞。如果 F.2 里的装备名后续被 extract.py 那边转成中文，本文件不需要跟着改
（本脚本本来就是原样使用 slim 的 display 字段）。

## 改动文件
- scripts/build_analysis_input.py（重写，白名单内）
- data/analysis_input/8963141125.md（生成物）
- data/analysis_input/8441439741.md（生成物）

## 验证输出

`python3 scripts/build_analysis_input.py --all` 处理全部 23 个 slim 文件，无报错，全部生成。

章节完整性 + 中文检查（两个验收样本）：
```
data/analysis_input/8963141125.md 缺失章节: []
   含中文: True
data/analysis_input/8441439741.md 缺失章节: []
   含中文: True
疑似空单元格: 0 []
```

F.2（8963141125，Undying/胜）实际行（已解析局，验证真实胜率+样本量、以及"晚于最后公开桶"分支）：
```
| 奥术鞋 | 6.7 | 7 分钟 | 0.577（260） | 7 分钟：0.577（260） | +0 |
...
| 闪烁匕首 | 36.1 | 晚于最后一个公开桶（30） | 不做比较（晚于最后公开桶） | 25 分钟：0.571（140） | 不做比较（晚于最后公开桶） |
...
| 黑皇杖 | 42.8 | 晚于最后一个公开桶（30） | 不做比较（晚于最后公开桶） | 25 分钟：0.478（69） | 不做比较（晚于最后公开桶） |
```
符合验收要求：奥术鞋有真实胜率(0.577)和样本量(260)；闪烁匕首、黑皇杖没有被硬塞进 30 分钟桶，
而是标注"晚于最后一个公开桶（30）"、不做比较。

C 节格式抽查（8963141125）：GPM 行 `+71（+14.5%）`，与任务要求的差值格式完全一致；
T3 rate 指标行都带"（已按本场时长换算成每分钟，以对齐公开指标的口径）"。

降级局（8441439741）E/F.1/F.2/F.4/G 抽查：均为单行"数据缺失：……"说明，无编造、无插值。
E.4（该英雄各分路公开胜率）和 F.3（大家实际在出什么）在降级局里正常输出完整数据，
不受本场解析状态影响——符合"E.4 和 F.3 是英雄层面公开数据，与本场解析状态无关"的要求。

占位符函数单元测试（模拟各类基线缺失分支）：
```
该英雄暂无公开基线（请先跑 scripts/meta_baselines.py）[hero_id=9999]
基线不可用（n=2，需要 ≥3 场）
基线不可用（n=0，需要 ≥3 场）
基线不可用（公开数据里没有这件装备）
基线不可用（该指标未在 data/baseline/personal.json 中统计）
基线不可用（该指标没有公开分位数）
```
无一处出现空字符串、`-`、或 0 顶替基线缺失。

`git status --short` 只出现白名单相关路径（data/、scripts/、.ai/ 均为原本已是 untracked
的顶层目录，无新增顶层条目）。

## 与契约不符 / 需要如实汇报的点

1. **item_display() 换掉了取名来源**：任务原文让"你的代码只管把 slim 给的 display 原样用上"，
   但 F.2 的 top8（未购买）候选装备、以及 F.3 整节的装备流行度列表，这两处 meta 文件只给
   `key`（如 `arcane_boots`），没有给中文 display——原脚本用 `lexicon.item_en(key)` 取英文名，
   这与"全中文"要求直接冲突。检查后发现另一个 worker（L1-lexicon）已经在 scripts/lexicon.py
   落地了 `item_display(key)`（中文优先，词典缺项时显式标注 `<未知装备_x>` 而不是静默吐英文），
   于是把本文件的 `item_display()` 辅助函数从调用 `lexicon.item_en` 改成调用
   `lexicon.item_display`。lexicon.py 本身没有改动，只是换了调用的函数名。
   若这个判断不对（比如 lexicon.item_display 的语义后续会变），请告知，我可以退回。
2. **slim 里仍有一批英文字符串会原样出现在中文输出里**：`win_probability_proxy.disclaimer` /
   `.formula`、`teamfights.participation_rule` / `.early_death_rule`、
   `lane_matchup.opponent_note` / `lane_gold_at_10.note`、meta 文件 `item_timings[k].note`——
   这些全部来自 extract.py / meta_baselines.py（白名单外），任务要求"原样引用"，所以按契约
   保留了英文原文，没有做任何翻译加工。等另一个 worker 把 extract.py 转完中文后，这些字段
   会自动变中文，不需要改本文件。
3. 8963141125 的 hero_display 字段（"Undying"）目前仍是英文——同样来自 extract.py，
   不在本任务白名单内，按要求"原样用上"未做处理。
