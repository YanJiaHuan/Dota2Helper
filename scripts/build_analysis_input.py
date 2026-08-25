#!/usr/bin/env python3
"""build_analysis_input.py —— 把 data/slim/{id}.json 转成自包含的分析输入包
data/analysis_input/{id}.md。

设计原则：所有算术都在这里用 Python 算完。消费这份输入包的分析 subagent 只做判断，
绝不自己算差值、百分比、或者归桶。每一个差距都是预先算好并印出来的。每一条基线都带
层级（T1-T5）、出处、样本量。基线缺失永远是一句明确的「基线不可用（……）」——绝不
是空单元格、一个短横线、或者 0。

输出全中文。英雄/装备/技能名一律使用上游数据给出的显示名（extract.py 产出的
display 字段，或 lexicon.py 的中文优先显示名）；本脚本自己不做任何翻译判断，
只负责原样传递或调用 lexicon 的既有中文映射。

CLI:
    python3 scripts/build_analysis_input.py [--match ID ...] [--all]
默认处理 data/slim/*.json 下的全部文件。

输入：data/slim/{id}.json、prompts/ANALYST_BRIEF.md、data/baseline/personal.json、
      data/baseline/meta/{hero_id}.json
输出：data/analysis_input/{id}.md
纯本地计算，不联网。
"""

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import lexicon  # 只读的中文/英文名查询；本脚本从不修改它
except Exception:  # pragma: no cover - lexicon.json 缺失时优雅降级
    lexicon = None

SLIM_DIR = "data/slim"
OUT_DIR = "data/analysis_input"
BRIEF_PATH = "prompts/ANALYST_BRIEF.md"
PERSONAL_PATH = "data/baseline/personal.json"
META_DIR = "data/baseline/meta"


def item_display(key):
    """尽力给出装备的中文显示名（例如 'phase_boots' -> '相位鞋'）。
    lexicon 不可用或 key 未知时退回原始 key —— 不崩，也不会返回半吊子字符串。"""
    if lexicon is None or not key:
        return key
    try:
        name = lexicon.item_display(key)
    except Exception:
        return key
    if name.startswith("<未知装备_") or name.startswith("<unknown_item_"):
        return key
    return name


# 版本变动上下文，原样对齐 CLAUDE.md 第 2 节 / ANALYST_BRIEF.md 第五节。
# 若那两处的清单变了，这里要同步改。
VERSION_CHANGES = [
    "命石（Facets）全部移除。",
    "天赋不再消耗技能点。",
    "先天技能不再随其他技能等级成长，改为固定值或按英雄等级成长。",
    "刷新球不再刷新装备冷却。",
    "一级中立装从 0:00 开始掉落。",
    "吸血改为在伤害减免/增幅之后结算。",
]

# C 节指标行：(显示标签, `me` 字段, personal.json/baseline 键, T3 基准键, is_rate)
# is_rate 为 True 表示 T3 基准键是「每分钟」速率，而 slim 里的原始值是整场总量，
# 比较前必须用 duration_min 换算成每分钟。
METRIC_ROWS = [
    ("GPM", "gold_per_min", "gold_per_min", "gold_per_min", False),
    ("XPM", "xp_per_min", "xp_per_min", "xp_per_min", False),
    ("正补", "last_hits", "last_hits", "last_hits_per_min", True),
    ("反补", "denies", "denies", "denies_per_min", True),
    ("击杀", "kills", "kills", "kills_per_min", True),
    ("死亡", "deaths", "deaths", "deaths_per_min", True),
    ("助攻", "assists", "assists", "assists_per_min", True),
    ("KDA", "kda_ratio", "kda_ratio", None, False),
    ("英雄伤害", "hero_damage", "hero_damage", "hero_damage_per_min", True),
    ("防御塔伤害", "tower_damage", "tower_damage", "tower_damage", False),
    ("治疗量", "hero_healing", "hero_healing", "hero_healing_per_min", True),
    # 净资产在 data/baseline/matches_index.json 里没有对应项（不是从 /recentMatches
    # 抓取的），所以没有 T1/T2 个人基线 —— base_key 保持 None。
    ("净资产", "net_worth", None, None, False),
    ("等级", "level", "level", None, False),
]

MIN_SAMPLE_N = 3  # Hard Rule 4 里写死的 T1/T2 基线样本门槛


# ---------------------------------------------------------------------------
# 格式化辅助函数
# ---------------------------------------------------------------------------

def fmt_num(v, decimals=2):
    """朴素数字格式化：整数不带小数点，浮点数截到 <= decimals 位。"""
    if v is None:
        return "无数据"
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        s = f"{v:.{decimals}f}".rstrip("0").rstrip(".")
        return s
    return str(v)


def fmt_signed(v, decimals=2):
    if v is None:
        return "无数据"
    n = fmt_num(abs(v) if v < 0 else v, decimals)
    return f"-{n}" if v < 0 else f"+{n}"


def na_no_baseline():
    return "基线不可用（公开数据里没有这件装备）"


def na_low_n(n):
    return f"基线不可用（n={n if n is not None else 0}，需要 ≥{MIN_SAMPLE_N} 场）"


def na_untracked_metric():
    return "基线不可用（该指标未在 data/baseline/personal.json 中统计）"


def na_no_percentile():
    return "基线不可用（该指标没有公开分位数）"


def na_no_meta(hero_id):
    return f"该英雄暂无公开基线（请先跑 scripts/meta_baselines.py）[hero_id={hero_id}]"


def table(headers, rows):
    lines = ["| " + " | ".join(headers) + " |",
             "|" + "---|" * len(headers)]
    for r in rows:
        lines.append("| " + " | ".join("" if c is None else str(c) for c in r) + " |")
    return lines


def fmt_min(sec):
    if sec is None:
        return "无数据"
    sign = "-" if sec < 0 else ""
    sec = abs(sec)
    return f"{sign}{int(sec // 60)}:{int(sec % 60):02d}"


# ---------------------------------------------------------------------------
# 数据加载
# ---------------------------------------------------------------------------

_personal_cache = None


def load_personal():
    global _personal_cache
    if _personal_cache is not None:
        return _personal_cache
    if not os.path.exists(PERSONAL_PATH):
        _personal_cache = {}
        return _personal_cache
    try:
        _personal_cache = json.load(open(PERSONAL_PATH, encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        _personal_cache = {}
    return _personal_cache


def load_personal_ns(hero_id):
    """从 personal.json 的 by_hero[hero_id] 里取每个指标、每个切分的样本量 n。"""
    personal = load_personal()
    hero = personal.get("by_hero", {}).get(str(hero_id), {})
    out = {"all": {}, "wins_only": {}, "losses_only": {}}
    for split in out:
        for key, blk in (hero.get(split) or {}).items():
            out[split][key] = blk.get("n")
    return out


_meta_cache = {}


def load_meta(hero_id):
    if hero_id in _meta_cache:
        return _meta_cache[hero_id]
    path = os.path.join(META_DIR, f"{hero_id}.json")
    if not os.path.exists(path):
        _meta_cache[hero_id] = None
        return None
    try:
        data = json.load(open(path, encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        data = None
    _meta_cache[hero_id] = data
    return data


def percentile_band(value, pct_dict):
    """返回 `value` 落在分位数字典（键为字符串分数 "0.1".."0.99" -> 阈值）里的
    可读区间描述。"""
    if not pct_dict:
        return None
    items = sorted(((float(k), v) for k, v in pct_dict.items()), key=lambda kv: kv[0])

    def label(frac):
        return f"P{int(round(frac * 100))}"

    lo_frac, lo_val = items[0]
    hi_frac, hi_val = items[-1]
    if value < lo_val:
        return f"低于{label(lo_frac)}（{lo_val}）"
    if value > hi_val:
        return f"高于{label(hi_frac)}（{hi_val}）"
    for i in range(len(items) - 1):
        a_frac, a_val = items[i]
        b_frac, b_val = items[i + 1]
        if a_val <= value <= b_val:
            if value == a_val:
                return f"等于{label(a_frac)}（{a_val}）"
            if value == b_val:
                return f"等于{label(b_frac)}（{b_val}）"
            return f"介于{label(a_frac)}（{a_val}）和{label(b_frac)}（{b_val}）之间"
    return f"等于{label(hi_frac)}（{hi_val}）"


# ---------------------------------------------------------------------------
# 各章节构建函数
# ---------------------------------------------------------------------------

def build_section_b(slim, me, lm, degraded):
    L = ["## B. 比赛基本事实", ""]
    L += table(["字段", "值"], [
        ["match_id", slim.get("match_id")],
        ["日期/时间", slim.get("start_time_local") or "无数据"],
        ["英雄", me.get("hero_display") or me.get("hero_name") or "无数据"],
        ["我方阵营", "天辉" if me.get("is_radiant") else "夜魇"],
        ["结果", "胜" if me.get("win") else "负"],
        ["时长", f"{fmt_num(slim.get('duration_min'))} 分钟"],
        ["rank_tier", me.get("rank_tier") if me.get("rank_tier") is not None else "无数据"],
        ["lane_role", me.get("lane_role_name") or "lane_unknown"],
        ["物理路", (lm.get("my_lane") if lm.get("available") else None) or "不可用（未解析比赛）"],
        ["data_quality", slim.get("data_quality")],
    ])
    L.append("")
    if degraded:
        missing = ", ".join(slim.get("missing_fields") or []) or "（未列出）"
        L.append(f"**这场比赛未解析。缺失字段：{missing}。依赖这些字段的所有维度都不许分析。**")
        L.append("")
    notes = slim.get("notes") or []
    if notes:
        L.append("数据说明（原样摘自 slim 文件）：")
        for n in notes:
            L.append(f"- {n}")
        L.append("")
    return L


def build_section_c(slim, me, hero_id):
    L = ["## C. 我的终局数据 vs 基线", ""]
    baseline = slim.get("baseline") or {}
    hero_median = baseline.get("hero_median") or {}
    wins_median = baseline.get("hero_wins_median") or {}
    losses_median = baseline.get("hero_losses_median") or {}
    benches = me.get("benchmarks") or {}
    duration_min = slim.get("duration_min")
    ns = load_personal_ns(hero_id)
    meta = load_meta(hero_id)
    percentiles = (meta or {}).get("percentiles") or {}

    rows = []
    for label, me_key, base_key, bench_key, is_rate in METRIC_ROWS:
        value = me.get(me_key)
        this_game = fmt_num(value)

        # T1：赢局/输局中位数
        if base_key is not None:
            n_win = ns["wins_only"].get(base_key)
            n_loss = ns["losses_only"].get(base_key)
            t1_win = fmt_num(wins_median.get(base_key)) if (n_win or 0) >= MIN_SAMPLE_N and base_key in wins_median else na_low_n(n_win)
            t1_loss = fmt_num(losses_median.get(base_key)) if (n_loss or 0) >= MIN_SAMPLE_N and base_key in losses_median else na_low_n(n_loss)
        else:
            t1_win = na_untracked_metric()
            t1_loss = na_untracked_metric()

        # T2：该英雄的总体中位数
        if base_key is not None:
            n_all = ns["all"].get(base_key)
            has_base = base_key in hero_median and hero_median.get(base_key) is not None
            if has_base and (n_all or 0) >= MIN_SAMPLE_N:
                base_val = hero_median.get(base_key)
                t2 = fmt_num(base_val)
                if value is not None:
                    diff = value - base_val
                    pct = (diff / base_val * 100) if base_val else None
                    pct_s = f"{pct:+.1f}%" if pct is not None else "无数据"
                    gap = f"{fmt_signed(round(diff, 2))}（{pct_s}）"
                else:
                    gap = "本场无该指标数值，无法计算差值"
            else:
                t2 = na_low_n(n_all)
                gap = na_low_n(n_all)
        else:
            t2 = na_untracked_metric()
            gap = na_untracked_metric()

        # T3：公开分位数区间（rate 指标先按本场时长换算成每分钟）
        bench = benches.get(bench_key) if bench_key else None
        pct_dict = percentiles.get(bench_key) if bench_key else None
        if meta is None:
            t3 = na_no_meta(hero_id)
        elif bench_key is None:
            t3 = na_no_percentile()
        elif not pct_dict:
            t3 = na_no_percentile()
        else:
            if is_rate:
                if value is None or not duration_min:
                    t3 = "基线不可用（缺少本场数值或时长，无法换算）"
                else:
                    converted = value / duration_min
                    band = percentile_band(round(converted, 3), pct_dict)
                    t3 = (f"{band}，换算值 {round(converted, 3)}/分钟"
                          f"（已按本场时长换算成每分钟，以对齐公开指标的口径）")
            else:
                if value is None:
                    t3 = "基线不可用（本场无数值）"
                else:
                    band = percentile_band(value, pct_dict)
                    t3 = band
        # 附带 OpenDota 自带的、相对分段的 pct 作为额外背景（不能替代上面的 T3 区间比较）
        if bench and bench.get("pct") is not None:
            t3 += f"；OpenDota 同英雄基准分位 = {round(bench['pct'] * 100)}%"

        rows.append([label, this_game, t1_win, t1_loss, t2, gap, t3])

    L += table(
        ["指标", "本场", "T1 赢局中位数", "T1 输局中位数", "T2 我的中位数", "差值 vs T2", "T3 公开分位数"],
        rows,
    )
    L.append("")
    sample_line = f"同英雄样本：{baseline.get('hero_games')} 场，胜率 {baseline.get('hero_winrate')}。"
    if baseline.get("sample_warning"):
        sample_line += f" {baseline['sample_warning']}"
    L.append(sample_line)
    if baseline.get("split_note"):
        L.append(f"T1 拆分说明：{baseline['split_note']}")
    L.append("")
    L.append(f"T1/T2 来源：{baseline.get('source') or PERSONAL_PATH} —— 本人历史数据。")
    if meta is not None:
        L.append(f"T3 来源：OpenDota /benchmarks?hero_id={hero_id}，全部公开对局，全分段。")
    else:
        L.append(na_no_meta(hero_id))
    L.append("")
    return L


def build_section_d(slim, me):
    L = ["## D. 双方阵容", ""]
    players = slim.get("all_players") or []
    rows = []
    my_team_nw, enemy_team_nw = 0, 0
    for p in players:
        side = "天辉" if p.get("is_radiant") else "夜魇"
        nw = p.get("net_worth") or 0
        if p.get("is_radiant") == me.get("is_radiant"):
            my_team_nw += nw
        else:
            enemy_team_nw += nw
        prefix = ">> " if p.get("is_me") else ""
        name = prefix + (p.get("hero_display") or p.get("hero_name") or "?")
        pct = p.get("benchmark_gpm_pct")
        pct_s = f"{round(pct * 100)}%" if pct is not None else "无数据"
        rows.append([side, name, f"{p.get('kills')}/{p.get('deaths')}/{p.get('assists')}",
                     p.get("gold_per_min"), p.get("xp_per_min"), p.get("last_hits"), nw, pct_s])
    L += table(["阵营", "英雄", "K/D/A", "GPM", "XPM", "正补", "净资产", "GPM 分位"], rows)
    L.append("")
    diff = my_team_nw - enemy_team_nw
    L.append(f"我方净资产 {my_team_nw} / 敌方净资产 {enemy_team_nw} / 差值 {fmt_signed(diff)}")
    L.append("")
    return L


def build_section_e(slim, degraded):
    L = ["## E. 局势怎么走的", ""]
    lm = slim.get("lane_matchup") or {}
    te = slim.get("team_economy") or {}
    wp = slim.get("win_probability_proxy") or {}

    if degraded:
        L.append("数据缺失：这场比赛未解析，没有分路、经济、经验或胜率曲线的时间轴数据。"
                  "具体原因见下面每个小节。")
        L.append("")

    # E.1
    L.append("### E.1 对位（阶段一）")
    L.append("")
    if lm.get("available"):
        opp = lm.get("opponent") or {}
        L.append(f"- 我的分路：{lm.get('my_lane_name')}（物理路 {lm.get('my_lane')}，lane_role={lm.get('my_lane_role')}）")
        L.append(f"- 主要对位：{opp.get('hero_display') or opp.get('hero_name')}"
                 f"（lane_role={opp.get('lane_role')}），终局净资产 {opp.get('net_worth')}")
        diffs = []
        for m in (10, 15, 20):
            v = opp.get(f"gold_diff_at_{m}")
            diffs.append(f"第{m}分钟：{fmt_signed(v) if v is not None else '无数据'}")
        L.append(f"- 与主要对位的经济差（我方减对方）：{', '.join(diffs)}")
        opps = lm.get("opponents") or []
        if opps:
            L.append("- 该路全部敌方：")
            for o in opps:
                d10 = o.get("gold_diff_at_10")
                L.append(f"  - {o.get('hero_display') or o.get('hero_name')}（lane_role={o.get('lane_role')}）：净资产 {o.get('net_worth')}，"
                          f"第10分钟经济差 = {fmt_signed(d10) if d10 is not None else '无数据'}")
        if lm.get("opponent_note"):
            L.append(f"- {lm['opponent_note']}")
        lg = lm.get("lane_gold_at_10")
        if lg:
            L.append(f"- 全路经济合计（第10分钟）：我方 {lg.get('my_lane_total')} / 敌方 "
                      f"{lg.get('enemy_lane_total')} / 差值 {fmt_signed(lg.get('diff'))}")
            if lg.get("note"):
                L.append(f"- {lg['note']}")
    else:
        L.append(f"数据缺失：{lm.get('reason') or '原因未知'}")
    L.append("")

    # E.2
    L.append("### E.2 团队经济与经验差（阶段二、四）")
    L.append("")
    if te.get("available"):
        ga, xa = te.get("gold_adv_at") or {}, te.get("xp_adv_at") or {}
        minutes = sorted({int(k) for k in ga} | {int(k) for k in xa})
        L += table(["分钟", "经济差", "经验差"],
                   [[m, fmt_signed(ga.get(str(m))) if str(m) in ga else "无数据",
                     fmt_signed(xa.get(str(m))) if str(m) in xa else "无数据"] for m in minutes])
        L.append("")
        md, ml = te.get("max_deficit"), te.get("max_lead")
        if md:
            L.append(f"- **最大落后：第 {md.get('minute')} 分钟，{fmt_signed(md.get('gold'))}**")
        if ml:
            L.append(f"- **最大领先：第 {ml.get('minute')} 分钟，{fmt_signed(ml.get('gold'))}**")
        fnw = te.get("final_networth")
        if fnw:
            L.append(f"- 终局净资产：我 {fnw.get('mine')} / 我方 {fnw.get('my_team')} / 敌方 {fnw.get('enemy_team')}")
    else:
        L.append("数据缺失：这场比赛未解析，没有经济/经验差时间轴。")
    L.append("")

    # E.3
    L.append("### E.3 胜率代理曲线（阶段四）")
    L.append("")
    if wp.get("available"):
        L.append(f"> {wp.get('disclaimer')}")
        L.append(f"> 公式：`{wp.get('formula')}`")
        L.append("")
        curve = wp.get("curve") or []
        sampled = [pt for pt in curve if pt.get("minute") % 3 == 0]
        if curve and (not sampled or sampled[-1].get("minute") != curve[-1].get("minute")):
            sampled.append(curve[-1])
        L.append("胜率代理曲线（每 3 分钟降采样一次，含最终点）：")
        L.append("")
        L += table(["分钟", "代理 p"], [[pt.get("minute"), pt.get("p")] for pt in sampled])
        L.append("")
        tr, pk, fin = wp.get("trough"), wp.get("peak"), wp.get("final")
        if tr:
            L.append(f"- 谷底：第 {tr.get('minute')} 分钟，p={tr.get('p')}")
        if pk:
            L.append(f"- 峰值：第 {pk.get('minute')} 分钟，p={pk.get('p')}")
        if fin:
            L.append(f"- 终值：第 {fin.get('minute')} 分钟，p={fin.get('p')}")
        crossings = wp.get("crossings") or []
        if crossings:
            c_s = "；".join(f"第{c.get('minute')}分钟 {c.get('from')}→{c.get('to')}" for c in crossings)
            L.append(f"- 50% 穿越点：{c_s}")
        else:
            L.append("- 50% 穿越点：无")
        L.append("- 穿越点只从第 5 分钟起统计；更早的摆动是公式噪声，不是战术事件。")
    else:
        L.append("数据缺失：这场比赛未解析，没有胜率代理曲线。")
    L.append("")

    # E.4
    L.append("### E.4 该英雄各分路的公开胜率（仅作背景）")
    L.append("")
    me = slim.get("me") or {}
    hero_id = me.get("hero_id")
    meta = load_meta(hero_id)
    if meta is None:
        L.append(na_no_meta(hero_id))
    else:
        lane_roles = meta.get("lane_roles") or {}
        if not lane_roles:
            L.append("该英雄没有公开的分路数据")
        else:
            for key in sorted(lane_roles.keys(), key=lambda k: int(k)):
                block = lane_roles[key]
                L.append(f"- {block.get('lane_role_name')}（lane_role={block.get('lane_role')}）："
                          f"共 {block.get('total_games')} 场")
                for b in block.get("buckets") or []:
                    tag = "（低样本）" if b.get("low_sample") else ""
                    L.append(f"  - ≤{b.get('duration_bucket_min')} 分钟：胜率 {b.get('winrate')} "
                              f"（{b.get('games')} 场）{tag}")
        L.append("")
        L.append("这是关于这个英雄的背景描述，不是对这一局的判断。不要把它变成一条发现。")
    L.append("")
    return L


def bucket_assign(purchase_min, buckets):
    """返回 (命中的 bucket_dict_或_None, after_last)。"""
    if purchase_min is None:
        return None, False
    candidates = sorted(buckets, key=lambda b: b["minute"])
    for b in candidates:
        if b["minute"] >= purchase_min:
            return b, False
    return None, True  # 晚于所有公开桶


def build_f2_row(item_key, display, purchase_min, item_timings):
    """构建 F.2 的一行：[装备, 我的分钟, 我的桶, 该桶胜率(n), 最佳桶胜率(n), 差值]。"""
    entry = item_timings.get(item_key) if item_timings else None
    if purchase_min is None:
        my_min_s = "未购买"
    else:
        my_min_s = f"{purchase_min}"

    if entry is None:
        return [display, my_min_s, "无数据", na_no_baseline(), na_no_baseline(), na_no_baseline()]

    best = entry.get("best_bucket")
    # 必须带上「最佳窗口是第几分钟」——这一栏的全部意义就是回答「什么时候拿到最好」，
    # 只给胜率不给分钟，分析模型没法把它变成一条可执行的建议。
    best_s = (f"{best.get('minute')} 分钟：{best.get('winrate')}（{best.get('games')}）" if best
              else "没有桶达到 ≥30 场，无法给出最佳时间点")

    if purchase_min is None:
        return [display, my_min_s, "未购买", "未购买，无法比较", best_s, "未购买，无法比较"]

    b, after_last = bucket_assign(purchase_min, entry.get("buckets") or [])
    if after_last:
        my_bucket_s = "晚于最后一个公开桶（30）"
        that_s = "不做比较（晚于最后公开桶）"
        delta_s = "不做比较（晚于最后公开桶）"
    elif b is None:
        my_bucket_s = "无数据"
        that_s = na_no_baseline()
        delta_s = na_no_baseline()
    else:
        tag = "（低样本）" if b.get("low_sample") else ""
        my_bucket_s = f"{b.get('minute')} 分钟{tag}"
        that_s = f"{b.get('winrate')}（{b.get('games')}）{tag}"
        if best:
            delta = round(b.get("winrate", 0) - best.get("winrate", 0), 3)
            delta_s = fmt_signed(delta, 3)
        else:
            delta_s = "没有桶达到 ≥30 场，无法给出最佳时间点"

    return [display, my_min_s, my_bucket_s, that_s, best_s, delta_s]


def build_section_f(slim, me, hero_id, degraded):
    L = ["## F. 出装", ""]
    it = slim.get("items_timeline") or {}
    final_items = me.get("final_items") or []
    neutral = me.get("neutral_item")
    meta = load_meta(hero_id)

    # ---- F.1 ----
    L.append("### F.1 大件时间轴（阶段二）")
    L.append("")
    if degraded or not it.get("available"):
        L.append("数据缺失：这场比赛未解析，没有购买记录/大件时间轴。")
        L.append("")
    else:
        majors = it.get("major_items") or []
        if majors:
            rows, prev = [], None
            for mi in majors:
                tm = mi.get("time_min")
                gap = "无数据" if prev is None or tm is None else f"+{round(tm - prev, 1)} 分钟"
                prev = tm if tm is not None else prev
                rows.append([tm, mi.get("display"), gap])
            L += table(["分钟", "装备", "距上一件的间隔"], rows)
            L.append("")
            fm = it.get("first_major_item")
            if fm:
                L.append(f"第一件大件：{fm.get('display')} @ 第 {fm.get('time_min')} 分钟")
            gaps = []
            prev = None
            for mi in majors:
                tm = mi.get("time_min")
                if prev is not None and tm is not None and tm - prev >= 8:
                    gaps.append(f"{prev} → {tm} 分钟（间隔 {round(tm - prev, 1)} 分钟）")
                prev = tm if tm is not None else prev
            L.append("间隔 ≥8 分钟的空档：" + ("；".join(gaps) if gaps else "无"))
            L.append("8 分钟这个空档阈值是本工具为了高亮而设的启发式，**不是数据结论**，绝不许被引用为基线。")
            L.append("")
            before25 = it.get("major_items_before_25min")
            if before25 is not None:
                L.append("第 25 分钟前购入的大件：" +
                         ("、".join(x.get("display") for x in before25) if before25 else "无") +
                         "（这是第 25 分钟前购买的大件集合，不是第 25 分钟时的装备快照）。")
                L.append("")
        else:
            L.append("本场没有购买单价 ≥1400 金的装备。")
            L.append("")

    # ---- F.2 ----
    L.append("### F.2 装备成型时间 → 公开胜率（T4，最强的外部基线）")
    L.append("")
    if degraded or not it.get("available"):
        L.append("数据缺失：这场比赛未解析，没有购买时间戳可用于对照公开装备时间。")
        L.append("")
    elif meta is None:
        L.append(na_no_meta(hero_id))
        L.append("")
    else:
        item_timings = meta.get("item_timings") or {}
        item_timings_top = meta.get("item_timings_top") or []
        top8 = item_timings_top[:8]

        # 按 key 去重已购大件，保留最早的购买时间
        bought = {}
        for mi in (it.get("major_items") or []):
            k = mi.get("key")
            tm = mi.get("time_min")
            if k not in bought or (tm is not None and tm < bought[k][1]):
                bought[k] = (mi.get("display"), tm)

        L.append("归桶规则：公开数据的时间窗口是 7 / 10 / 12 / 15 / 20 / 25 / 30 分钟。一次购买归入"
                  "「第一个 ≥ 购买分钟」的桶；晚于 30 分钟的购买标注为「晚于最后一个公开桶（30）」，"
                  "不做比较。")
        L.append("")

        rows = []
        seen = set()
        for k, (display, tm) in bought.items():
            rows.append(build_f2_row(k, display, tm, item_timings))
            seen.add(k)
        for k in top8:
            if k in seen:
                continue
            rows.append(build_f2_row(k, item_display(k), None, item_timings))
            seen.add(k)

        L += table(["装备", "我的分钟", "我的桶", "该桶胜率（n）",
                     "最佳桶（分钟：胜率，n）", "差值"], rows)
        L.append("")

        # 原样打印（不翻译）第一个带 note 字段的条目——它来自 meta_baselines.py，不是本脚本的文案
        note_text = None
        for k in item_timings:
            if item_timings[k].get("note"):
                note_text = item_timings[k]["note"]
                break
        if note_text:
            L.append(note_text)
            L.append("")
        L.append("读法：一个桶统计的是「在该时间窗口内**首次**拿到该装备」的对局，是直方图，"
                  "不是「第 X 分钟前拥有」。某个窗口胜率高，不证明这个时间点导致了胜利。")
        L.append("")

    # ---- F.3 ----
    L.append("### F.3 大家实际在出什么（T5）")
    L.append("")
    if meta is None:
        L.append(na_no_meta(hero_id))
        L.append("")
    else:
        pop = meta.get("item_popularity") or {}
        stage_labels = [
            ("start_game_items", "开局"),
            ("early_game_items", "前期"),
            ("mid_game_items", "中期"),
            ("late_game_items", "后期"),
        ]
        for stage_key, stage_label in stage_labels:
            items = (pop.get(stage_key) or [])[:8]
            L.append(f"**{stage_label}：**")
            if items:
                for it_ in items:
                    L.append(f"- {item_display(it_.get('key'))}：{it_.get('count')} 场")
            else:
                L.append("- 无数据")
            L.append("")
        L.append("流行度不是胜率。这一节只描述什么常见，不证明什么正确。")
        L.append("")

    # ---- F.4 ----
    L.append("### F.4 配置的核心装")
    L.append("")
    if degraded or not it.get("available"):
        L.append("数据缺失：这场比赛未解析，没有装备时间轴数据可与 config/heroes.yaml 对照。")
        L.append("")
    else:
        core = it.get("core_items") or []
        missing_core = it.get("missing_core_items") or []
        L.append("命中的配置核心装：" +
                 ("、".join(f"{c.get('display')} @ {fmt_min(c.get('time_sec'))}" for c in core) if core else "无"))
        L.append("未命中的配置核心装：" +
                 ("、".join(c.get("display") for c in missing_core) if missing_core else "无"))
        L.append("")
        L.append("config/heroes.yaml 是手写占位表，**未经胜率数据验证**。不许把「漏了核心装」当成缺点，"
                  "请改为对照 F.2 节判断。")
        L.append("")

    L.append("最终装备栏：" + ("、".join(i.get("display") for i in final_items) if final_items else "无数据"))
    if neutral:
        L.append(f"中立物品：{neutral.get('display')}")
    L.append("")
    return L


def build_section_g(slim, degraded):
    L = ["## G. 团战（阶段三）", ""]
    tf = slim.get("teamfights") or {}
    if degraded or not tf.get("available"):
        L.append("数据缺失：这场比赛未解析，没有团战数据。")
        L.append("")
        return L
    L.append(f"- 参团率：{tf.get('participated')}/{tf.get('total')} = {tf.get('participation_rate')}")
    L.append(f"- 参团判定规则（原样引用）：{tf.get('participation_rule')}")
    L.append(f"- 早死次数：{tf.get('early_deaths')}")
    L.append(f"- 早死判定规则（原样引用）：{tf.get('early_death_rule')}")
    L.append(f"- 团战净经济：{fmt_signed(tf.get('net_gold'))}")
    if tf.get("per_fight_note"):
        L.append(f"- {tf['per_fight_note']}")
    L.append("")
    per_fight = tf.get("per_fight") or []
    if per_fight:
        L += table(["开始（分钟）", "结束（分钟）", "我的死亡", "我的伤害", "我的经济增减", "是否早死"],
                   [[f.get("start_min"), f.get("end_min"), f.get("my_deaths"), f.get("my_damage"),
                     fmt_signed(f.get("my_gold_delta")), "是" if f.get("early_death") else "否"] for f in per_fight])
        L.append("")
    return L


def build_section_h(me):
    L = ["## H. 加点", ""]
    ups = me.get("ability_upgrades") or []
    if ups:
        L += table(["等级", "技能"], [[u.get("level"), u.get("ability_name")] for u in ups])
        L.append("")
    else:
        L.append("数据缺失：这场比赛没有加点记录。")
        L.append("")
    L.append("加点顺序没有公开的胜率基线。只允许和他自己的历史比；若做版本层面的定性判断，"
              "必须显式标注为模型判断而非数据结论。")
    L.append("")
    return L


def build_section_i():
    L = ["## I. 版本差上下文（7.40 / 7.41）", ""]
    for c in VERSION_CHANGES:
        L.append(f"- {c}")
    L.append("")
    L.append("使用者断层期是 2025-08 到 2026-08。只有当这场比赛的数据直接指向其中某一条时才提；"
              "否则不要谈版本变动。")
    L.append("")
    return L


def build_section_j(slim):
    date = (slim.get("start_time_local") or "")[:10]
    mid = slim.get("match_id")
    L = ["## J. 交付要求", ""]
    L.append(f"严格按照 A 节模板产出一份 markdown 文档，写入 `ledger/{date}-{mid}.md`，然后停止。")
    L.append("")
    return L


# ---------------------------------------------------------------------------
# 顶层输入包构建函数
# ---------------------------------------------------------------------------

def build_package(slim, brief_text):
    me = slim.get("me") or {}
    degraded = slim.get("data_quality") == "unparsed_degraded"
    mid = slim.get("match_id")
    hero_id = me.get("hero_id")
    lm = slim.get("lane_matchup") or {}

    L = []
    L.append(f"# 比赛分析输入包 - {mid}")
    L.append("")
    L.append("> 本文件自包含。你可以使用的每一个数字都印在这里。这里没有的，就当它不存在。")
    L.append("")

    L.append("## A. 分析框架与输出契约")
    L.append("")
    L.append(brief_text.rstrip())
    L.append("")

    L += build_section_b(slim, me, lm, degraded)
    L += build_section_c(slim, me, hero_id)
    L += build_section_d(slim, me)
    L += build_section_e(slim, degraded)
    L += build_section_f(slim, me, hero_id, degraded)
    L += build_section_g(slim, degraded)
    L += build_section_h(me)
    L += build_section_i()
    L += build_section_j(slim)

    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="生成自包含的分析输入包 data/analysis_input/{match_id}.md")
    ap.add_argument("--match", nargs="*", default=None, help="指定的 match_id（可多个）")
    ap.add_argument("--all", action="store_true", help="为 data/slim/*.json 下全部文件生成（默认行为）")
    args = ap.parse_args()

    if args.match:
        paths = [os.path.join(SLIM_DIR, f"{m}.json") for m in args.match]
        missing = [p for p in paths if not os.path.exists(p)]
        if missing:
            print(f"error: slim file(s) not found: {missing}", file=sys.stderr)
            sys.exit(1)
    else:
        paths = sorted(glob.glob(os.path.join(SLIM_DIR, "*.json")))
        if not paths:
            print("error: no JSON files under data/slim/", file=sys.stderr)
            sys.exit(1)

    if not os.path.exists(BRIEF_PATH):
        print(f"error: missing {BRIEF_PATH}", file=sys.stderr)
        sys.exit(1)
    brief_text = open(BRIEF_PATH, encoding="utf-8").read()

    os.makedirs(OUT_DIR, exist_ok=True)
    for p in paths:
        slim = json.load(open(p, encoding="utf-8"))
        mid = slim["match_id"]
        out = os.path.join(OUT_DIR, f"{mid}.md")
        try:
            content = build_package(slim, brief_text)
        except Exception as e:
            print(f"error building package for {mid}: {e}", file=sys.stderr)
            raise
        with open(out, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"已生成 {out}（{slim['data_quality']}，{slim['me'].get('hero_display') or slim['me']['hero_name']}，"
              f"{'win' if slim['me']['win'] else 'loss'})")
    print(f"共生成 {len(paths)} 个输入包 → {OUT_DIR}/")


if __name__ == "__main__":
    main()
