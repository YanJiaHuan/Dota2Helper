#!/usr/bin/env python3
"""Build data/lang/lexicon.json from Valve's official dota2.com datafeed.

Fetches herolist / itemlist / abilitylist in English and Simplified Chinese,
caches the raw JSON under .cache/datafeed/, and joins the two languages on
`id` to produce a single bilingual lexicon file.

CLI:
    python3 scripts/build_lexicon.py [--refresh]

--refresh forces re-fetching even if a cache file younger than 7 days exists.

Only Anthropic-standard-library + `requests` are used (requests is already
available in the project's python3 environment per CLAUDE.md conventions).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

import od_client  # 复用 constants("ability_ids") 的本地缓存，拿完整 ability_id -> internal 映射

REPO_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = REPO_ROOT / ".cache" / "datafeed"
OUT_PATH = REPO_ROOT / "data" / "lang" / "lexicon.json"

BASE_URL = "https://www.dota2.com/datafeed"
ENDPOINTS = ["herolist", "itemlist", "abilitylist"]
LANGUAGES = ["english", "schinese"]

CACHE_MAX_AGE_SECONDS = 7 * 24 * 60 * 60  # 7 days
REQUEST_MIN_INTERVAL = 1.0  # seconds, be polite
REQUEST_TIMEOUT = 60  # seconds
RETRY_BACKOFFS = [2, 4]  # seconds, two retries on 5xx/429

# ---------------------------------------------------------------------------
# 天赋补全：datafeed 的 abilitylist 不含 special_bonus_* 天赋条目（Valve 网站接口本身
# 的抓取范围问题，不是本项目的 bug）。用 dotabuff/d2vpkr 镜像的 Valve 官方本地化文件
# （abilities_english.txt / abilities_schinese.txt）补充 datafeed 里没有的 ability_id。
# 这是解包镜像，不是社区翻译，更新到当天。见 CLAUDE.md §5.3。
# ---------------------------------------------------------------------------
LOC_BASE_URL = "https://raw.githubusercontent.com/dotabuff/d2vpkr/master/dota/resource/localization"
LOC_FILES = {"english": "abilities_english.txt", "schinese": "abilities_schinese.txt"}
LOC_CACHE_DIR = REPO_ROOT / ".cache" / "localization"
LOC_CACHE_MAX_AGE_SECONDS = 7 * 24 * 60 * 60  # 7 days
TOOLTIP_ABILITY_PREFIX = "dota_tooltip_ability_"  # 匹配前大小写不敏感（技能用小写 ability，装备用大写）
# Valve KeyValues 逐行提取："key" "value"，value 允许转义字符（\" 等）
KV_LINE_RE = re.compile(r'^\s*"([^"]+)"\s+"((?:[^"\\]|\\.)*)"', re.MULTILINE)

_last_request_ts: float | None = None


def _throttle() -> None:
    global _last_request_ts
    if _last_request_ts is not None:
        elapsed = time.monotonic() - _last_request_ts
        if elapsed < REQUEST_MIN_INTERVAL:
            time.sleep(REQUEST_MIN_INTERVAL - elapsed)


def fetch_endpoint(endpoint: str, language: str) -> dict:
    """Fetch one datafeed endpoint for one language, retrying on 5xx/429."""
    url = f"{BASE_URL}/{endpoint}?language={language}"
    attempt = 0
    while True:
        _throttle()
        global _last_request_ts
        print(f"GET {url}", file=sys.stderr)
        _last_request_ts = time.monotonic()
        try:
            resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        except requests.RequestException as exc:
            if attempt < len(RETRY_BACKOFFS):
                backoff = RETRY_BACKOFFS[attempt]
                print(f"  request error ({exc}); retrying in {backoff}s", file=sys.stderr)
                time.sleep(backoff)
                attempt += 1
                continue
            raise
        if resp.status_code == 429 or 500 <= resp.status_code < 600:
            if attempt < len(RETRY_BACKOFFS):
                backoff = RETRY_BACKOFFS[attempt]
                print(f"  HTTP {resp.status_code}; retrying in {backoff}s", file=sys.stderr)
                time.sleep(backoff)
                attempt += 1
                continue
        resp.raise_for_status()
        return resp.json()


def load_or_fetch(endpoint: str, language: str, refresh: bool) -> dict:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = CACHE_DIR / f"{endpoint}_{language}.json"
    if not refresh and cache_path.exists():
        age = time.time() - cache_path.stat().st_mtime
        if age < CACHE_MAX_AGE_SECONDS:
            print(f"cache hit: {cache_path} (age {age/3600:.1f}h)", file=sys.stderr)
            with cache_path.open("r", encoding="utf-8") as f:
                return json.load(f)
        else:
            print(f"cache stale: {cache_path} (age {age/3600:.1f}h > 168h)", file=sys.stderr)
    data = fetch_endpoint(endpoint, language)
    with cache_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return data


def fetch_localization_file(language: str, refresh: bool) -> str:
    """Fetch/cache one Valve official localization file (abilities_{language}.txt).

    UTF-8 with BOM, CRLF line endings (verified). Cached raw bytes under
    .cache/localization/, 7-day TTL, same throttle/retry policy as the datafeed calls.
    """
    LOC_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    filename = LOC_FILES[language]
    cache_path = LOC_CACHE_DIR / filename
    if not refresh and cache_path.exists():
        age = time.time() - cache_path.stat().st_mtime
        if age < LOC_CACHE_MAX_AGE_SECONDS:
            print(f"cache hit: {cache_path} (age {age/3600:.1f}h)", file=sys.stderr)
            return cache_path.read_text(encoding="utf-8-sig")
        else:
            print(f"cache stale: {cache_path} (age {age/3600:.1f}h > 168h)", file=sys.stderr)

    url = f"{LOC_BASE_URL}/{filename}"
    attempt = 0
    while True:
        _throttle()
        global _last_request_ts
        print(f"GET {url}", file=sys.stderr)
        _last_request_ts = time.monotonic()
        try:
            resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        except requests.RequestException as exc:
            if attempt < len(RETRY_BACKOFFS):
                backoff = RETRY_BACKOFFS[attempt]
                print(f"  request error ({exc}); retrying in {backoff}s", file=sys.stderr)
                time.sleep(backoff)
                attempt += 1
                continue
            raise
        if resp.status_code == 429 or 500 <= resp.status_code < 600:
            if attempt < len(RETRY_BACKOFFS):
                backoff = RETRY_BACKOFFS[attempt]
                print(f"  HTTP {resp.status_code}; retrying in {backoff}s", file=sys.stderr)
                time.sleep(backoff)
                attempt += 1
                continue
        resp.raise_for_status()
        cache_path.write_bytes(resp.content)
        return resp.content.decode("utf-8-sig")


def parse_ability_tooltips(text: str) -> dict[str, str]:
    """Extract {internal_name_lower: value} for DOTA_Tooltip_ability_* keys.

    Prefix match is case-insensitive (technique/talent keys use lowercase `ability`,
    item keys use capitalized `Ability` — we only look at the abilities file here, but
    stay defensive). Placeholder tokens like {s:bonus_xxx} in the value are kept as-is,
    never filled in or stripped — that's real information for the player.
    First occurrence in the file wins on duplicate keys (KeyValues semantics).
    """
    out: dict[str, str] = {}
    for key, value in KV_LINE_RE.findall(text):
        key_lower = key.lower()
        if not key_lower.startswith(TOOLTIP_ABILITY_PREFIX):
            continue
        internal = key_lower[len(TOOLTIP_ABILITY_PREFIX):]
        if internal not in out:
            out[internal] = value
    return out


def supplement_abilities_from_localization(
    abilities: dict, abilities_by_internal: dict, refresh: bool
) -> dict:
    """Add ability_ids missing from the datafeed-built `abilities` table (mutates in place).

    Source of the full ability_id universe: OpenDota's /constants/ability_ids
    (id -> internal name), fetched/cached via od_client.constants() — this endpoint
    covers ids datafeed's abilitylist never returns (talents chief among them).
    Never overwrites an existing (datafeed-sourced) entry. Entries added here get
    "source": "valve_localization" so provenance stays visible.
    """
    ability_ids = od_client.constants("ability_ids")  # {"5442": "undying_decay", ...}
    en_tooltips = parse_ability_tooltips(fetch_localization_file("english", refresh))
    zh_tooltips = parse_ability_tooltips(fetch_localization_file("schinese", refresh))

    added = 0
    added_talents = 0
    skipped_malformed_ids = 0
    unresolved_talents: list[tuple[str, str]] = []
    for aid_str, internal in ability_ids.items():
        if not aid_str.isdigit():
            # OpenDota /constants/ability_ids 实测里混了至少一个非纯数字 key
            # （"3060,1617" -> templar_assassin_hidden_gates），不是合法 ability_id，跳过
            skipped_malformed_ids += 1
            continue
        if not internal or aid_str in abilities:
            continue  # 已有条目（datafeed）一律不覆盖
        is_talent = "special_bonus" in internal.lower()
        internal_lower = internal.lower()
        en_v = en_tooltips.get(internal_lower)
        zh_v = zh_tooltips.get(internal_lower)
        if en_v is None and zh_v is None:
            if is_talent:
                unresolved_talents.append((aid_str, internal))
            continue
        abilities[aid_str] = {
            "ability_id": int(aid_str),
            "internal": internal,
            "en": en_v,
            "zh": zh_v,
            "source": "valve_localization",
        }
        if internal not in abilities_by_internal:
            abilities_by_internal[internal] = aid_str
        added += 1
        if is_talent:
            added_talents += 1

    print(
        f"localization merge: +{added} ability id(s) added ({added_talents} of them talents)"
        + (f"; skipped {skipped_malformed_ids} malformed (non-numeric) ability_id key(s) from "
           f"OpenDota constants" if skipped_malformed_ids else ""),
        file=sys.stderr,
    )
    if unresolved_talents:
        print(
            f"WARNING: {len(unresolved_talents)} talent ability id(s) still unresolved "
            f"after localization merge (not in en or zh localization file): "
            + ", ".join(f"{aid}={internal}" for aid, internal in unresolved_talents),
            file=sys.stderr,
        )
    return {
        "added": added,
        "added_talents": added_talents,
        "unresolved_talents": unresolved_talents,
    }


def build_heroes(en_data: dict, zh_data: dict) -> dict:
    en_heroes = {h["id"]: h for h in en_data["result"]["data"]["heroes"]}
    zh_heroes = {h["id"]: h for h in zh_data["result"]["data"]["heroes"]}
    all_ids = set(en_heroes) | set(zh_heroes)
    missing_count = 0
    heroes = {}
    for hid in sorted(all_ids):
        en_h = en_heroes.get(hid)
        zh_h = zh_heroes.get(hid)
        if en_h is None or zh_h is None:
            missing_count += 1
        source = en_h or zh_h
        heroes[str(hid)] = {
            "hero_id": hid,
            "internal": source["name"],
            "en": en_h["name_loc"] if en_h else None,
            "zh": zh_h["name_loc"] if zh_h else None,
        }
    if missing_count:
        print(f"WARNING: {missing_count} hero id(s) present in only one language", file=sys.stderr)
    return heroes


def _item_key(internal_name: str) -> tuple[str, bool]:
    """Return (key, was_stripped) — OpenDota key = name with leading item_ stripped."""
    if internal_name.startswith("item_"):
        return internal_name[len("item_"):], True
    return internal_name, False


def build_items(en_data: dict, zh_data: dict) -> tuple[dict, dict]:
    en_raw = en_data["result"]["data"]["itemabilities"]
    zh_raw = zh_data["result"]["data"]["itemabilities"]

    skipped = 0
    en_by_id = {}
    for row in en_raw:
        if row.get("name_english_loc", "") == "":
            skipped += 1
            continue
        en_by_id[row["id"]] = row
    zh_by_id = {}
    for row in zh_raw:
        if row.get("name_english_loc", "") == "":
            continue
        zh_by_id[row["id"]] = row

    all_ids = set(en_by_id) | set(zh_by_id)
    missing_count = 0
    items = {}
    items_by_id = {}
    non_item_prefixed = 0
    for iid in sorted(all_ids):
        en_i = en_by_id.get(iid)
        zh_i = zh_by_id.get(iid)
        if en_i is None or zh_i is None:
            missing_count += 1
        source = en_i or zh_i
        internal = source["name"]
        key, stripped = _item_key(internal)
        if not stripped:
            non_item_prefixed += 1
        items[key] = {
            "item_id": iid,
            "internal": internal,
            "key": key,
            "en": en_i["name_loc"] if en_i else None,
            "zh": zh_i["name_loc"] if zh_i else None,
            "neutral_item_tier": source.get("neutral_item_tier"),
            "is_pregame_suggested": source.get("is_pregame_suggested"),
            "is_earlygame_suggested": source.get("is_earlygame_suggested"),
            "is_lategame_suggested": source.get("is_lategame_suggested"),
        }
        items_by_id[str(iid)] = key
    print(f"itemlist: skipped {skipped} placeholder row(s) (empty name_english_loc)", file=sys.stderr)
    if missing_count:
        print(f"WARNING: {missing_count} item id(s) present in only one language", file=sys.stderr)
    if non_item_prefixed:
        print(
            f"NOTE: {non_item_prefixed} item internal name(s) did not start with 'item_'; "
            f"kept the full name as key",
            file=sys.stderr,
        )
    return items, items_by_id


def build_abilities(en_data: dict, zh_data: dict) -> tuple[dict, dict]:
    en_raw = en_data["result"]["data"]["itemabilities"]
    zh_raw = zh_data["result"]["data"]["itemabilities"]

    skipped = 0
    en_by_id = {}
    for row in en_raw:
        if row.get("name_english_loc", "") == "":
            skipped += 1
            continue
        en_by_id[row["id"]] = row
    zh_by_id = {}
    for row in zh_raw:
        if row.get("name_english_loc", "") == "":
            continue
        zh_by_id[row["id"]] = row

    all_ids = set(en_by_id) | set(zh_by_id)
    missing_count = 0
    abilities = {}
    abilities_by_internal = {}
    for aid in sorted(all_ids):
        en_a = en_by_id.get(aid)
        zh_a = zh_by_id.get(aid)
        if en_a is None or zh_a is None:
            missing_count += 1
        source = en_a or zh_a
        internal = source["name"]
        abilities[str(aid)] = {
            "ability_id": aid,
            "internal": internal,
            "en": en_a["name_loc"] if en_a else None,
            "zh": zh_a["name_loc"] if zh_a else None,
            "source": "datafeed",
        }
        abilities_by_internal[internal] = str(aid)
    print(f"abilitylist: skipped {skipped} placeholder row(s) (empty name_english_loc)", file=sys.stderr)
    if missing_count:
        print(f"WARNING: {missing_count} ability id(s) present in only one language", file=sys.stderr)
    return abilities, abilities_by_internal


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="force re-fetch, ignore cache age")
    args = parser.parse_args()

    fetched: dict[tuple[str, str], dict] = {}
    for endpoint in ENDPOINTS:
        for language in LANGUAGES:
            fetched[(endpoint, language)] = load_or_fetch(endpoint, language, args.refresh)

    heroes = build_heroes(fetched[("herolist", "english")], fetched[("herolist", "schinese")])
    items, items_by_id = build_items(fetched[("itemlist", "english")], fetched[("itemlist", "schinese")])
    abilities, abilities_by_internal = build_abilities(
        fetched[("abilitylist", "english")], fetched[("abilitylist", "schinese")]
    )
    datafeed_ability_count = len(abilities)

    loc_stats = supplement_abilities_from_localization(abilities, abilities_by_internal, args.refresh)
    print(
        f"abilities: {datafeed_ability_count} from datafeed + {loc_stats['added']} from "
        f"valve_localization ({loc_stats['added_talents']} talents) = {len(abilities)} total",
        file=sys.stderr,
    )

    lexicon = {
        "generated_at": datetime.now().astimezone().isoformat(),
        "source": "https://www.dota2.com/datafeed/{herolist,itemlist,abilitylist}?language={english,schinese}"
                  " + https://raw.githubusercontent.com/dotabuff/d2vpkr/master/dota/resource/localization/"
                  "abilities_{english,schinese}.txt",
        "source_note": (
            "Two sources merged. Primary: Valve official Dota 2 website datafeed "
            "(herolist/itemlist/abilitylist) — en and zh both come from Valve, neither side is a "
            "community translation. Secondary (abilities table only, additive): Valve's official "
            "localization files (abilities_english.txt / abilities_schinese.txt), via the dotabuff/"
            "d2vpkr unpacked mirror — used only to supplement ability_ids the datafeed abilitylist "
            "does not return (chiefly hero talents, special_bonus_*). Each ability entry carries a "
            "`source` field (datafeed | valve_localization) so provenance stays visible; "
            "valve_localization entries never override a datafeed entry."
        ),
        "counts": {
            "heroes": len(heroes),
            "items": len(items),
            "abilities": len(abilities),
            "abilities_datafeed": datafeed_ability_count,
            "abilities_valve_localization": loc_stats["added"],
            "abilities_valve_localization_talents": loc_stats["added_talents"],
        },
        "heroes": heroes,
        "items": items,
        "items_by_id": items_by_id,
        "abilities": abilities,
        "abilities_by_internal": abilities_by_internal,
    }

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(lexicon, f, ensure_ascii=False, indent=1)

    print(f"wrote {OUT_PATH}: {lexicon['counts']}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
