"""meta_baselines.py — 从 OpenDota 拉取「大数据」（公开对局聚合）基线，按英雄落盘。

背景：CLAUDE.md 的硬性规则要求「每条建议必须挂基线，禁止编造基线数字」。此前唯一的基线来源是
使用者自己的历史对局。本脚本补充第二个来源：OpenDota 对全体公开对局（不筛使用者分段）聚合出的
胜率/时间点/出装分布，且每个数字都自带样本量，可以直接用来回答「同英雄玩家在 20 分钟前出跳刀，
胜率是多少、多少场」这类问题。

只联网四个端点（对照 .ai/subagents/RESEARCH_FINDINGS.md 第 2 节，均已用真实请求验证过）：
  - GET /benchmarks?hero_id={id}
  - GET /scenarios/itemTimings?hero_id={id}
  - GET /scenarios/laneRoles?hero_id={id}
  - GET /heroes/{id}/itemPopularity

网络层复用 scripts/od_client.py（限流、重试、请求计数都在那里），本文件不做任何 HTTP 细节。

用法：
    python3 scripts/meta_baselines.py                 # 默认英雄集合
    python3 scripts/meta_baselines.py --hero 85 --hero 2
    python3 scripts/meta_baselines.py --all            # 同默认集合，显式写法
    python3 scripts/meta_baselines.py --refresh        # 忽略 7 天缓存，强制重新请求

默认英雄集合 = data/slim/*.json 里出现过的 me.hero_id 并集 ∪ config/heroes.yaml 里 heroes.*.hero_id。

输出：
    data/baseline/meta/{hero_id}.json   每英雄一份
    data/baseline/meta/_index.json      汇总索引

幂等性：raw 响应缓存在 .cache/meta/{hero_id}_{endpoint}.json，7 天内且不带 --refresh 时直接读缓存，
不发真实请求。产出文件的 generated_at 取自「本次用到的所有缓存文件里最新的 mtime」而不是「脚本运行
的墙钟时间」——这样只要缓存没变，重复运行会产出逐字节相同的文件，而不是每次因为时间戳不同而“看起来
变了”。
"""

import argparse
import glob
import json
import os
import sys
import time
from datetime import datetime

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import od_client as od  # noqa: E402  （复用现成的 HTTP 层，不重复实现节流/重试）

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(REPO_ROOT, ".cache", "meta")
OUT_DIR = os.path.join(REPO_ROOT, "data", "baseline", "meta")
SLIM_DIR = os.path.join(REPO_ROOT, "data", "slim")
HEROES_YAML = os.path.join(REPO_ROOT, "config", "heroes.yaml")
LEXICON_PATH = os.path.join(REPO_ROOT, "data", "lang", "lexicon.json")

CACHE_TTL = 7 * 86400          # 缓存有效期：7 天
LOW_SAMPLE_THRESHOLD = 30      # 本工具设定的启发式阈值，不是数据结论

LANE_ROLE_NAMES = {1: "safe_lane", 2: "mid_lane", 3: "off_lane", 4: "jungle"}

# endpoint 名 -> (url_path 模板函数, params 模板函数)
ENDPOINT_REQUEST = {
    "benchmarks": lambda hid: ("/benchmarks", {"hero_id": hid}),
    "itemTimings": lambda hid: ("/scenarios/itemTimings", {"hero_id": hid}),
    "laneRoles": lambda hid: ("/scenarios/laneRoles", {"hero_id": hid}),
    "itemPopularity": lambda hid: (f"/heroes/{hid}/itemPopularity", None),
}

SOURCE_LABEL = {
    "benchmarks": lambda hid: f"OpenDota GET /benchmarks?hero_id={hid}",
    "itemTimings": lambda hid: f"OpenDota GET /scenarios/itemTimings?hero_id={hid}",
    "laneRoles": lambda hid: f"OpenDota GET /scenarios/laneRoles?hero_id={hid}",
    "itemPopularity": lambda hid: f"OpenDota GET /heroes/{hid}/itemPopularity",
}

PROVENANCE_NOTE = (
    "Public ranked and unranked matches aggregated by OpenDota across all skill brackets. "
    "Not filtered to this player's bracket. Sample sizes travel with every number; a rate "
    "computed on fewer than 30 games is marked low_sample. The 30-game low_sample threshold is "
    "a tool convention, not a statistical result."
)


# ---------------------------------------------------------------------------
# 英雄集合
# ---------------------------------------------------------------------------

def default_hero_ids():
    ids = set()
    for path in sorted(glob.glob(os.path.join(SLIM_DIR, "*.json"))):
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        hid = (d.get("me") or {}).get("hero_id")
        if isinstance(hid, int):
            ids.add(hid)
    if os.path.exists(HEROES_YAML):
        with open(HEROES_YAML, encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
        for h in (cfg.get("heroes") or {}).values():
            hid = h.get("hero_id")
            if isinstance(hid, int):
                ids.add(hid)
    return sorted(ids)


# ---------------------------------------------------------------------------
# 缓存 + 拉取
# ---------------------------------------------------------------------------

def cache_path(hero_id, endpoint):
    return os.path.join(CACHE_DIR, f"{hero_id}_{endpoint}.json")


def fetch_raw(hero_id, endpoint, refresh):
    """返回 (data, mtime)。命中新鲜缓存则不发请求；否则联网并落盘缓存。"""
    path = cache_path(hero_id, endpoint)
    if not refresh and os.path.exists(path):
        age = time.time() - os.path.getmtime(path)
        if age < CACHE_TTL:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return data, os.path.getmtime(path)

    url_path, params = ENDPOINT_REQUEST[endpoint](hero_id)
    data = od.get(url_path, params=params)
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    return data, os.path.getmtime(path)


# ---------------------------------------------------------------------------
# 解析
# ---------------------------------------------------------------------------

def _fmt_percentile_key(p):
    return "%g" % p


def parse_percentiles(raw):
    result = (raw or {}).get("result", {})
    out = {}
    for metric, rows in result.items():
        m = {}
        for row in rows or []:
            p = row.get("percentile")
            v = row.get("value")
            if p is None:
                continue
            if isinstance(v, float):
                v = round(v, 3)
            m[_fmt_percentile_key(p)] = v
        out[metric] = m
    return out


def parse_item_timings(rows):
    """rows: [{hero_id, item, time, games(str), wins(str)}, ...]

    time 是累计口径的秒数桶（450/600/720/900/1200/1500/1800 = 7/10/12/15/20/25/30 分钟）：
    表示「玩家在这个时间点前已经拥有该装备」。games==0 的行直接丢弃，不进输出。
    """
    by_item = {}
    for row in rows or []:
        item = row.get("item")
        if not item:
            continue
        games = int(row.get("games", 0))
        wins = int(row.get("wins", 0))
        if games == 0:
            continue
        minute = int(row.get("time", 0)) // 60
        by_item.setdefault(item, []).append({
            "minute": minute,
            "games": games,
            "wins": wins,
            "winrate": round(wins / games, 3),
            "low_sample": games < LOW_SAMPLE_THRESHOLD,
        })

    item_timings = {}
    totals = {}
    for item, buckets in by_item.items():
        buckets.sort(key=lambda b: b["minute"])
        non_low = [b for b in buckets if not b["low_sample"]]
        if non_low:
            best = max(non_low, key=lambda b: b["winrate"])
            best_bucket = {"minute": best["minute"], "winrate": best["winrate"], "games": best["games"]}
        else:
            best_bucket = None
        # 实测（Claude 2026-08-25）：itemTimings 的 time 桶**不是累计**，而是「首次买到该装备的
        # 时间落在这一桶」的直方图。证据：1269 个 item 里有 473 个的桶计数在中途下降，
        # 例如 hero 85 的 arcane_boots 是 260/538/461/329/106/23/3（峰值在 10 分钟后单调下滑），
        # 累计口径下这不可能发生。因此总样本量必须是各桶之和，不能取最后一桶。
        total_games = sum(b["games"] for b in buckets)
        total_wins = sum(b["wins"] for b in buckets)
        item_timings[item] = {
            "item": item,
            "total_games": total_games,
            "total_wins": total_wins,
            "overall_winrate": round(total_wins / total_games, 3) if total_games else None,
            "buckets": buckets,
            "best_bucket": best_bucket,
            "note": ("桶的分钟数 = 该装备**首次**到手的时间窗口（这是直方图，不是累计口径）。"
                     "games 是「在这个窗口内首次拿到该装备」的对局数，winrate 是这批对局的胜率。"),
        }
        totals[item] = total_games

    top = sorted(totals.keys(), key=lambda k: (-totals[k], k))[:15]
    return item_timings, top


def parse_lane_roles(rows):
    """rows: [{hero_id, lane_role, time, games(str), wins(str)}, ...]

    实测这里的 time 桶（900/1800/2700/3600/5400 秒）不是累计口径，而是「对局时长落在这个区间」的
    直方图分箱（同一 lane_role 下各桶 games 之和 ≈ 全部样本，而不是单调递增）——与 item_timings 的
    累计语义不同。因此 total_games 在这里取「该 lane_role 下所有桶 games 之和」才是有意义的总样本量；
    如果套用 item_timings 那种「取最宽桶」的算法，会把最长（也是样本最少）的一档误当成总量。
    """
    by_role = {}
    for row in rows or []:
        role = row.get("lane_role")
        if role is None:
            continue
        games = int(row.get("games", 0))
        wins = int(row.get("wins", 0))
        if games == 0:
            continue
        duration_min = int(row.get("time", 0)) // 60
        by_role.setdefault(role, []).append({
            "duration_bucket_min": duration_min,
            "games": games,
            "wins": wins,
            "winrate": round(wins / games, 3),
            "low_sample": games < LOW_SAMPLE_THRESHOLD,
        })

    out = {}
    for role, buckets in by_role.items():
        buckets.sort(key=lambda b: b["duration_bucket_min"])
        out[str(role)] = {
            "lane_role": role,
            "lane_role_name": LANE_ROLE_NAMES.get(role, f"lane_role_{role}"),
            "buckets": buckets,
            "total_games": sum(b["games"] for b in buckets),
        }
    return out


def parse_item_popularity(raw, items_by_id):
    out = {}
    for stage in ("start_game_items", "early_game_items", "mid_game_items", "late_game_items"):
        entries = (raw or {}).get(stage) or {}
        rows = []
        for item_id_str, count in entries.items():
            key = None
            if items_by_id is not None:
                key = items_by_id.get(str(item_id_str))
            rows.append({"item_id": int(item_id_str), "key": key, "count": int(count)})
        rows.sort(key=lambda r: (-r["count"], r["item_id"]))
        out[stage] = rows[:12]
    return out


# ---------------------------------------------------------------------------
# lexicon（可选，item_popularity 的 key 解析）
# ---------------------------------------------------------------------------

def load_items_by_id():
    if not os.path.exists(LEXICON_PATH):
        print(
            "[meta_baselines] WARNING: data/lang/lexicon.json 不存在，"
            "item_popularity 的 key 一律置 null（不猜名字）",
            file=sys.stderr,
        )
        return None
    with open(LEXICON_PATH, encoding="utf-8") as f:
        lex = json.load(f)
    return lex.get("items_by_id", {}) or {}


# ---------------------------------------------------------------------------
# 组装 + 落盘
# ---------------------------------------------------------------------------

def build_hero_baseline(hero_id, refresh, items_by_id):
    benchmarks_raw, m1 = fetch_raw(hero_id, "benchmarks", refresh)
    item_timings_raw, m2 = fetch_raw(hero_id, "itemTimings", refresh)
    lane_roles_raw, m3 = fetch_raw(hero_id, "laneRoles", refresh)
    item_pop_raw, m4 = fetch_raw(hero_id, "itemPopularity", refresh)
    newest_mtime = max(m1, m2, m3, m4)

    percentiles = parse_percentiles(benchmarks_raw)
    item_timings, item_timings_top = parse_item_timings(item_timings_raw)
    lane_roles = parse_lane_roles(lane_roles_raw)
    item_popularity = parse_item_popularity(item_pop_raw, items_by_id)

    doc = {
        "hero_id": hero_id,
        "generated_at": datetime.fromtimestamp(newest_mtime).astimezone().isoformat(timespec="seconds"),
        "sources": {
            "benchmarks": SOURCE_LABEL["benchmarks"](hero_id),
            "item_timings": SOURCE_LABEL["itemTimings"](hero_id),
            "lane_roles": SOURCE_LABEL["laneRoles"](hero_id),
            "item_popularity": SOURCE_LABEL["itemPopularity"](hero_id),
        },
        "provenance_note": PROVENANCE_NOTE,
        "percentiles": percentiles,
        "item_timings": item_timings,
        "item_timings_top": item_timings_top,
        "lane_roles": lane_roles,
        "item_popularity": item_popularity,
    }
    return doc, newest_mtime


def main():
    parser = argparse.ArgumentParser(description="拉取 OpenDota 大数据基线，按英雄落盘。")
    parser.add_argument("--hero", type=int, action="append", default=None,
                         help="只处理指定 hero_id，可重复传入；不传则用默认英雄集合")
    parser.add_argument("--all", action="store_true",
                         help="显式使用默认英雄集合（不传 --hero 时本来就是默认行为）")
    parser.add_argument("--refresh", action="store_true",
                         help="忽略 7 天缓存，强制重新请求所有端点")
    args = parser.parse_args()

    if args.hero:
        hero_ids = sorted(set(args.hero))
    else:
        hero_ids = default_hero_ids()

    if not hero_ids:
        print("[meta_baselines] 没有可处理的英雄（data/slim 和 config/heroes.yaml 都没给出 hero_id），退出",
              file=sys.stderr)
        return

    items_by_id = load_items_by_id()

    os.makedirs(OUT_DIR, exist_ok=True)
    index_entries = []
    newest_overall = 0.0
    for hero_id in hero_ids:
        doc, mtime = build_hero_baseline(hero_id, args.refresh, items_by_id)
        newest_overall = max(newest_overall, mtime)
        out_path = os.path.join(OUT_DIR, f"{hero_id}.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2, sort_keys=False)
            f.write("\n")
        index_entries.append({
            "hero_id": hero_id,
            "path": os.path.relpath(out_path, REPO_ROOT),
            "item_timing_items": len(doc["item_timings"]),
            "has_percentiles": bool(doc["percentiles"]),
        })
        print(
            f"[meta_baselines] hero {hero_id}: "
            f"{len(doc['item_timings'])} items, "
            f"{len(doc['percentiles'])} percentile metrics, "
            f"{len(doc['lane_roles'])} lane roles",
            file=sys.stderr,
        )

    index_entries.sort(key=lambda e: e["hero_id"])
    index_doc = {
        "generated_at": (
            datetime.fromtimestamp(newest_overall).astimezone().isoformat(timespec="seconds")
            if newest_overall else None
        ),
        "heroes": index_entries,
    }
    index_path = os.path.join(OUT_DIR, "_index.json")
    with open(index_path, "w", encoding="utf-8") as f:
        json.dump(index_doc, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(
        f"[meta_baselines] done: {len(hero_ids)} heroes processed, "
        f"{od.request_count} real network requests this run",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
