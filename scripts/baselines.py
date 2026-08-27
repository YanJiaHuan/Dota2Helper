#!/usr/bin/env python3
"""baselines.py — 纯计算，不联网。

读 data/baseline/matches_index.json，产出 data/baseline/personal.json（个人基线）。
基线优先级见 CLAUDE.md Hard Rule 1：本人同英雄历史中位数 > 赢局 vs 输局分裂对比。
"""

import json
import os
import statistics
from datetime import datetime

SOURCE = "data/baseline/matches_index.json"
OUTPUT = "data/baseline/personal.json"

METRICS = [
    "gold_per_min", "xp_per_min", "last_hits", "deaths", "kda_ratio", "duration_min",
    "denies", "kills", "assists", "hero_damage", "tower_damage", "hero_healing", "level",
]


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def percentile_block(values):
    """指标块固定结构；n < 3 时 median/p25/p75 一律为 null（不猜数）。"""
    n = len(values)
    if n < 3:
        return {"n": n, "median": None, "p25": None, "p75": None}
    s = sorted(values)
    q = statistics.quantiles(s, n=4)
    return {
        "n": n,
        "median": round(statistics.median(s), 3),
        "p25": round(q[0], 3),
        "p75": round(q[2], 3),
    }


def metric_values(m):
    deaths = m.get("deaths") or 0
    return {
        "gold_per_min": m.get("gold_per_min"),
        "xp_per_min": m.get("xp_per_min"),
        "last_hits": m.get("last_hits"),
        "deaths": m.get("deaths"),
        # kda_ratio = (kills + assists) / max(deaths, 1)
        "kda_ratio": ((m.get("kills") or 0) + (m.get("assists") or 0)) / max(deaths, 1),
        "duration_min": (m.get("duration") or 0) / 60,
        # New in B2: fields already present on every matches_index.json row. Missing/None
        # is left as None here (not coerced to 0) so block_for's `if v[k] is not None`
        # filter drops that row for that metric only, without touching other metrics' n.
        "denies": m.get("denies"),
        "kills": m.get("kills"),
        "assists": m.get("assists"),
        "hero_damage": m.get("hero_damage"),
        "tower_damage": m.get("tower_damage"),
        "hero_healing": m.get("hero_healing"),
        "level": m.get("level"),
    }


def block_for(matches):
    per = [metric_values(m) for m in matches]
    return {k: percentile_block([v[k] for v in per if v[k] is not None]) for k in METRICS}


def load_hero_names():
    """只读本地 constants 缓存（本脚本不联网）；缓存缺失时退回 hero_{id}。"""
    path = ".cache/constants_heroes.json"
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {int(k): v.get("localized_name") for k, v in data.items()}
    return {}


def is_win(m):
    # 胜负判定（契约写死）：win = (player_slot < 128) == radiant_win
    return bool((m.get("player_slot", 0) < 128) == bool(m.get("radiant_win")))


def main():
    with open(SOURCE, encoding="utf-8") as f:
        src = json.load(f)
    matches = src.get("matches") or []

    # 过滤条件（写死）：
    # - leaver_status != 0：有人挂机/早退，局势与经济数据不能代表本人真实水平
    # - duration < 900（15 分钟）：秒退/崩盘局，GPM/LH 等速率指标严重失真
    # 这两类比赛纳入基线会污染中位数，故排除。
    valid = [m for m in matches
             if (m.get("leaver_status") or 0) == 0 and (m.get("duration") or 0) >= 900]

    hero_names = load_hero_names()

    wins = [m for m in valid if is_win(m)]
    overall = {
        "games": len(valid),
        "wins": len(wins),
        "winrate": round(len(wins) / len(valid), 3) if valid else None,
    }
    overall.update(block_for(valid))

    by_hero = {}
    groups = {}
    for m in valid:
        groups.setdefault(m.get("hero_id"), []).append(m)
    for hero_id, games in sorted(groups.items(), key=lambda kv: str(kv[0])):
        w = [m for m in games if is_win(m)]
        l = [m for m in games if not is_win(m)]
        wins_only = block_for(w)
        losses_only = block_for(l)
        # Hard Rule 4 落地：任一边 n < 3 不许做分裂对比，标「样本不足」
        split_note = "样本不足" if len(w) < 3 or len(l) < 3 else None
        by_hero[str(hero_id)] = {
            "hero_id": hero_id,
            "hero_name": hero_names.get(hero_id) or f"hero_{hero_id}",
            "games": len(games),
            "wins": len(w),
            "winrate": round(len(w) / len(games), 3) if games else None,
            "all": block_for(games),
            "wins_only": wins_only,
            "losses_only": losses_only,
            "split_note": split_note,
        }

    out = {
        "generated_at": now_iso(),
        "source": SOURCE,
        "sample_total": len(valid),
        "overall": overall,
        "by_hero": by_hero,
    }
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print(f"样本：共 {len(matches)} 场 -> 有效 {len(valid)} 场（排除 {len(matches) - len(valid)} 场挂机/早退局）")
    print(f"总胜率：{overall['wins']}/{overall['games']} = {overall['winrate']}")
    print(f"英雄数：{len(by_hero)}，已写入 {OUTPUT}")


if __name__ == "__main__":
    main()
