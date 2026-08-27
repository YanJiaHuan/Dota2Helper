# Z1 — 数据层输出改回中文

status: done

## 白名单
scripts/extract.py, scripts/sync.py, scripts/baselines.py, scripts/od_client.py,
config/heroes.yaml, data/、.cache/ 下生成物, 本状态文件。

## 计划
1. extract.py：`item_display_by_key` / `item_entry_by_id` / `ability_name` 改用
   `lexicon.item_display` / `item_display_by_id` / `ability_display`（删掉手写回退）；
   `me.hero_display` 改用 `lexicon.hero_display`，`me.hero_name` 不动。
   四条规则字符串（participation_rule / early_death_rule / disclaimer / major_item_rule）
   及所有 notes / reason / note / sample_warning / ref_source 译回中文。
   控制台 print 译回中文。字段名、阈值、计算逻辑不动。
2. baselines.py：split_note 译回中文，控制台 print 译回中文。指标集合/过滤条件不动。
3. sync.py / od_client.py：控制台 print 译回中文；sync.py 摘要表表头 + 胜/负 译回中文。
4. config/heroes.yaml：display 改成 lexicon 官方中文名。
5. 重新生成 baselines.py → extract.py --all --force，跑自查脚本。

## 已完成
1. extract.py：`item_display_by_key`/`item_entry_by_id`/`ability_name` 改为纯委托
   `lexicon.item_display`/`item_display_by_id`/`ability_display`，删掉手写回退（含整个
   `_ability_names` + `constants("ability_ids")` 回退分支）。`me.hero_display` 改用
   `lexicon.hero_display`；`me.hero_name` 未动。四条规则字符串、`major_item_rule`、
   `notes[]` 全部条目、`lane_matchup.reason`/`opponent_note`、`lane_gold_at_10.note`、
   `teamfights.per_fight_note`、`baseline.sample_warning`/`split_note`（未命中英雄时的
   默认值）、`stall_windows[].ref_source`、`LANE_NAMES`（my_lane_name 用「下路/中路/上路」，
   与保持英文枚举不变的 `LANE_ROLE_NAMES`/`lane_role_name` 区分开）全部译回中文。
   所有 `[extract]` 控制台 print（含 tier1/tier2 超预算提示、skip、完成汇总）译回中文。
   字段名、阈值（MAJOR_ITEM_COST/CROSSING_MIN_MINUTE/0.6 等）、WP_FORMULA、计算逻辑未动。
2. baselines.py：`split_note` 由 `"insufficient sample"` 改为 `"样本不足"`；3 条控制台
   print 译回中文。METRICS 集合、过滤条件、n<3→null 规则未动。
3. sync.py：`[sync]` 系列 print 译回中文；摘要表表头改为
   `match_id / 时间 / 英雄 / 胜负 / 时长 / parsed`；胜负列值改为 `胜`/`负`；
   `real network requests` 改为 `真实网络请求数`。`rec["hero_name"]` 本身仍是英文
   （见下方「判断记录」）。
4. od_client.py：3 处 `[od]` print 里的英文提示语译回中文（网络错误 / WARNING 文案）；
   状态码那行本来就没有叙述性英文，未动。`hero_name()` 函数逻辑未动。
5. config/heroes.yaml：9 个英雄的 `display` 全部换成 `lexicon.hero_display(hero_id)` 的
   官方中文名（斧王/潮汐猎人/不朽尸王/玛尔斯/军团指挥官/育母蜘蛛/狼人/米波/半人马战行者），
   与旧手写值有出入的两处已按官方名更正（hero 85 尸王→不朽尸王，hero 96
   Centaur Warrunner→半人马战行者）。文件头 NOTE（core_items 未验证、不要把「漏了核心装」
   当缺点）已译成中文，语义未改；`core_items` 数组值一个未动。
6. 已按顺序重跑 `python3 scripts/baselines.py` → `python3 scripts/extract.py --all --force`，
   并执行契约里的两段自查脚本，结果见下方「验证输出」。

## 正在做
（无，任务已完成）

## 下一步
（无。留给上游：是否需要给 lexicon 的 abilities 表补上英雄天赋/`special_bonus_*` 条目，
见下方「验证输出」里的回退命中详情——那是 build_lexicon.py 的范畴，不在本任务白名单内。）

## 判断记录（与契约字面不完全一致的地方，如实记录）
- `all_players[].hero_name` 和 `lane_matchup.opponent/opponents[].hero_name`：契约只明确
  `me.hero_display`（中文）与 `me.hero_name`（英文键，不动）的区分，没有提到给
  all_players / opponent 也加一个中文展示字段。这两处目前仍调用 `od_client.hero_name`
  （英文，OpenDota 原始 localized_name），我按「未被点名的字段维持原样」处理，
  不新增字段、不改值，避免在没有契约依据的情况下改变 build_analysis_input.py
  （不许碰的文件）实际消费的字段语义。如果这个判断不对，需要在 build_analysis_input.py
  那边同步加 `hero_display` 字段读取逻辑，这不在本任务白名单内。
- 同理，`sync.py` 的 `rec["hero_name"]`（写入 data/index.json，且打印在摘要表「英雄」列）
  维持英文（`od_client.hero_name`）不变，只翻译了表头文字和胜负文案。契约第 3 节原文
  只要求「摘要表表头恢复成...，胜负列用 胜/负」，没有要求英雄名本身变中文，按字面执行。

## 改动文件
- scripts/extract.py
- scripts/baselines.py
- scripts/sync.py
- scripts/od_client.py
- config/heroes.yaml
- data/baseline/personal.json（baselines.py 重新生成）
- data/slim/*.json（extract.py --all --force 重新生成，23 场）
- data/index.json（extract.py 重跑时更新 extracted/slim_path）
- .ai/subagents/state/Z1-chinese-data.md（本文件，新建）

## 验证输出

`python3 scripts/baselines.py`：
```
样本：共 200 场 -> 有效 199 场（排除 1 场挂机/早退局）
总胜率：111/199 = 0.558
英雄数：34，已写入 data/baseline/personal.json
```

`python3 scripts/extract.py --all --force`（节选）：
```
[extract] 8963141125 超预算，级 1：逐分钟数组降采样到每 2 分钟
[extract] 8963141125 仍超预算，级 2：丢弃逐分钟原始数组，团战只留最差 6 场
[extract] 8963141125 -> data/slim/8963141125.json (13676 B, parsed)
[extract] 8962919784 -> data/slim/8962919784.json (12709 B, parsed)
...(其余 21 场 unparsed_degraded / parsed 正常输出)...
共抽取 23 场比赛，幂等跳过 0 场
```

两场比赛自查（契约给的检查脚本，真实输出）：
```
== 8963141125 Undying | 不朽尸王 | lane 上路
   大件: [('奥术鞋', 6.7), ('振魂石', 19.9), ('赛莉蒙妮之冠', 22.2), ('玲珑心', 22.5), ('板甲', 30.1), ('坚韧球', 35.5)]
   终局装备: ['清莲宝珠', '黑皇杖', '闪烁匕首', '卫士胫甲', '玲珑心', '灵魂之戒']
   技能: ['腐朽', '墓碑', '腐朽', '墓碑']
   参团规则: 团战时间窗内 damage>0 或 deaths>0 记为参与
   早死规则: 该团战内我死亡 ≥1 次且该团战持续 ≤8 秒记为早死。OpenDota 不提供团战内逐次死亡的时间戳，所以这是原定「3 秒内早死」规则的一个明确降级近似。
   免责声明: 本地代理模型，不是 Valve 客户端里的胜率预测。未经校准的启发式，只能用来定位局势拐点，绝不许当作真实胜率引用。
   notes: ['超预算：逐分钟数组已降采样到每 2 分钟', '超预算：已丢弃逐分钟原始数组，只保留分钟锚点与曲线']
   baseline.sample_warning: 该英雄已有 20 场，达到模式认定门槛
== 8962919784 Centaur Warrunner | 半人马战行者 | lane 上路
   大件: [('先锋盾', 4.7), ('闪烁匕首', 12.4), ('恐鳌之戒', 16.7), ('恐鳌之心', 20.3), ('掠夺者之斧', 20.3), ('阿哈利姆魔晶', 21.9)]
   终局装备: ['压制之刃', '洞察烟斗', '闪烁匕首', '先锋盾', '守护指环', '恐鳌之心']
   技能: ['马蹄践踏', '双刃剑', '反伤', '反伤']
   notes: ['该英雄未配置核心装']
   baseline.sample_warning: 该英雄仅 1 场，样本不足——只记事实，不下结论
最大 slim: (13676, 'data/slim/8963141125.json') 预算 14336
超预算: []
```

回退标记扫描（全部 23 个 slim 文件）：
```
回退标记命中: 6
('data/slim/8440827079.json', '<未知技能_1620>')
('data/slim/8439856848.json', '<未知技能_963>')
('data/slim/8440662493.json', '<未知技能_6489>')
('data/slim/8439946453.json', '<未知技能_1176>')
('data/slim/8439946453.json', '<未知技能_7395>')
('data/slim/8438486372.json', '<未知技能_1176>')
```
**不是 0，如实报告，未掩盖。** 逐个查过：这 5 个 ability_id 在 `data/lang/lexicon.json` 的
`abilities` 表（2437 条）里完全不存在（en/zh 都没有），不是「有英文缺中文」的那种缺失，是
「lexicon 压根没收录」。用 OpenDota 本地缓存 `.cache/constants_ability_ids.json` 反查，
5 个全部是英雄天赋（talent，`special_bonus_*` 系列）：
- 1620 = special_bonus_unique_furion_8
- 963  = special_bonus_unique_tidehunter_9
- 6489 = special_bonus_unique_snapfire_3
- 1176 = special_bonus_unique_legion_commander_pta_movespeed
- 7395 = special_bonus_unique_legion_commander_5

结论：`lexicon.json` 的 507 装备 / 127 英雄确认零缺失，但 2437 条 abilities 表看起来没有覆盖
英雄天赋树的 `special_bonus_*` 条目（至少这 5 个不在）。这是 `build_lexicon.py` 抓取范围的
问题，不在本任务白名单内，没有去碰它；按契约要求原样报告，没有为了让「命中数为 0」这条验收
标准通过而去改 `ability_display` 再加一层回退——那正是契约明令禁止的「自己再写回退逻辑」。

`grep -n '[一-鿿]' config/heroes.yaml`：命中 display 值与 NOTE 注释，全部中文，符合预期。

`git status --short`：与动手前的基线（见下）完全一致，只有既有的顶层目录/文件条目，
没有出现白名单外的新增路径：
```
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

## 与契约字面不完全一致的地方（额外汇总，供上游审查）
1. 见上方「判断记录」：`all_players[].hero_name`、`lane_matchup.opponent(s)[].hero_name`、
   `sync.py` 里 `rec["hero_name"]` 保留英文，没有像 `me.hero_display` 一样加中文展示字段。
   契约原文只点名了 `me` 块，没提这几处，按「未点名字段维持原样」处理。
2. 回退标记命中数是 6（不是契约期望的 0），原因是 lexicon 的 abilities 表未覆盖英雄天赋
   `special_bonus_*` 系列 ability_id，细节见上方「验证输出」。这是数据源（lexicon.json /
   build_lexicon.py）的覆盖范围问题，不是本次改动引入的 bug，且不在白名单内无法修。
