#!/usr/bin/env python3
"""Read-only accessor for data/lang/lexicon.json (built by build_lexicon.py).

Never touches the network. If the lexicon file is missing, raises a clear
error telling the caller to run build_lexicon.py first.

CLI:
    python3 scripts/lexicon.py <term>
        prints lookup() results, one per line: "kind  key  en  |  zh"
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parent.parent
LEXICON_PATH = REPO_ROOT / "data" / "lang" / "lexicon.json"

_cache: Optional[dict] = None


def _load() -> dict:
    global _cache
    if _cache is not None:
        return _cache
    if not LEXICON_PATH.exists():
        raise FileNotFoundError(
            f"{LEXICON_PATH} does not exist. Run `python3 scripts/build_lexicon.py` first."
        )
    with LEXICON_PATH.open("r", encoding="utf-8") as f:
        _cache = json.load(f)
    return _cache


def _strip_item_prefix(key: str) -> str:
    if key.startswith("item_"):
        return key[len("item_"):]
    return key


def hero_en(hero_id) -> str:
    data = _load()
    entry = data["heroes"].get(str(hero_id))
    if entry is None or entry.get("en") is None:
        return f"<unknown_hero_{hero_id}>"
    return entry["en"]


def hero_zh(hero_id) -> Optional[str]:
    data = _load()
    entry = data["heroes"].get(str(hero_id))
    if entry is None:
        return None
    return entry.get("zh")


def item_en(key: str) -> str:
    data = _load()
    norm_key = _strip_item_prefix(key)
    entry = data["items"].get(norm_key)
    if entry is None or entry.get("en") is None:
        return f"<unknown_item_{key}>"
    return entry["en"]


def item_zh(key: str) -> Optional[str]:
    data = _load()
    norm_key = _strip_item_prefix(key)
    entry = data["items"].get(norm_key)
    if entry is None:
        return None
    return entry.get("zh")


def item_en_by_id(item_id) -> str:
    data = _load()
    key = data["items_by_id"].get(str(item_id))
    if key is None:
        return f"<unknown_item_{item_id}>"
    entry = data["items"].get(key)
    if entry is None or entry.get("en") is None:
        return f"<unknown_item_{item_id}>"
    return entry["en"]


def ability_en(ability_id) -> str:
    data = _load()
    entry = data["abilities"].get(str(ability_id))
    if entry is None or entry.get("en") is None:
        return f"<unknown_ability_{ability_id}>"
    return entry["en"]


def ability_zh(ability_id) -> Optional[str]:
    data = _load()
    entry = data["abilities"].get(str(ability_id))
    if entry is None:
        return None
    return entry.get("zh")


def ability_en_by_internal(internal: str) -> str:
    data = _load()
    aid = data["abilities_by_internal"].get(internal)
    if aid is None:
        return f"<unknown_ability_{internal}>"
    entry = data["abilities"].get(aid)
    if entry is None or entry.get("en") is None:
        return f"<unknown_ability_{internal}>"
    return entry["en"]


# ---------------------------------------------------------------------------
# 显示名（中文优先）。项目输出语言为中文，界面/复盘/输入包一律走这三个函数。
#
# 回退策略是显式的、不静默的：中文缺失时不许悄悄退回英文（那正是「中英混用」这个
# bug 的成因），而是把英文包在一个明确标注里，让人一眼看出这是词典缺项。
# ---------------------------------------------------------------------------

def hero_display(hero_id) -> str:
    zh = hero_zh(hero_id)
    if zh:
        return zh
    en = hero_en(hero_id)
    if en.startswith("<unknown"):
        return f"<未知英雄_{hero_id}>"
    return f"{en}（词典缺中文名）"


def item_display(key: str) -> str:
    zh = item_zh(key)
    if zh:
        return zh
    en = item_en(key)
    if en.startswith("<unknown"):
        return f"<未知装备_{key}>"
    return f"{en}（词典缺中文名）"


def item_display_by_id(item_id) -> str:
    lex = _load()
    key = (lex.get("items_by_id") or {}).get(str(item_id))
    if key is None:
        return f"<未知装备_{item_id}>"
    return item_display(key)


def ability_display(ability_id) -> str:
    zh = ability_zh(ability_id)
    if zh:
        return zh
    en = ability_en(ability_id)
    if en.startswith("<unknown"):
        return f"<未知技能_{ability_id}>"
    return f"{en}（词典缺中文名）"


def lookup(term: str) -> list[dict]:
    data = _load()
    needle = term.lower()
    results: list[dict] = []

    for hero_id, entry in data["heroes"].items():
        haystack = [entry.get("en"), entry.get("zh"), entry.get("internal"), hero_id]
        if any(h and needle in str(h).lower() for h in haystack):
            results.append(
                {"kind": "hero", "key": hero_id, "en": entry.get("en"), "zh": entry.get("zh")}
            )

    for key, entry in data["items"].items():
        haystack = [entry.get("en"), entry.get("zh"), entry.get("internal"), key]
        if any(h and needle in str(h).lower() for h in haystack):
            results.append({"kind": "item", "key": key, "en": entry.get("en"), "zh": entry.get("zh")})

    for ability_id, entry in data["abilities"].items():
        haystack = [entry.get("en"), entry.get("zh"), entry.get("internal"), ability_id]
        if any(h and needle in str(h).lower() for h in haystack):
            results.append(
                {"kind": "ability", "key": ability_id, "en": entry.get("en"), "zh": entry.get("zh")}
            )

    return results


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: python3 scripts/lexicon.py <term>", file=sys.stderr)
        return 1
    term = sys.argv[1]
    for match in lookup(term):
        print(f"{match['kind']}  {match['key']}  {match['en']}  |  {match['zh']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
