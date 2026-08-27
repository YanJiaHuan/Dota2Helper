#!/usr/bin/env python3
"""build_dashboard.py — 汇总 index/slim/baseline/ledger，产出 dashboard/data.js。

为什么必须是 data.js 而不是 data.json：file:// 协议下浏览器会因 CORS 拦截
fetch('data.json')，所以数据以 `window.DOTA_DATA = {...};` 的 JS 文件形式由
index.html 用 <script src="data.js"></script> 同步加载（见 CLAUDE.md §7）。

CLI:
    python3 scripts/build_dashboard.py

输入：data/index.json + data/slim/*.json + data/baseline/personal.json
      + config/heroes.yaml（hero_id → 中文名）+ ledger/*.md
输出：dashboard/data.js
纯本地计算，不联网。
"""

import glob
import json
import os
import re
import sys
from datetime import datetime, timezone, timedelta

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lexicon  # noqa: E402  (read-only accessor, see scripts/lexicon.py)

INDEX_PATH = "data/index.json"
PERSONAL_PATH = "data/baseline/personal.json"
HEROES_CFG = "config/heroes.yaml"
SLIM_DIR = "data/slim"
LEDGER_DIR = "ledger"
META_BASELINE_DIR = "data/baseline/meta"
OUT_PATH = "dashboard/data.js"

# 公开出装节奏基线的分桶时间点（分钟），来自 OpenDota /scenarios/itemTimings
ITEM_TIMING_BUCKETS = [7, 10, 12, 15, 20, 25, 30]
# 单场视图新面板：玩家未购买时展示的英雄常见装备数量上限
ITEM_TIMING_TOP_N = 6

_meta_baseline_cache = {}

# 与 personal.json by_hero.all / slim baseline.hero_median 对齐的指标键
BASELINE_KEYS = ["gold_per_min", "xp_per_min", "last_hits", "deaths", "kda_ratio"]
# 摘要里展示的 benchmarks 百分位键
BENCH_KEYS = ["gold_per_min", "xp_per_min", "last_hits_per_min"]


def flatten_medians(blocks):
    """{'gold_per_min': {'median': x, ...}, ...} -> {'gold_per_min': x, ...}"""
    out = {}
    for k in BASELINE_KEYS + ["duration_min"]:
        blk = (blocks or {}).get(k) or {}
        out[k] = blk.get("median")
    return out


def load_hero_display_map():
    """config/heroes.yaml 的 hero_id → display；查不到的英雄回退英文名。"""
    try:
        cfg = yaml.safe_load(open(HEROES_CFG, encoding="utf-8")) or {}
    except OSError:
        return {}
    return {v["hero_id"]: v["display"] for v in (cfg.get("heroes") or {}).values()}


def build_heroes(personal, display_map):
    heroes = []
    for hid, h in (personal.get("by_hero") or {}).items():
        heroes.append({
            "hero_id": h.get("hero_id"),
            "hero_name": h.get("hero_name"),
            "hero_display": display_map.get(h.get("hero_id"), h.get("hero_name")),
            "games": h.get("games"),
            "wins": h.get("wins"),
            "winrate": h.get("winrate"),
            "median": flatten_medians(h.get("all")),
            "wins_median": flatten_medians(h.get("wins_only")),
            "losses_median": flatten_medians(h.get("losses_only")),
            "split_note": h.get("split_note"),
        })
    heroes.sort(key=lambda x: -(x.get("games") or 0))
    return heroes


def find_ledger(match_id):
    """ledger/*-{match_id}.md glob 匹配，返回 (path, 原文) 或 (None, None)。"""
    hits = sorted(glob.glob(os.path.join(LEDGER_DIR, f"*-{match_id}.md")))
    if not hits:
        return None, None
    path = hits[0]
    return path, open(path, encoding="utf-8").read()


def load_meta_baseline(hero_id):
    """data/baseline/meta/{hero_id}.json -> parsed dict, or None if missing. Cached per hero_id."""
    if hero_id in _meta_baseline_cache:
        return _meta_baseline_cache[hero_id]
    path = os.path.join(META_BASELINE_DIR, f"{hero_id}.json")
    if not os.path.exists(path):
        _meta_baseline_cache[hero_id] = None
        return None
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    _meta_baseline_cache[hero_id] = data
    return data


def assign_item_timing_bucket(minute):
    """Smallest public bucket whose minute is >= the purchase minute.
    Returns None (after_last_bucket) when the purchase happened after minute 30."""
    for b in ITEM_TIMING_BUCKETS:
        if minute <= b:
            return b
    return None


def bucket_stats(item_timing, bucket_minute):
    for b in item_timing.get("buckets") or []:
        if b.get("minute") == bucket_minute:
            return b
    return None


def item_timing_row(key, display, my_minute, item_timing):
    """Build one row of the item-timing-vs-public-baseline table.
    item_timing may be None when OpenDota has no data for this item on this hero."""
    row = {
        "item": key,
        "display": display,
        "my_minute": my_minute,
        "my_bucket": None,
        "my_bucket_winrate": None,
        "my_bucket_games": None,
        "my_bucket_low_sample": None,
        "after_last_bucket": False,
        "best_bucket_minute": None,
        "best_bucket_winrate": None,
        "best_bucket_games": None,
        "delta": None,
    }
    if item_timing is not None:
        best = item_timing.get("best_bucket") or {}
        row["best_bucket_minute"] = best.get("minute")
        row["best_bucket_winrate"] = best.get("winrate")
        row["best_bucket_games"] = best.get("games")
    if my_minute is None:
        return row
    if my_minute > ITEM_TIMING_BUCKETS[-1]:
        row["after_last_bucket"] = True
        return row
    bucket_minute = assign_item_timing_bucket(my_minute)
    row["my_bucket"] = bucket_minute
    if item_timing is not None and bucket_minute is not None:
        stats = bucket_stats(item_timing, bucket_minute)
        if stats is not None:
            row["my_bucket_winrate"] = stats.get("winrate")
            row["my_bucket_games"] = stats.get("games")
            row["my_bucket_low_sample"] = stats.get("low_sample")
            if row["my_bucket_winrate"] is not None and row["best_bucket_winrate"] is not None:
                row["delta"] = round(row["my_bucket_winrate"] - row["best_bucket_winrate"], 3)
    return row


def build_item_timing_baseline(hero_id, major_items):
    """Attach public itemTimings baseline to the major items this game actually bought,
    plus the hero's top-N most-purchased items (by total_games) that were NOT bought."""
    if hero_id is None:
        return {"available": False, "reason": "该英雄没有公开基线（请运行 scripts/meta_baselines.py）"}
    meta = load_meta_baseline(hero_id)
    if meta is None:
        return {"available": False, "reason": "该英雄没有公开基线（请运行 scripts/meta_baselines.py）"}

    item_timings = meta.get("item_timings") or {}
    top_keys = meta.get("item_timings_top") or []

    # 我方购买：同一 key 多次出现（例如中间件被拆/重造）取最早一次的购买时间
    bought_minute = {}
    bought_display = {}
    for it in (major_items or []):
        key = it.get("key")
        if key is None:
            continue
        t = it.get("time_min")
        if key not in bought_minute or (t is not None and t < bought_minute[key]):
            bought_minute[key] = t
            bought_display[key] = it.get("display") or key

    rows = []
    for key, minute in bought_minute.items():
        display = bought_display[key]
        rows.append(item_timing_row(key, display, minute, item_timings.get(key)))

    extra = [k for k in top_keys if k not in bought_minute][:ITEM_TIMING_TOP_N]
    for key in extra:
        display = lexicon.item_display(key)
        rows.append(item_timing_row(key, display, None, item_timings.get(key)))

    # note 字符串在同一份 meta 文件里对所有 item 都一致（同一模板生成），取任意一条即可
    note = None
    for v in item_timings.values():
        note = v.get("note")
        break

    return {
        "available": True,
        "source": f"OpenDota /scenarios/itemTimings?hero_id={hero_id}",
        "note": note,
        "rows": rows,
    }


def build_match(slim, display_map):
    me = slim["me"]
    mid = slim["match_id"]
    baseline = slim.get("baseline") or {}
    hero_median = baseline.get("hero_median") or {}
    benches = me.get("benchmarks") or {}

    # 与基线的差值：所有算术在这里做完，dashboard 只展示
    baseline_delta = {}
    for k in BASELINE_KEYS:
        value = me.get(k)
        base = hero_median.get(k)
        if value is None or base is None:
            baseline_delta[k] = None
        else:
            diff = value - base
            baseline_delta[k] = {
                "value": value,
                "base": base,
                "diff": round(diff, 3),
                "pct": round(diff / base, 3) if base else None,
            }

    te = slim.get("team_economy") or {}
    wp = slim.get("win_probability_proxy") or {}
    it = slim.get("items_timeline") or {}
    ledger_path, ledger_md = find_ledger(mid)

    return {
        "match_id": mid,
        "date": slim.get("start_time_local"),
        "hero_name": me.get("hero_name"),
        "hero_display": me.get("hero_display") or display_map.get(me.get("hero_id"), me.get("hero_name")),
        "win": me.get("win"),
        "duration_min": slim.get("duration_min"),
        "data_quality": slim.get("data_quality"),
        "kills": me.get("kills"),
        "deaths": me.get("deaths"),
        "assists": me.get("assists"),
        "gpm": me.get("gold_per_min"),
        "xpm": me.get("xp_per_min"),
        "last_hits": me.get("last_hits"),
        "denies": me.get("denies"),
        "net_worth": me.get("net_worth"),
        "hero_damage": me.get("hero_damage"),
        "level": me.get("level"),
        "benchmarks": {k: (benches.get(k) or {}).get("pct") for k in BENCH_KEYS},
        "gold_adv_at": te.get("gold_adv_at") if te.get("available") else None,
        "win_prob_curve": wp.get("curve") if wp.get("available") else None,
        "core_items": it.get("core_items") if it.get("available") else None,
        # 大件时间轴：单场视图靠它回答「第一件大件几分钟」「两件之间空档多长」
        "major_items": it.get("major_items") if it.get("available") else None,
        "first_major_item": it.get("first_major_item") if it.get("available") else None,
        "major_item_rule": it.get("major_item_rule") if it.get("available") else None,
        "final_items": me.get("final_items") or [],
        "baseline_delta": baseline_delta,
        "item_timing_baseline": build_item_timing_baseline(me.get("hero_id"), it.get("major_items") if it.get("available") else None),
        "ledger_md": ledger_md,
        "ledger_path": ledger_path,
    }


def main():
    for path in (INDEX_PATH, PERSONAL_PATH):
        if not os.path.exists(path):
            print(f"错误：缺少 {path}，请先运行 sync.py / baselines.py", file=sys.stderr)
            sys.exit(1)

    index = json.load(open(INDEX_PATH, encoding="utf-8"))
    personal = json.load(open(PERSONAL_PATH, encoding="utf-8"))
    display_map = load_hero_display_map()

    matches = []
    for p in sorted(glob.glob(os.path.join(SLIM_DIR, "*.json"))):
        slim = json.load(open(p, encoding="utf-8"))
        matches.append(build_match(slim, display_map))
    matches.sort(key=lambda m: m.get("date") or "", reverse=True)

    idx_matches = index.get("matches") or {}
    overall = personal.get("overall") or {}
    patterns_path = os.path.join(LEDGER_DIR, "PATTERNS.md")
    patterns_md = open(patterns_path, encoding="utf-8").read() if os.path.exists(patterns_path) else ""

    data = {
        "generated_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "account_id": index.get("account_id"),
        "summary": {
            "total_matches": len(idx_matches),
            "extracted": sum(1 for m in idx_matches.values() if m.get("extracted")),
            "parsed": sum(1 for m in idx_matches.values() if m.get("parsed")),
            # 以 ledger/ 里实际存在的复盘文件为准，而不是 index.json 的标记：
            # 复盘是 subagent 直接写文件产生的，不经过 sync.py，index 的 reviewed 会滞后
            "reviewed": sum(1 for m in matches if m.get("ledger_md")),
            "overall_winrate": overall.get("winrate"),
            "sample_total": personal.get("sample_total"),
        },
        "matches": matches,
        "heroes": build_heroes(personal, display_map),
        "patterns_md": patterns_md,
    }

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write("window.DOTA_DATA = " + payload + ";\n")
    print(f"已生成 {OUT_PATH}：{len(matches)} 场比赛，{len(data['heroes'])} 个英雄，"
          f"patterns_md {'存在' if patterns_md else '不存在'}，{len(payload)} 字节")


if __name__ == "__main__":
    main()
