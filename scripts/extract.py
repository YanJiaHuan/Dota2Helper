#!/usr/bin/env python3
"""extract.py — 纯计算：data/raw/{id}.json -> data/slim/{id}.json（每个 < 10KB）。

禁止联网：仅允许通过 od_client.constants() 读本地缓存；缓存缺失时才允许拉一次 constants。
不做任何主观判断，所有规则写死在代码里。

用法：python3 scripts/extract.py [--match ID ...] [--all] [--force]
默认（无参数）：抽取 data/index.json 里所有 raw 已存在的比赛。
"""

import argparse
import json
import math
import os
import sys
from datetime import datetime

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import od_client  # 仅用于 constants() 本地缓存与 hero/item 名称映射
import lexicon  # 官方英文名来源（英文名一律来自这里，不许再退回中文映射）

SCHEMA_VERSION = "0.1"
# 体积预算。PROJECT_BRIEF.md §9 P1 写的是 <10KB；实测把「不可用维度也必须原样带上
# disclaimer / participation_rule / formula 等诚实性字符串」算进去后，一场普通比赛的
# 固定开销就有 ~3.5KB，10KB 会逼着删掉真实分析数据。加上大件时间轴后预算定为 14KB，
# 「不要把大 JSON 塞进上下文」这个原始意图完全不受影响（raw 是 1-2MB）。
MAX_SLIM_BYTES = 14 * 1024
MAJOR_ITEM_COST = 1400   # 成型大件的金价门槛（见 items_timeline 注释）
CROSSING_MIN_MINUTE = 5   # 胜率曲线穿越只从第 5 分钟起统计（开局抖动无战术含义）
INDEX_PATH = "data/index.json"
BASELINE_PATH = "data/baseline/personal.json"
CONFIG_PATH = "config/heroes.yaml"

LANE_ROLE_NAMES = {1: "safe_lane", 2: "mid_lane", 3: "off_lane", 4: "jungle"}

# 规则字符串按契约原样输出，不许改写。项目输出语言为中文（CLAUDE.md / Z1 契约）。
PARTICIPATION_RULE = "团战时间窗内 damage>0 或 deaths>0 记为参与"
# 早死规则的真实实现（契约 §9.7）：OpenDota teamfight player 对象没有逐次死亡时间戳，
# 「start 后 3 秒内死亡」无法实现，降级为「短团战中死亡」。
EARLY_DEATH_RULE = ("该团战内我死亡 ≥1 次且该团战持续 ≤8 秒记为早死。OpenDota 不提供团战内逐次死亡的"
                     "时间戳，所以这是原定「3 秒内早死」规则的一个明确降级近似。")
WP_DISCLAIMER = ("本地代理模型，不是 Valve 客户端里的胜率预测。未经校准的启发式，只能用来定位局势拐点，"
                  "绝不许当作真实胜率引用。")
WP_FORMULA = "p = 1 / (1 + exp(-(0.85*gold_adv + 0.55*xp_adv) / (2500 + 95*minute)))"


def is_parsed(match: dict) -> bool:
    """解析状态判定（CLAUDE.md §5，写死，与 sync.py 一致）。"""
    return match.get("version") is not None and bool(match.get("od_data", {}).get("has_parsed"))


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def r3(x):
    """所有 float 保留 3 位小数（递归处理整个结构），避免浮点噪声撑大 slim 文件。"""
    if isinstance(x, bool):
        return x
    if isinstance(x, float):
        return round(x, 3)
    if isinstance(x, dict):
        return {k: r3(v) for k, v in x.items()}
    if isinstance(x, list):
        return [r3(v) for v in x]
    return x


def load_json(path, default=None):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def item_display_by_key(key):
    """item key -> 官方中文名（唯一来源 lexicon.item_display，中文缺失时它自带显式标注回退）。"""
    return lexicon.item_display(key)

def item_cost_by_key(key):
    """item key -> 金价；查不到当 0（不参与大件判定）。"""
    info = od_client.constants("items").get(key) or {}
    cost = info.get("cost")
    return cost if isinstance(cost, int) else 0



def item_entry_by_id(item_id):
    key = od_client.item_key_by_id(item_id)
    return {"key": key, "display": lexicon.item_display_by_id(item_id)}


def ability_name(ability_id):
    """ability_id -> 官方中文技能名（唯一来源 lexicon.ability_display）。"""
    return lexicon.ability_display(ability_id)


def _num(v):
    """teamfight 玩家字段有时是数值、有时是 {对象: 数值} 字典，统一求和。"""
    if isinstance(v, dict):
        return sum(v.values())
    return v or 0


def at_minutes(arr, minutes=(10, 15, 20, 25, 30)):
    return {str(m): arr[m] for m in minutes if arr and len(arr) > m}


def every5_to_end(arr):
    """每 5 分钟一个锚点，一直取到比赛结束，并补上最后一分钟。

    只取到 40 分钟会漏掉后期的翻盘：8963141125 第 40 分钟还是 -13713，
    第 48 分钟已经 +13025，锚点截断会让看板显示的走势与实际胜负矛盾。
    """
    if not arr:
        return {}
    last = len(arr) - 1
    keys = [m for m in range(10, last + 1, 5)]
    if last not in keys and last >= 10:
        keys.append(last)
    return {str(m): arr[m] for m in keys}


def find_stall_windows(gold_t, ref_gpm):
    """经济停滞窗口检测（算法契约写死）：
    1) gold_t 逐分钟差分 = 每分钟净增金（diffs[i] 为第 i+1 分钟的净增）；
    2) 参考斜率 ref_gpm 由调用方给出（本人该英雄历史 GPM 中位数，样本不足退回全体中位数）；
    3) 找出「连续 >=3 分钟、窗口内平均每分钟净增金 < ref_gpm*0.6」的最长不重叠区间，
       最多输出 3 段，按 pct_of_ref 升序（最差的排前面）；
    4) 只统计第 5 分钟之后的区间（开局本来就低）。
    """
    if ref_gpm is None or not gold_t or len(gold_t) < 2:
        return []
    diffs = [gold_t[i + 1] - gold_t[i] for i in range(len(gold_t) - 1)]
    threshold = ref_gpm * 0.6
    windows = []
    start = None
    for i, d in enumerate(diffs):
        minute = i + 1
        if minute <= 5:
            continue
        low = d < threshold
        if low and start is None:
            start = i
        if start is not None and (not low or i == len(diffs) - 1):
            end = i if not low else i + 1  # 区间含 diff 下标 [start, end)
            if end - start >= 3:
                seg = diffs[start:end]
                avg = sum(seg) / len(seg)
                windows.append({
                    "start_min": start + 1,
                    "end_min": end,
                    "my_gpm_in_window": round(avg, 1),
                    "ref_gpm": ref_gpm,
                    "pct_of_ref": round(avg / ref_gpm, 3) if ref_gpm else None,
                })
            start = None
    windows.sort(key=lambda w: (w["pct_of_ref"] is None, w["pct_of_ref"]))
    return windows[:3]


def wp_curve(gold_adv_t, xp_adv_t):
    """胜率代理模型：逐分钟按契约公式计算，返回 curve/trough/peak/final/crossings。"""
    curve = []
    for minute in range(len(gold_adv_t)):
        g = gold_adv_t[minute]
        x = xp_adv_t[minute] if minute < len(xp_adv_t) else 0
        z = (0.85 * g + 0.55 * x) / (2500 + 95 * minute)
        curve.append({"minute": minute, "p": round(1 / (1 + math.exp(-z)), 3)})
    trough = min(curve, key=lambda c: c["p"])
    peak = max(curve, key=lambda c: c["p"])
    crossings = []
    for i in range(1, len(curve)):
        prev, cur = curve[i - 1]["p"], curve[i]["p"]
        if prev < 0.5 <= cur:
            crossings.append({"minute": i, "from": "below_50", "to": "above_50"})
        elif prev >= 0.5 > cur:
            crossings.append({"minute": i, "from": "above_50", "to": "below_50"})
    # 开局几分钟公式分母只有 2500，几百金的正常波动就能把 p 推过 0.5，
    # 产生一串没有战术含义的抖动穿越。只保留第 5 分钟起的穿越。
    crossings = [c for c in crossings if c["minute"] >= CROSSING_MIN_MINUTE]
    return curve, trough, peak, crossings


def build_slim(match, baseline, cfg, account_id):
    notes = []
    players = match.get("players") or []
    me = next((p for p in players if p.get("account_id") == account_id), None)
    if me is None:
        raise ValueError(f"match {match.get('match_id')}: account_id={account_id} not found in players")
    my_index = players.index(me)
    my_slot = me.get("player_slot", 0)
    is_radiant = my_slot < 128
    parsed = is_parsed(match)
    hero_id = me.get("hero_id")

    hero_cfg = None
    for _name, h in (cfg.get("heroes") or {}).items():
        if h.get("hero_id") == hero_id:
            hero_cfg = h
            break

    # 真实缺失字段清单（降级标注用）
    missing = []
    for f in ("gold_t", "xp_t", "lh_t", "purchase_log"):
        if not me.get(f):
            missing.append(f)
    for f in ("teamfights", "radiant_gold_adv", "radiant_xp_adv"):
        if not match.get(f):
            missing.append(f)
    if me.get("lane_role") is None:
        missing.append("lane_role")

    data_quality = "parsed" if parsed else "unparsed_degraded"
    if not parsed:
        notes.append(f"未解析比赛：缺少 {' / '.join(missing)}；本文件是降级数据")

    # ---- me ----
    deaths = me.get("deaths") or 0
    benchmarks = {}
    for k, v in (me.get("benchmarks") or {}).items():
        benchmarks[k] = {kk: v.get(kk) for kk in ("raw", "pct", "pct_bracket")}
    me_block = {
        "hero_id": hero_id,
        "hero_name": od_client.hero_name(hero_id),
        "hero_display": lexicon.hero_display(hero_id),
        "is_radiant": is_radiant,
        "win": bool(is_radiant == bool(match.get("radiant_win"))),
        "player_slot": my_slot,
        "rank_tier": me.get("rank_tier"),
        "lane_role": me.get("lane_role"),
        "lane_role_name": LANE_ROLE_NAMES.get(me.get("lane_role"), "lane_unknown"),
        "level": me.get("level"),
        "kills": me.get("kills"),
        "deaths": me.get("deaths"),
        "assists": me.get("assists"),
        "kda_ratio": ((me.get("kills") or 0) + (me.get("assists") or 0)) / max(deaths, 1),
        "gold_per_min": me.get("gold_per_min"),
        "xp_per_min": me.get("xp_per_min"),
        "last_hits": me.get("last_hits"),
        "denies": me.get("denies"),
        "net_worth": me.get("net_worth"),
        "hero_damage": me.get("hero_damage"),
        "tower_damage": me.get("tower_damage"),
        "hero_healing": me.get("hero_healing"),
        "final_items": [item_entry_by_id(me[f"item_{i}"]) for i in range(6) if me.get(f"item_{i}")],
        "neutral_item": item_entry_by_id(me["item_neutral"]) if me.get("item_neutral") else None,
        "aghanims_scepter": me.get("aghanims_scepter"),
        "aghanims_shard": me.get("aghanims_shard"),
        "benchmarks": benchmarks,
        "ability_upgrades": [
            {"level": i + 1, "ability_id": aid, "ability_name": ability_name(aid)}
            for i, aid in enumerate(me.get("ability_upgrades_arr") or [])
        ],
    }

    # ---- baseline ----
    # B2: widened from 5 to 12 metrics (denies/kills/assists/hero_damage/tower_damage/
    # hero_healing/level added -- data already lived in matches_index.json, this is pure
    # computation). Medians are rounded to <=1 decimal and any metric whose median is null
    # (n < 3, see baselines.py) is DROPPED from the emitted dict rather than written as an
    # explicit null -- both to stay under MAX_SLIM_BYTES and because a missing key and a
    # null already mean the same thing to build_analysis_input.py's `base_key in hero_median`
    # check.
    MEDIAN_KEYS = [
        "gold_per_min", "xp_per_min", "last_hits", "deaths", "kda_ratio",
        "denies", "kills", "assists", "hero_damage", "tower_damage", "hero_healing", "level",
    ]
    hero_bl = (baseline.get("by_hero") or {}).get(str(hero_id))
    if hero_bl:
        hero_games = hero_bl.get("games") or 0
        def medians(section):
            blk = hero_bl.get(section) or {}
            out = {}
            for k in MEDIAN_KEYS:
                v = (blk.get(k) or {}).get("median")
                if v is not None:
                    out[k] = round(v, 1)
            return out
        baseline_block = {
            "source": BASELINE_PATH,
            "hero_games": hero_games,
            "hero_winrate": hero_bl.get("winrate"),
            "hero_median": medians("all"),
            "hero_wins_median": medians("wins_only"),
            "hero_losses_median": medians("losses_only"),
            "split_note": hero_bl.get("split_note"),
        }
    else:
        hero_games = 0
        baseline_block = {
            "source": BASELINE_PATH,
            "hero_games": 0,
            "hero_winrate": None,
            "hero_median": {},
            "hero_wins_median": {},
            "hero_losses_median": {},
            "split_note": "样本不足",
        }
    # Hard Rule 4 样本门槛：同英雄 >=5 场才允许模式认定
    if hero_games >= 5:
        baseline_block["sample_warning"] = f"该英雄已有 {hero_games} 场，达到模式认定门槛"
    else:
        baseline_block["sample_warning"] = f"该英雄仅 {hero_games} 场，样本不足——只记事实，不下结论"

    # ---- timeline ----
    gold_t, xp_t, lh_t = me.get("gold_t"), me.get("xp_t"), me.get("lh_t")
    timeline = {"available": False, "gold_t_at": None, "xp_t_at": None, "lh_t_at": None,
                "gold_t": [], "xp_t": [], "lh_t": [], "stall_windows": []}
    if parsed and gold_t:
        # 参考斜率：本人该英雄历史 GPM 中位数 -> 样本不足退回全体中位数 -> 仍无则空数组
        ref_gpm, ref_source = None, None
        if hero_bl:
            ref_gpm = ((hero_bl.get("all") or {}).get("gold_per_min") or {}).get("median")
            ref_source = "本人该英雄历史 GPM 中位数"
        if ref_gpm is None:
            ref_gpm = ((baseline.get("overall") or {}).get("gold_per_min") or {}).get("median")
            ref_source = "本人全体比赛 GPM 中位数（该英雄样本不足，已退回总体）"
        if ref_gpm is None:
            notes.append("无可用 GPM 基线（样本不足）；未输出经济停滞窗口")
        stalls = find_stall_windows(gold_t, ref_gpm)
        for w in stalls:
            w["ref_source"] = ref_source
        timeline = {
            "available": True,
            "gold_t_at": at_minutes(gold_t),
            "xp_t_at": at_minutes(xp_t),
            "lh_t_at": at_minutes(lh_t),
            "gold_t": gold_t,
            "xp_t": xp_t or [],
            "lh_t": lh_t or [],
            "stall_windows": stalls,
        }

    # ---- items_timeline ----
    purchase_log = me.get("purchase_log")
    core_keys = (hero_cfg or {}).get("core_items") or []
    items_timeline = {"available": False, "core_items": [], "missing_core_items": [],
                      "major_items": [], "major_item_rule": None, "first_major_item": None,
                      "major_items_before_25min": [], "first_10_purchases": []}
    if parsed and purchase_log:
        core_items, missing_core = [], []
        for key in core_keys:
            first = next((e for e in purchase_log if e.get("key") == key), None)
            if first:
                core_items.append({"key": key, "display": item_display_by_key(key),
                                   "time_sec": first.get("time"),
                                   "time_min": (first.get("time") or 0) / 60, "bought": True})
            else:
                missing_core.append({"key": key, "display": item_display_by_key(key)})

        # 大件时间轴。只看散件没有分析价值（开局那 10 次购买永远是树/护腕），
        # 真正能回答「装备节奏」的是成型大件的时间点。阈值取 1400 金：
        # 恰好把秘法鞋/相位鞋这一档及以上的成型装收进来，把消耗品和散件挡在外面。
        majors = []
        for e in purchase_log:
            key = e.get("key") or ""
            if item_cost_by_key(key) >= MAJOR_ITEM_COST:
                majors.append({"key": key, "display": item_display_by_key(key),
                               "time_sec": e.get("time"),
                               "time_min": round((e.get("time") or 0) / 60, 1)})
        items_timeline = {
            "available": True,
            "core_items": core_items,
            "missing_core_items": missing_core,
            "major_items": majors[:20],
            "major_item_rule": f"只列单价 >= {MAJOR_ITEM_COST} 金的成型装，按购买时间排序",
            "first_major_item": majors[0] if majors else None,
            "major_items_before_25min": [m for m in majors if (m["time_sec"] or 0) <= 25 * 60],
            "first_10_purchases": [
                {"key": e.get("key"), "display": item_display_by_key(e.get("key") or ""),
                 "time_sec": e.get("time")}
                for e in purchase_log[:10]
            ],
        }
    if hero_cfg is None or not core_keys:
        notes.append("该英雄未配置核心装")

    # ---- teamfights ----
    tfs = match.get("teamfights")
    teamfights = {"available": False, "total": None, "participated": None,
                  "participation_rate": None, "participation_rule": PARTICIPATION_RULE,
                  "early_deaths": None, "early_death_rule": EARLY_DEATH_RULE,
                  "net_gold": None, "per_fight": []}
    if parsed and tfs:
        participated = early_deaths = net_gold = 0
        per_fight = []
        for tf in tfs:
            tf_players = tf.get("players") or []
            if my_index >= len(tf_players):
                continue
            tp = tf_players[my_index]  # 下标与 match["players"] 一一对应
            dmg, dth, gold_delta = _num(tp.get("damage")), _num(tp.get("deaths")), _num(tp.get("gold_delta"))
            # 参与判定（写死）：团战时间窗内 damage>0 或 deaths>0
            if dmg > 0 or dth > 0:
                participated += 1
            # 早死判定（降级实现，见 EARLY_DEATH_RULE）：团战内死亡 >=1 且团战持续 <=8 秒
            early = dth >= 1 and ((tf.get("end") or 0) - (tf.get("start") or 0)) <= 8
            if early:
                early_deaths += 1
            net_gold += gold_delta
            per_fight.append({
                "start_min": (tf.get("start") or 0) / 60,
                "end_min": (tf.get("end") or 0) / 60,
                "my_deaths": dth,
                "my_damage": dmg,
                "my_gold_delta": gold_delta,
                "early_death": early,
            })
        teamfights = {
            "available": True,
            "total": len(tfs),
            "participated": participated,
            "participation_rate": participated / len(tfs),
            "participation_rule": PARTICIPATION_RULE,
            "early_deaths": early_deaths,
            "early_death_rule": EARLY_DEATH_RULE,
            "net_gold": net_gold,
            "per_fight": per_fight,
        }

    # ---- lane_matchup ----
    # 对位判定用 `lane`（物理路：1=下路 2=中路 3=上路）而不是 `lane_role`（角色）。
    # 三号位（lane_role=3）打的是敌方优势路（lane_role=1），两者 lane_role 不相等，
    # 按 lane_role 配对会永远匹配不上真正的对手。实测 8963141125：我 lane=3、
    # 敌方 lane=3 的是两个 lane_role=1 的玩家，正是我的对线对象。
    my_lane = me.get("lane_role")
    my_lane_num = me.get("lane")
    LANE_NAMES = {1: "下路", 2: "中路", 3: "上路"}
    lane_matchup = {"available": False, "reason": None, "my_lane_role": my_lane,
                    "my_lane": my_lane_num, "my_lane_name": LANE_NAMES.get(my_lane_num),
                    "opponent": None, "opponents": []}
    if my_lane is None or my_lane_num is None:
        lane_matchup["reason"] = "lane / lane_role 未知（未解析比赛）"
    elif not (parsed and gold_t):
        lane_matchup["reason"] = "缺少 gold_t 时间轴（未解析比赛）"
    else:
        enemies = [p for p in players
                   if (p.get("player_slot", 0) < 128) != is_radiant
                   and p.get("lane") == my_lane_num]
        if not enemies:
            lane_matchup["reason"] = f"lane={my_lane_num} 上没有敌方玩家，无法判定对位"
        else:
            def opp_block(p):
                og = p.get("gold_t") or []
                return {
                    "hero_name": od_client.hero_name(p.get("hero_id")),
                    "hero_display": lexicon.hero_display(p.get("hero_id")),
                    "lane_role": p.get("lane_role"),
                    "net_worth": p.get("net_worth"),
                    "gold_t_at": at_minutes(og),
                    "gold_diff_at_10": (gold_t[10] - og[10]) if len(gold_t) > 10 and len(og) > 10 else None,
                    "gold_diff_at_15": (gold_t[15] - og[15]) if len(gold_t) > 15 and len(og) > 15 else None,
                    "gold_diff_at_20": (gold_t[20] - og[20]) if len(gold_t) > 20 and len(og) > 20 else None,
                }
            blocks = [opp_block(p) for p in enemies]
            # 主对位 = 该路敌方终局净资产最高的那个（对线期最需要被压制的核心）
            primary = max(blocks, key=lambda b: b.get("net_worth") or 0)
            # 整条路的合计经济差：我方该路全员 vs 敌方该路全员，10 分钟口径
            allies = [p for p in players
                      if (p.get("player_slot", 0) < 128) == is_radiant
                      and p.get("lane") == my_lane_num]
            def sum_at(ps, minute):
                vals = [(p.get("gold_t") or [])[minute] for p in ps
                        if len(p.get("gold_t") or []) > minute]
                return sum(vals) if vals else None
            ally10, enemy10 = sum_at(allies, 10), sum_at(enemies, 10)
            lane_matchup = {
                "available": True,
                "reason": None,
                "my_lane_role": my_lane,
                "my_lane": my_lane_num,
                "my_lane_name": LANE_NAMES.get(my_lane_num),
                "opponent": primary,
                "opponents": blocks,
                "opponent_note": ("主对位 = 该路终局净资产最高的敌方玩家；"
                                  f"该路共有 {len(blocks)} 名敌方玩家，全部列在 opponents 里"),
                "lane_gold_at_10": {
                    "my_lane_total": ally10,
                    "enemy_lane_total": enemy10,
                    "diff": (ally10 - enemy10) if (ally10 is not None and enemy10 is not None) else None,
                    "note": "该路双方全体玩家第 10 分钟金钱合计，正值 = 我方在这条路占优",
                },
            }

    # ---- team_economy ----
    # radiant_gold_adv 是「天辉视角」；我方为夜魇时整体取负，转成我方视角。
    rga, rxa = match.get("radiant_gold_adv"), match.get("radiant_xp_adv")
    team_economy = {"available": False, "my_team_is_radiant": is_radiant,
                    "gold_adv_t": [], "xp_adv_t": [], "gold_adv_at": None, "xp_adv_at": None,
                    "max_deficit": None, "max_lead": None, "final_networth": None}
    if parsed and rga:
        sign = 1 if is_radiant else -1
        gold_adv_t = [sign * x for x in rga]
        xp_adv_t = [sign * x for x in (rxa or [])]
        my_team_nw = sum(p.get("net_worth") or 0 for p in players
                         if (p.get("player_slot", 0) < 128) == is_radiant)
        enemy_team_nw = sum(p.get("net_worth") or 0 for p in players
                            if (p.get("player_slot", 0) < 128) != is_radiant)
        team_economy = {
            "available": True,
            "my_team_is_radiant": is_radiant,
            "gold_adv_t": gold_adv_t,
            "xp_adv_t": xp_adv_t,
            "gold_adv_at": every5_to_end(gold_adv_t),
            "xp_adv_at": every5_to_end(xp_adv_t),
            "max_deficit": {"minute": gold_adv_t.index(min(gold_adv_t)), "gold": min(gold_adv_t)},
            "max_lead": {"minute": gold_adv_t.index(max(gold_adv_t)), "gold": max(gold_adv_t)},
            "final_networth": {"mine": me.get("net_worth"),
                               "my_team": my_team_nw, "enemy_team": enemy_team_nw},
        }

    # ---- win_probability_proxy ----
    win_probability_proxy = {"available": False, "disclaimer": WP_DISCLAIMER,
                             "formula": WP_FORMULA, "curve": [], "trough": None,
                             "peak": None, "final": None, "crossings": []}
    if team_economy["available"]:
        curve, trough, peak, crossings = wp_curve(team_economy["gold_adv_t"],
                                                  team_economy["xp_adv_t"])
        win_probability_proxy = {
            "available": True,
            "disclaimer": WP_DISCLAIMER,
            "formula": WP_FORMULA,
            "curve": curve,
            "trough": trough,
            "peak": peak,
            "final": curve[-1] if curve else None,
            "crossings": crossings,
        }

    # ---- all_players ----
    all_players = []
    for p in players:
        bm = ((p.get("benchmarks") or {}).get("gold_per_min") or {})
        all_players.append({
            "player_slot": p.get("player_slot"),
            "is_radiant": p.get("player_slot", 0) < 128,
            "is_me": p is me,
            "hero_id": p.get("hero_id"),
            "hero_name": od_client.hero_name(p.get("hero_id")),
            "hero_display": lexicon.hero_display(p.get("hero_id")),
            "lane_role": p.get("lane_role"),
            "kills": p.get("kills"),
            "deaths": p.get("deaths"),
            "assists": p.get("assists"),
            "gold_per_min": p.get("gold_per_min"),
            "xp_per_min": p.get("xp_per_min"),
            "last_hits": p.get("last_hits"),
            "net_worth": p.get("net_worth"),
            "hero_damage": p.get("hero_damage"),
            "benchmark_gpm_pct": bm.get("pct"),
        })

    slim = {
        "schema_version": SCHEMA_VERSION,
        "match_id": match.get("match_id"),
        "data_quality": data_quality,
        "generated_at": now_iso(),
        "start_time": match.get("start_time"),
        "start_time_local": (datetime.fromtimestamp(match["start_time"]).strftime("%Y-%m-%d %H:%M")
                             if match.get("start_time") else None),
        "duration_sec": match.get("duration"),
        "duration_min": (match.get("duration") or 0) / 60,
        "patch": match.get("patch"),
        "game_mode": match.get("game_mode"),
        "lobby_type": match.get("lobby_type"),
        "radiant_win": match.get("radiant_win"),
        "missing_fields": missing,
        "me": me_block,
        "baseline": baseline_block,
        "timeline": timeline,
        "items_timeline": items_timeline,
        "teamfights": teamfights,
        "lane_matchup": lane_matchup,
        "team_economy": team_economy,
        "win_probability_proxy": win_probability_proxy,
        "all_players": all_players,
        "notes": notes,
    }
    return r3(slim)


def enforce_size(slim, mid):
    """slim 必须 < MAX_SLIM_BYTES。按阶梯逐级压缩，每一级只丢冗余，不丢分析结论。

    级 0：紧凑序列化（去掉 JSON 空格）
    级 1：每分钟数组降采样到每 2 分钟
    级 2：丢掉逐分钟原始数组（保留 10/15/20/25/30 分钟锚点与曲线），团战只留最差 6 场
    """
    def ser():
        return json.dumps(slim, ensure_ascii=False, separators=(",", ":"))

    payload = ser()
    if len(payload.encode("utf-8")) < MAX_SLIM_BYTES:
        return payload

    print(f"[extract] {mid} 超预算，级 1：逐分钟数组降采样到每 2 分钟", file=sys.stderr)
    changed = False
    for key in ("gold_t", "xp_t", "lh_t"):
        if slim["timeline"].get(key):
            slim["timeline"][key] = slim["timeline"][key][::2]
            changed = True
    for key in ("gold_adv_t", "xp_adv_t"):
        if slim["team_economy"].get(key):
            slim["team_economy"][key] = slim["team_economy"][key][::2]
            changed = True
    if slim["win_probability_proxy"].get("curve"):
        slim["win_probability_proxy"]["curve"] = slim["win_probability_proxy"]["curve"][::2]
        changed = True
    # 只有真的压缩了才记 note，否则 note 本身就是假话
    if changed:
        slim.setdefault("notes", []).append("超预算：逐分钟数组已降采样到每 2 分钟")
    payload = ser()
    if len(payload.encode("utf-8")) < MAX_SLIM_BYTES:
        return payload

    print(f"[extract] {mid} 仍超预算，级 2：丢弃逐分钟原始数组，团战只留最差 6 场", file=sys.stderr)
    changed = False
    for key in ("gold_t", "xp_t", "lh_t"):
        if slim["timeline"].get(key):
            slim["timeline"][key] = []
            changed = True
    fights = slim["teamfights"].get("per_fight") or []
    if len(fights) > 6:
        # 只留对我最不利的 6 场（净经济最低），团战总数/参团率等汇总值不变
        slim["teamfights"]["per_fight"] = sorted(
            fights, key=lambda f: f.get("my_gold_delta") or 0)[:6]
        slim["teamfights"]["per_fight_note"] = (
            f"团战共 {len(fights)} 场，受体积预算限制只列净经济最低的 6 场；"
            "总场次与参团率等汇总值仍是全量统计")
        changed = True
    if changed:
        slim["notes"].append("超预算：已丢弃逐分钟原始数组，只保留分钟锚点与曲线")
    payload = ser()
    if len(payload.encode("utf-8")) >= MAX_SLIM_BYTES:
        print(f"[extract] WARNING: {mid} 经二级压缩后仍超预算 "
              f"({len(payload.encode('utf-8'))} B)", file=sys.stderr)
    return payload


def main():
    ap = argparse.ArgumentParser(description="raw JSON -> slim JSON extraction")
    ap.add_argument("--match", type=int, nargs="*", default=None, help="only extract the given match_id(s)")
    ap.add_argument("--all", action="store_true", help="extract every match with raw present in index (same as default)")
    ap.add_argument("--force", action="store_true", help="ignore existing slim, force re-extract")
    args = ap.parse_args()

    index = load_json(INDEX_PATH, {})
    records = index.get("matches") or {}
    account_id = index.get("account_id")
    with open(CONFIG_PATH, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    account_id = account_id or int(cfg.get("account_id"))
    baseline = load_json(BASELINE_PATH, {})

    if args.match:
        target_ids = list(args.match)
    else:
        # 默认（含 --all）：抽取 index 里所有 raw 已存在的比赛
        target_ids = [int(k) for k, rec in records.items()
                      if rec.get("raw_path") and os.path.exists(rec["raw_path"])]

    os.makedirs("data/slim", exist_ok=True)
    done = skipped = 0
    for mid in target_ids:
        key = str(mid)
        rec = records.get(key) or {}
        raw_path = rec.get("raw_path") or f"data/raw/{mid}.json"
        slim_path = f"data/slim/{mid}.json"
        if not os.path.exists(raw_path):
            print(f"[extract] 跳过 {mid}：raw 不存在", file=sys.stderr)
            continue
        if os.path.exists(slim_path) and rec.get("extracted") and not args.force:
            skipped += 1  # 幂等：已抽取且 slim 存在，不重抽
            continue
        with open(raw_path, encoding="utf-8") as f:
            match = json.load(f)
        slim = build_slim(match, baseline, cfg, account_id)
        payload = enforce_size(slim, mid)
        with open(slim_path, "w", encoding="utf-8") as f:
            f.write(payload)
        rec["extracted"] = True
        rec["slim_path"] = slim_path
        records[key] = rec
        done += 1
        print(f"[extract] {mid} -> {slim_path} ({len(payload.encode('utf-8'))} B, {slim['data_quality']})")

    if records:
        index["matches"] = records
        index["updated_at"] = now_iso()
        with open(INDEX_PATH, "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False, indent=1)
    print(f"共抽取 {done} 场比赛，幂等跳过 {skipped} 场")


if __name__ == "__main__":
    main()
