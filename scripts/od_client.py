"""od_client.py — OpenDota 薄 HTTP 层。

本模块是整个项目唯一允许联网的模块（见 CLAUDE.md §3 / PROJECT_BRIEF.md §4）。
其余脚本要么通过这里的接口联网，要么纯计算。
"""

import json
import os
import sys
import time

import requests

BASE = "https://api.opendota.com/api"
CACHE_DIR = ".cache"
MIN_INTERVAL = 1.2            # OpenDota 限流 60 次/分钟，1.2s 间隔留余量
TIMEOUT = 60                  # 单次请求超时（秒）
MAX_RETRIES = 4               # 429 / 5xx 指数退避重试次数
BACKOFF = [2, 4, 8, 16]       # 各次重试前的退避秒数
CONSTANTS_TTL = 7 * 86400     # constants 本地缓存有效期：7 天

_last_request_at = 0.0        # 模块级时间戳，用于全局节流
request_count = 0             # 真实网络请求计数（不含缓存命中），供摘要打印


class ODError(Exception):
    """OpenDota 请求不可恢复失败（4xx / 重试耗尽 / 网络错误）。"""


def _throttle():
    """保证任意两次真实请求的间隔 >= MIN_INTERVAL 秒。"""
    global _last_request_at
    wait = MIN_INTERVAL - (time.monotonic() - _last_request_at)
    if wait > 0:
        time.sleep(wait)
    _last_request_at = time.monotonic()


def _request(method, path, params=None):
    global request_count
    last_err = None
    for attempt in range(MAX_RETRIES + 1):
        _throttle()
        t0 = time.monotonic()
        try:
            resp = requests.request(method, BASE + path, params=params, timeout=TIMEOUT)
        except requests.RequestException as e:
            last_err = e
            print(f"[od] {method} {path}（网络错误：{e}）", file=sys.stderr)
            if attempt < MAX_RETRIES:
                time.sleep(BACKOFF[attempt])
                continue
            raise ODError(f"{method} {path} network error: {e}")
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        request_count += 1
        print(f"[od] {method} {path} ({resp.status_code}) {elapsed_ms}ms", file=sys.stderr)
        if resp.status_code == 200:
            try:
                return resp.json()
            except ValueError as e:
                raise ODError(f"{method} {path} returned non-JSON: {e}")
        if resp.status_code == 429 or resp.status_code >= 500:
            last_err = f"HTTP {resp.status_code}"
            if attempt < MAX_RETRIES:
                time.sleep(BACKOFF[attempt])
                continue
            raise ODError(f"{method} {path} still failing after {MAX_RETRIES} retries: {last_err}")
        # 其余 4xx 不重试，直接抛
        raise ODError(f"{method} {path} -> HTTP {resp.status_code}: {resp.text[:200]}")
    raise ODError(f"{method} {path} failed: {last_err}")


def get(path, params=None):
    return _request("GET", path, params=params)


def post(path):
    return _request("POST", path)


def constants(name):
    """拉 /constants/{name}，缓存到 .cache/constants_{name}.json。

    缓存存在且 mtime 在 7 天内直接读本地，不联网。
    abilities 端点若失败，记 warning 并返回 {}，不让整个脚本崩。
    """
    os.makedirs(CACHE_DIR, exist_ok=True)
    cache_path = os.path.join(CACHE_DIR, f"constants_{name}.json")
    if os.path.exists(cache_path) and time.time() - os.path.getmtime(cache_path) < CONSTANTS_TTL:
        with open(cache_path, encoding="utf-8") as f:
            return json.load(f)
    try:
        data = get(f"/constants/{name}")
    except ODError as e:
        if name == "abilities":
            print(f"[od] WARNING: constants/abilities 拉取失败（{e}），按空表处理", file=sys.stderr)
            return {}
        raise
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return data


def hero_name(hero_id):
    info = constants("heroes").get(str(hero_id))
    if info and info.get("localized_name"):
        return info["localized_name"]
    return f"hero_{hero_id}"


_item_index = None  # {item_id(int): (key(str), dname(str))}


def _build_item_index():
    """constants("items") 是 {item_key: {"id": int, "dname": str, ...}}，建 id 反向索引。"""
    global _item_index
    if _item_index is None:
        _item_index = {}
        for key, info in constants("items").items():
            if isinstance(info, dict) and isinstance(info.get("id"), int):
                _item_index[info["id"]] = (key, info.get("dname") or key)
    return _item_index


def item_key_by_id(item_id):
    return _build_item_index().get(item_id, (f"item_{item_id}", None))[0]


def item_name_by_id(item_id):
    _key, dname = _build_item_index().get(item_id, (None, None))
    if dname:
        return dname
    return f"item_{item_id}"
