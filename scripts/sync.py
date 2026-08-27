#!/usr/bin/env python3
"""sync.py — 增量拉取 OpenDota 数据落盘，维护 data/index.json。

职责（CLAUDE.md §3）：联网、拉取、落盘、幂等。不做任何分析判断。
重复运行幂等：已解析且 raw 已存在的比赛不重复请求；30 分钟内不重复提交解析请求。

用法：
    python3 scripts/sync.py [--limit 20] [--baseline-limit 200] [--match ID ...]
                            [--request-parse] [--poll-parse] [--poll-timeout 600] [--force]
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import od_client

DEFAULT_ACCOUNT_ID = 181869781
CONFIG_PATH = "config/heroes.yaml"
INDEX_PATH = "data/index.json"
PARSE_REQUEST_COOLDOWN = 30 * 60  # 同一比赛 30 分钟内不重复提交解析请求

# /players/{id}/matches 的 project 参数（已验证生效，返回对象会带上这些字段）。
# 注意：传了 project 后接口只返回投影字段（2026-08-25 实测），hero_id/kills/deaths/assists
# 不会默认返回，而 baselines.py 需要它们，故一并投影。
PROJECT_FIELDS = [
    "hero_id", "kills", "deaths", "assists", "start_time",
    "gold_per_min", "xp_per_min", "last_hits", "denies", "lane_role",
    "hero_damage", "tower_damage", "hero_healing", "level", "leaver_status",
]


def is_parsed(match: dict) -> bool:
    """解析状态判定（CLAUDE.md §5，写死，不许改）。"""
    return match.get("version") is not None and bool(match.get("od_data", {}).get("has_parsed"))


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def fmt_local(ts: int) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def load_json(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def dump_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def load_account_id() -> int:
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
        return int(cfg.get("account_id") or DEFAULT_ACCOUNT_ID)
    return DEFAULT_ACCOUNT_ID


def new_record(match_id: int) -> dict:
    return {
        "match_id": match_id,
        "start_time": None,
        "start_time_local": None,
        "hero_id": None,
        "hero_name": None,
        "win": None,
        "duration": None,
        "game_mode": None,
        "lobby_type": None,
        "parsed": False,
        "raw_path": None,
        "raw_fetched_at": None,
        "parse_requested_at": None,
        "parse_job_id": None,
        "parse_timeout": False,
        "extracted": False,
        "slim_path": None,
        "reviewed": False,
        "ledger_path": None,
    }


def find_me(match: dict, account_id: int):
    for p in match.get("players") or []:
        if p.get("account_id") == account_id:
            return p
    return None


def fill_from_match(rec: dict, match: dict, account_id: int):
    rec["match_id"] = match.get("match_id", rec["match_id"])
    rec["start_time"] = match.get("start_time")
    if rec["start_time"]:
        rec["start_time_local"] = fmt_local(rec["start_time"])
    rec["duration"] = match.get("duration")
    rec["game_mode"] = match.get("game_mode")
    rec["lobby_type"] = match.get("lobby_type")
    me = find_me(match, account_id)
    if me:
        rec["hero_id"] = me.get("hero_id")
        rec["hero_name"] = od_client.hero_name(me.get("hero_id"))
        # 胜负判定（契约写死）：win = (player_slot < 128) == radiant_win
        rec["win"] = bool((me.get("player_slot", 0) < 128) == bool(match.get("radiant_win")))


def fill_from_summary(rec: dict, s: dict):
    """recentMatches 摘要兜底（仅在拿不到 raw 时用）。"""
    rec["start_time"] = s.get("start_time")
    if rec["start_time"]:
        rec["start_time_local"] = fmt_local(rec["start_time"])
    rec["hero_id"] = s.get("hero_id")
    rec["hero_name"] = od_client.hero_name(s.get("hero_id"))
    if s.get("radiant_win") is not None:
        rec["win"] = bool((s.get("player_slot", 0) < 128) == bool(s.get("radiant_win")))
    rec["duration"] = s.get("duration")
    rec["game_mode"] = s.get("game_mode")
    rec["lobby_type"] = s.get("lobby_type")


def save_index(account_id: int, records: dict):
    dump_json(INDEX_PATH, {
        "account_id": account_id,
        "updated_at": now_iso(),
        "matches": records,
    })


def main():
    ap = argparse.ArgumentParser(description="OpenDota data sync")
    ap.add_argument("--limit", type=int, default=20, help="number of recent matches to fetch details for")
    ap.add_argument("--baseline-limit", type=int, default=200, help="max matches for the baseline index")
    ap.add_argument("--match", type=int, nargs="*", default=None, help="only sync the given match_id(s)")
    ap.add_argument("--request-parse", action="store_true", help="submit parse requests for unparsed matches")
    ap.add_argument("--poll-parse", action="store_true", help="poll until parsing completes")
    ap.add_argument("--poll-timeout", type=int, default=600, help="total polling timeout (seconds)")
    ap.add_argument("--force", action="store_true", help="ignore idempotency cache, force re-fetch/re-submit")
    args = ap.parse_args()

    account_id = load_account_id()
    os.makedirs("data/raw", exist_ok=True)
    os.makedirs("data/baseline", exist_ok=True)

    # 2. 最近比赛摘要
    recent = od_client.get(f"/players/{account_id}/recentMatches")
    summaries = {m["match_id"]: m for m in recent}

    # 3. 基线索引（带 project 参数，已验证返回对象含 gold_per_min 等字段）
    params = [("limit", str(args.baseline_limit))] + [("project", p) for p in PROJECT_FIELDS]
    matches = od_client.get(f"/players/{account_id}/matches", params=params)
    dump_json("data/baseline/matches_index.json", {
        "fetched_at": now_iso(),
        "account_id": account_id,
        "matches": matches,
    })

    # 4. 英雄索引
    heroes = od_client.get(f"/players/{account_id}/heroes")
    dump_json("data/baseline/heroes_index.json", {
        "fetched_at": now_iso(),
        "account_id": account_id,
        "heroes": heroes,
    })

    # 5. 目标 match_id 集合
    if args.match:
        target_ids = list(args.match)
    else:
        target_ids = [m["match_id"] for m in recent[: args.limit]]

    index = load_json(INDEX_PATH, {})
    records = index.get("matches") or {}

    # 6./7. 拉详情 + 解析状态判定
    for mid in target_ids:
        key = str(mid)
        rec = records.get(key) or new_record(mid)
        raw_path = f"data/raw/{mid}.json"
        rec["raw_path"] = raw_path
        if os.path.exists(raw_path) and rec.get("parsed") is True and not args.force:
            # 幂等：raw 已存在且已解析，不发请求
            records[key] = rec
            continue
        match = od_client.get(f"/matches/{mid}")
        dump_json(raw_path, match)
        rec["raw_fetched_at"] = now_iso()
        rec["parsed"] = is_parsed(match)
        if rec["parsed"]:
            rec["parse_timeout"] = False
        fill_from_match(rec, match, account_id)
        if rec["start_time"] is None and mid in summaries:
            fill_from_summary(rec, summaries[mid])
        records[key] = rec

    # 8. 提交解析请求（幂等：30 分钟内不重复提交）
    if args.request_parse:
        now_ts = time.time()
        for mid in target_ids:
            rec = records[str(mid)]
            if rec.get("parsed"):
                continue
            if not args.force and rec.get("parse_requested_at"):
                last = datetime.fromisoformat(rec["parse_requested_at"]).timestamp()
                if now_ts - last < PARSE_REQUEST_COOLDOWN:
                    continue
            resp = od_client.post(f"/request/{mid}")
            rec["parse_requested_at"] = now_iso()
            rec["parse_job_id"] = (resp.get("job") or {}).get("jobId")
            rec["parse_timeout"] = False

    # 9. 轮询解析结果：回查比赛本身判断（job 完成后记录会消失，不能只看 job 端点）
    if args.poll_parse:
        deadline = time.time() + args.poll_timeout
        pending = [mid for mid in target_ids if not records[str(mid)].get("parsed")]
        first_round = True
        while pending and time.time() < deadline:
            if not first_round:
                time.sleep(min(60, max(0.0, deadline - time.time())))
            first_round = False
            for mid in list(pending):
                match = od_client.get(f"/matches/{mid}")
                if is_parsed(match):
                    dump_json(f"data/raw/{mid}.json", match)
                    rec = records[str(mid)]
                    rec["parsed"] = True
                    rec["parse_timeout"] = False
                    rec["raw_fetched_at"] = now_iso()
                    fill_from_match(rec, match, account_id)
                    pending.remove(mid)
                    print(f"[sync] {mid} 解析完成", file=sys.stderr)
            save_index(account_id, records)  # 每轮 checkpoint
        for mid in pending:
            records[str(mid)]["parse_timeout"] = True
            print(f"[sync] WARNING: {mid} 轮询超时，仍未解析；已标记 parse_timeout", file=sys.stderr)

    # 10. 写 index
    save_index(account_id, records)

    # 摘要表
    print(f"{'match_id':<12} {'时间':<17} {'英雄':<20} {'胜负':<6} {'时长':>8}  parsed")
    for mid in target_ids:
        rec = records[str(mid)]
        dur = rec.get("duration")
        dur_s = f"{dur // 60}:{dur % 60:02d}" if dur else "-"
        win = {True: "胜", False: "负"}.get(rec.get("win"), "?")
        print(f"{mid!s:<12} {rec.get('start_time_local') or '-':<17} "
              f"{(rec.get('hero_name') or '-'):<20} {win:<6} {dur_s:>8}  {rec.get('parsed')}")
    print(f"真实网络请求数: {od_client.request_count}")


if __name__ == "__main__":
    main()
