# Z3 — dashboard 界面改回中文

status: done

## 计划
1. `scripts/build_dashboard.py`：未购买装备行的展示名从 `lexicon.item_en(key)` 改为
   `lexicon.item_display(key)`（中文优先，缺失时显式标注，不静默回退英文）。
2. `dashboard/index.html`：把英文界面文案全部改回中文（tab 名、卡片标题、表头、图例、
   徽章、空状态、顶部摘要行），分块编辑，每次写完 `tail -3` 确认落盘。
3. 跑 `build_dashboard.py` 重新生成 `dashboard/data.js`，跑任务里给的验证脚本，把真实
   输出贴进本文件。
4. 确认 `data/lang/lexicon.json` 存在（跑之前先确认，避免 lexicon.py 抛错阻塞整个
   dashboard 生成）——存在，689KB。

## 已完成
- `scripts/build_dashboard.py`：
  - 197 行 `lexicon.item_en(key)` → `lexicon.item_display(key)`（未购买装备行走中文词典，
    缺失时显式标注「（词典缺中文名）」而不是静默回退英文）
  - 170/173 行 `reason` 字符串改中文：`"该英雄没有公开基线（请运行 scripts/meta_baselines.py）"`
  - `main()` 里两处 `print` 改中文（缺文件报错 + 生成成功摘要）
  - 源码注释未动
- `dashboard/index.html`：全部界面文案改回中文，逐处 Edit 完成（未整文件重写），包括：
  - `<html lang="en">` → `lang="zh-CN"`
  - 三个 tab：Trends/Heroes/Match → 趋势/英雄/单场
  - 趋势视图三张卡片标题 + 图例
  - 顶部摘要行（账号/已抽取/已解析/基线样本/总胜率/生成于）
  - 无模式空状态（契约给的原文）
  - 降级徽章「未解析 · 降级数据」、降级详情行（契约给的原文）
  - 英雄卡片：低样本徽章「样本不足，继续观察」、列头（指标/全部中位数/赢局中位数/输局中位数）、
    HERO_METRICS 里补刀/死亡/时长（分钟）（GPM/XPM/KDA 保留英文缩写）
  - 单场视图：胜/负徽章、K/D/A 表头、大件时间轴说明与表头（契约给的原文，含 8 分钟启发式阈值标注）、
    装备时间点 vs 公开胜率面板（标题、说明原文、表头、not bought/after_last_bucket/low sample
    三处契约给的原文）、对比本人同英雄历史表头、最终出装、比赛走势（经济差/胜率代理曲线图例，
    含「本地代理模型，不是 Valve 客户端里的胜率预测」原文）、复盘（ledger）区块
  - match-list 里的胜/负徽章
  - markdown 渲染器里的 Frontmatter 折叠标签 → 元数据
  - lineChart 默认空状态文案「样本不足 —— 至少需要 2 场比赛」
- 全文 grep 复查（`>[A-Za-z]...<` 和 `'[A-Za-z]...'` 两种模式）确认没有遗漏的英文界面文案；
  剩余英文全部是 CSS id/class、GPM/XPM/KDA 术语、`insufficient sample` 内部标记值
  （来自 `scripts/baselines.py` 的 `split_note` 字段，不在白名单内不能碰，且它只是 JS 里
  与后端值做 `===` 比较的标记，不是显示文本，显示文本已经是「样本不足，继续观察」）。

## 正在做
无（任务完成）。

## 下一步
无。若后续 heroes.yaml / extract.py 那边的中文 worker 完成后，`hero_display` 和
`major_items[].display` 会自动变成中文（因为 dashboard 直接读 slim 的这两个字段），
不需要再改 build_dashboard.py。

## 改动文件
- scripts/build_dashboard.py
- dashboard/index.html
- dashboard/data.js（生成物，跑 build_dashboard.py 重新生成）

## 验证输出（真实运行结果）

```
$ python3 scripts/build_dashboard.py
已生成 dashboard/data.js：23 场比赛，34 个英雄，patterns_md 不存在，128267 字节

无 fetch/XHR/CDN: True
末行: </html>

英雄: Undying | 大件: [('Arcane Boots', 6.7), ('Soul Booster', 19.9), ('Tiara of Selemene', 22.2), ('Octarine Core', 22.5)]
装备时间基线可用: True
    Arcane Boots | 我的 6.7 | 桶 7 0.577 | 晚于末桶: False | 最佳 7 0.577
    Soul Booster | 我的 19.9 | 桶 20 0.565 | 晚于末桶: False | 最佳 None None
    Tiara of Selemene | 我的 22.2 | 桶 25 0.476 | 晚于末桶: False | 最佳 None None
    Octarine Core | 我的 22.5 | 桶 25 0.333 | 晚于末桶: False | 最佳 None None
    Platemail | 我的 30.1 | 桶 None None | 晚于末桶: True | 最佳 30 0.689
    Perseverance | 我的 35.5 | 桶 None None | 晚于末桶: True | 最佳 30 0.674

$ node -e "...内联 JS 语法检查..."
内联 JS 语法 OK, 20197 字符

$ git status --short
 M README.md
?? .ai/
?? .gitignore
?? CLAUDE.md
?? PROJECT_BRIEF.md
?? PROJECT_PLAN.md
?? config/
?? dashboard/
?? data/
?? ledger/
?? prompts/
?? scripts/
```
（这份 git status 和会话开始时的基线完全一致——没有白名单外的新增改动，`.ai/` 在开始时
已是 untracked，本次只是往里面加了这一份状态文件。）

未购买装备行验证（同一场 8963141125，本文件表格之外的行）：
`phase_boots → 相位鞋`、`glimmer_cape → 微光披风`、`ring_of_tarrasque → 恐鳌之戒`、
`blade_mail → 刃甲`、`ultimate_scepter → 阿哈利姆神杖`。全部中文，`lexicon.item_display`
生效。

## 阻塞/备注

**与契约不符的地方，如实记录：**

契约第 3 节假设「slim 传上来的 `display` 字段已经是中文了」，实测**还不是**——
`data/slim/8963141125.json` 里 `me.hero_display` = `"Undying"`，`major_items[].display`
也是英文（`"Arcane Boots"` `"Soul Booster"` 等）。说明改 `extract.py` 那个 worker 还没跑完
/ 还没重新生成 slim 数据。这不是本任务能修的范围（白名单明确排除 `extract.py`），dashboard
这边已经按契约把「未购买」装备行改成走 `lexicon.item_display()`（验证结果全部中文），
「已购买」的大件行和英雄名直接透传 slim 的 `display` 字段——一旦那个 worker跑完新的
extract.py 并重新生成 slim，这些行会自动变中文，不需要再改 build_dashboard.py 或 index.html。
