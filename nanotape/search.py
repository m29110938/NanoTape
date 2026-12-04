"""標的清單快取 + 模糊搜尋。"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import time
import unicodedata

from providers import available_markets, get_provider

from .config import CACHE_DIR

log = logging.getLogger("nanotape.search")

UNIVERSE_TTL = 24 * 3600


# ---- 標的清單（每個市場一個快取檔，一天更新一次）----
def _cache_path(market):
    return CACHE_DIR / f"universe_{market}.json"


def _read_cache(market):
    try:
        data = json.loads(_cache_path(market).read_text(encoding="utf-8"))
        return data.get("fetched_at", 0), data.get("items", [])
    except (OSError, ValueError):
        return 0, []


def load_universe(force: bool = False) -> list[dict]:
    """在背景執行緒呼叫。過期才重抓；抓失敗就用舊快取。"""
    out: list[dict] = []
    for market in available_markets():
        p = get_provider(market)
        fetched_at, items = _read_cache(market)
        if force or not items or time.time() - fetched_at > UNIVERSE_TTL:
            try:
                fresh = p.fetch_universe()
                if fresh:
                    items = fresh
                    CACHE_DIR.mkdir(exist_ok=True)
                    fd, tmp = tempfile.mkstemp(dir=CACHE_DIR, suffix=".json")
                    with os.fdopen(fd, "w", encoding="utf-8") as f:
                        json.dump({"fetched_at": time.time(), "items": items}, f, ensure_ascii=False)
                    os.replace(tmp, _cache_path(market))
            except Exception as exc:
                log.warning("[%s] universe fetch failed, use cache (%d): %s", market, len(items), exc)
        out += items
    return out


def cached_universe() -> list[dict]:
    """只讀快取，不打網路（主執行緒可用）。"""
    out = []
    for market in available_markets():
        out += _read_cache(market)[1]
    return out


# ---- 模糊搜尋 ----
def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").upper()
    return s.replace("臺", "台").replace(" ", "")


def _subsequence(t: str, s: str) -> int | None:
    """t 的每個字依序出現在 s 中 → 回傳分數（越緊密越高），否則 None。"""
    pos, first, last = 0, None, None
    for ch in t:
        i = s.find(ch, pos)
        if i < 0:
            return None
        first = i if first is None else first
        last, pos = i, i + 1
    span_gap = (last - first + 1) - len(t)
    return 400 - span_gap * 8 - first * 2


def _token_score(t: str, code: str, name: str) -> float | None:
    if t == code:
        return 1000
    if code.startswith(t):
        return 900 - (len(code) - len(t))
    if t == name:
        return 880
    if name.startswith(t):
        return 800 - (len(name) - len(t))
    if t in name:
        return 700 - name.index(t) * 2
    if t in code:
        return 600
    sub = _subsequence(t, name)
    if sub is not None:
        return sub
    sub = _subsequence(t, code)
    return sub - 100 if sub is not None else None


def search(universe: list[dict], query: str, limit: int = 60) -> list[dict]:
    tokens = [norm(t) for t in (query or "").split() if norm(t)]
    if not tokens:
        return []
    scored = []
    for it in universe:
        code, name = norm(it.get("symbol", "")), norm(it.get("name", ""))
        total = 0.0
        for t in tokens:
            sc = _token_score(t, code, name)
            if sc is None:
                break
            total += sc
        else:
            # 同分時：指數 > 股票 > ETF，代號短的優先
            kind_rank = {"index": 0, "stock": 1, "etf": 2}.get(it.get("kind"), 3)
            scored.append((-total, kind_rank, len(code), code, it))
    scored.sort(key=lambda x: x[:4])
    return [x[4] for x in scored[:limit]]
