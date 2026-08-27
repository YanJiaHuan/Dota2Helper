# Z4 — 补两个中文覆盖漏洞

status: done

## 白名单
scripts/build_lexicon.py, scripts/lexicon.py, scripts/extract.py,
data/、.cache/ 下生成物, 本状态文件。

## 计划
1. build_lexicon.py：新增合并 Valve 官方本地化文件（abilities_english/schinese.txt，
   dotabuff/d2vpkr 镜像）的逻辑，补齐 datafeed abilitylist 缺失的 ability_id
   （主要是天赋 special_bonus_*）。只新增缺失 id，不覆盖 datafeed 已有条目；
   新条目标 source: valve_localization，datafeed 条目标 source: datafeed。
   缓存到 .cache/localization/，7 天 TTL，--refresh 强制重下。
2. lexicon.py：核对 ability_display 在天赋补进来后能否正常返回中文，函数签名/
   回退策略不动。
3. extract.py：all_players[]、lane_matchup.opponent、lane_matchup.opponents[]
   各加一个 hero_display 字段（新增字段，不改现有字段，hero_name 不动）。
4. 重跑 build_lexicon.py --refresh -> extract.py --all --force，跑契约给的自查脚本。

## 已完成
1. build_lexicon.py：
   - 新增 `fetch_localization_file(language, refresh)`：下载/缓存
     `abilities_{english,schinese}.txt`（dotabuff/d2vpkr 镜像），`utf-8-sig` 解码，
     缓存到 `.cache/localization/`，7 天 TTL，节流/重试策略与现有 datafeed 抓取一致。
   - 新增 `parse_ability_tooltips(text)`：正则 `^\s*"([^"]+)"\s+"((?:[^"\\]|\\.)*)"`
     逐行提取，只保留 key 以 `dota_tooltip_ability_`（大小写不敏感）开头的条目，
     去前缀后作为 internal name 的小写形式，value 原样保留（含 `{s:bonus_xxx}`
     占位符，未做任何删改/填值）。
   - 新增 `supplement_abilities_from_localization(abilities, abilities_by_internal, refresh)`：
     用 `od_client.constants("ability_ids")`（复用现有本地缓存，未改 od_client.py）拿到
     完整 ability_id -> internal name 全集，逐个跳过已在 `abilities` 表里的 id
     （**不覆盖 datafeed 条目**），对缺失的 id 按 internal name 在两个本地化文件的
     解析结果里查 en/zh，找到就补进 `abilities`，标 `"source": "valve_localization"`；
     全部查不到的天赋记入 unresolved 列表并打印 WARNING。
   - `build_abilities()` 里原有 datafeed 条目补 `"source": "datafeed"`。
   - `main()`：合并后重算 counts（新增 `abilities_datafeed` /
     `abilities_valve_localization` / `abilities_valve_localization_talents` 三个子计数），
     `source`/`source_note` 改写为说明两个来源已合并、各自的作用范围、`source` 字段
     的含义、valve_localization 不覆盖 datafeed。
   - 修了一个实测才暴露的边界问题：`od_client.constants("ability_ids")` 里混了一个
     非纯数字 key（`"3060,1617" -> templar_assassin_hidden_gates`），不是合法
     ability_id，原逻辑 `int(aid_str)` 会直接抛异常。加了 `aid_str.isdigit()` 判断
     跳过并计数打印，不是契约要求的功能，但不跳过就没法跑通，如实记录在这里。
2. lexicon.py：未改动任何函数签名/逻辑。核对过 `ability_display` 在新 schema
   （多了 `source` 字段）下工作正常——它只读 `zh`/`en`，`source` 字段不影响。
3. extract.py：三处各加一行 `"hero_display": lexicon.hero_display(...)`：
   - `lane_matchup` 里的 `opp_block(p)` 函数（同时覆盖 `opponent` 和 `opponents[]`，
     两者都由这个函数产出，一处改动即可）
   - `all_players` 循环体
   `hero_name` 字段全部未动。
4. 已按顺序重跑 `python3 scripts/build_lexicon.py --refresh` →
   `python3 scripts/extract.py --all --force`，并执行契约给的两段自查脚本，
   结果见下方「验证输出」。

## 正在做
（无，任务已完成）

## 下一步
（无。留给上游：`special_bonus_unique_furion_8`（ability_id 1620）在两个来源里都查不到
——不是本次改动能修的缺口，细节见下方「未解决的缺口」。）

## 改动文件
- scripts/build_lexicon.py
- scripts/extract.py
- data/lang/lexicon.json（build_lexicon.py 重新生成）
- data/slim/*.json（extract.py --all --force 重新生成，23 场）
- data/index.json（extract.py 重跑时更新 extracted/slim_path）
- .cache/localization/abilities_english.txt、abilities_schinese.txt（新建，build_lexicon.py 产出的缓存）
- .cache/constants_ability_ids.json（mtime 更新，内容不变——TTL 内命中缓存，未重新请求）
- .ai/subagents/state/Z4-gaps.md（本文件）

## 验证输出

`python3 scripts/build_lexicon.py --refresh`（节选 stderr）：
```
itemlist: skipped 37 placeholder row(s) (empty name_english_loc)
abilitylist: skipped 265 placeholder row(s) (empty name_english_loc)
GET https://raw.githubusercontent.com/dotabuff/d2vpkr/master/dota/resource/localization/abilities_english.txt
GET https://raw.githubusercontent.com/dotabuff/d2vpkr/master/dota/resource/localization/abilities_schinese.txt
localization merge: +347 ability id(s) added (329 of them talents); skipped 1 malformed
(non-numeric) ability_id key(s) from OpenDota constants
WARNING: 53 talent ability id(s) still unresolved after localization merge (not in en or
zh localization file): 493=special_bonus_unique_vengeful_spirit_8, ... 1620=special_bonus_unique_furion_8,
... 8347=special_bonus_unique_marci_dispose_range
abilities: 2437 from datafeed + 347 from valve_localization (329 talents) = 2784 total
wrote data/lang/lexicon.json: {'heroes': 127, 'items': 507, 'abilities': 2784,
'abilities_datafeed': 2437, 'abilities_valve_localization': 347,
'abilities_valve_localization_talents': 329}
```
（53 个仍未解决的天赋绝大多数是历史版本/已重做技能的旧 ability_id——如
`special_bonus_unique_dark_seer_8/9/10/11/12/15`、`special_bonus_unique_morphling_2..6`，
Dark Seer 和 Morphling 的天赋在近几个版本大改过，这些 id 大概率是旧版天赋在
OpenDota 常量表里的历史残留，不在当前 23 场比赛的加点数据里出现过，故未影响
本次回退标记扫描结果。）

第一段检查脚本真实输出：
```
counts: {'heroes': 127, 'items': 507, 'abilities': 2784, 'abilities_datafeed': 2437,
'abilities_valve_localization': 347, 'abilities_valve_localization_talents': 329}
abilities by source: {'datafeed': 2437, 'valve_localization': 347}
talent entries: 1699
   303 special_bonus_unique_jakiro_dualbreath_cooldown | en: -{s:bonus_AbilityCooldown}s Dual Breath Cooldown | zh: -{s:bonus_AbilityCooldown}秒 冰火交加冷却
   318 special_bonus_unique_lich_5 | en: Chain Frost Unlimited Bounces | zh: 连环霜冻无限弹跳
   323 special_bonus_unique_luna_lunar_orbit_glaive_count | en: +{s:bonus_rotating_glaives} Lunar Orbit Glaive | zh: +{s:bonus_rotating_glaives} 环月战刃
   324 special_bonus_unique_earth_spirit_4 | en: +{s:bonus_distance} Rolling Boulder Distance | zh: +{s:bonus_distance} 巨石翻滚距离
   332 special_bonus_unique_pudge_5 | en: -{s:bonus_AbilityCooldown}s Meat Hook Cooldown | zh: -{s:bonus_AbilityCooldown}秒 肉钩冷却
```
（注意：1699 条「talent entries」里包含了 datafeed 本来就有的天赋条目，不是全部来自
valve_localization——datafeed 的 2437 条里本来就混了一部分天赋，只是不全，这也是为什么
`abilities_valve_localization_talents`（329）比这里的 1699 小很多。）

`python3 scripts/extract.py --all --force`（尾部）：
```
[extract] 8963141125 超预算，级 1：逐分钟数组降采样到每 2 分钟
[extract] 8963141125 仍超预算，级 2：丢弃逐分钟原始数组，团战只留最差 6 场
[extract] 8963141125 -> data/slim/8963141125.json (14033 B, parsed)
...(其余 21 场正常输出)...
共抽取 23 场比赛，幂等跳过 0 场
```

第二段检查脚本真实输出：
```
回退标记命中: 1 [('8440827079.json', '<未知技能_1620>')]
阵容: [('Undying', '不朽尸王'), ('Spirit Breaker', '裂魂人'), ('Drow Ranger', '卓尔游侠'), ('Ogre Magi', '食人魔魔法师'), ('Dragon Knight', '龙骑士')]
主对位: Kez -> 凯
加点前6: ['腐朽', '墓碑', '腐朽', '墓碑', '噬魂', '血肉傀儡']
最大 slim: (14033, '8963141125.json') 预算 14336；超预算: []
```

`git status --short`：与动手前的基线（见下）完全一致，没有出现白名单外的新增路径：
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

## 未解决的缺口（如实报告，未掩盖）

**回退标记命中数是 1，不是 0。**

`data/slim/8440827079.json` 里 Nature's Prophet 15 级天赋 `ability_id=1620`
（`special_bonus_unique_furion_8`）仍显示 `<未知技能_1620>`。查过原因：

- `.cache/constants_ability_ids.json` 确认 1620 = `special_bonus_unique_furion_8`（真实存在的
  ability_id，不是脏数据）。
- 在 `abilities_english.txt` 里搜索 `special_bonus_unique_furion` 前缀，只找到：
  `special_bonus_unique_furion`（无数字后缀）、`_2` 到 `_7`、
  `_8_facet_furion_soothing_saplings`、`_8_facet_furion_natures_profit`、
  `_sprout_treant_duration`、`_teleportation_barrier` ——**没有裸的 `_8` 这个 key**。
  只有两个带 `_facet_` 后缀的变体。
- 推测：`special_bonus_unique_furion_8` 是命石（facet）机制移除前后遗留的技能 id，
  Valve 本地化文件里对应的文案现在拆分成了两个 facet 专属 key，裸 key 本身在
  Valve 官方本地化文件里已经不存在了。CLAUDE.md §2 明确记了「命石（Facets）全部移除」
  是本次断层期的重大变动之一，这大概率是同一件事的另一个表现。
- 按契约「不许自己再写回退逻辑」的要求，没有做模糊匹配/猜测哪个 facet 变体对应正确
  文案去强行凑上——那样等于编造，比留着 `<未知技能_1620>` 更危险。如实报告，交给上游
  判断要不要做进一步处理（例如显式收录这条为已知的、无法解析的旧 id）。

除此之外，前一轮（Z1）报告的另外 4 个缺口全部已解决：
- 963 = special_bonus_unique_tidehunter_9 -> 锚击攻击力 ✓
- 6489 = special_bonus_unique_snapfire_3 -> 龙炎饼干冷却 ✓
- 1176 = special_bonus_unique_legion_commander_pta_movespeed -> 强攻移动速度 ✓
- 7395 = special_bonus_unique_legion_commander_5 -> 范围型强攻 ✓

## 与契约字面不完全一致的地方
1. `od_client.constants("ability_ids")` 返回值里混了一个非纯数字 key
   （`"3060,1617"`），契约没提到这个情况，原始实现按 `int(aid_str)` 直接转换会崩，
   加了 `isdigit()` 过滤并计数打印。这是运行时暴露的真实边界情况，不是我编的假设。
2. 回退标记命中数是 1（不是契约期望的 0），细节见上方「未解决的缺口」。
