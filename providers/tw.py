"""台股 Provider：TWSE MIS 即時報價 + all_etf.txt 盤中預估淨值。"""
from __future__ import annotations

import datetime as dt
import json
import re
import logging
import threading
import time
import urllib.request

from . import register
from .base import MarketDataProvider, MarketSession, Quote

log = logging.getLogger("nanotape.tw")

QUOTE_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
ETF_URL = "https://mis.twse.com.tw/stock/data/all_etf.txt"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) NanoTape/0.1",
    "Referer": "https://mis.twse.com.tw/stock/index.jsp",
    "Accept": "application/json,text/plain,*/*",
}
BATCH = 50
NAV_TTL = 15.0
INDEX_LABELS = {"t00": "TAIEX", "o00": "TPEx"}


def _to_float(v) -> float | None:
    if v is None:
        return None
    try:
        f = float(str(v).strip().replace(",", ""))
    except ValueError:
        return None
    return f if f > 0 else None


def _first_level(field) -> float | None:
    if not field:
        return None
    return _to_float(str(field).split("_")[0])


def _get_json(url: str, timeout: float = 8.0):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def symbol_of(code: str) -> str:
    """tse_00685L.tw -> 00685L"""
    s = code.split("_", 1)[-1]
    return s.rsplit(".", 1)[0]


@register("TW")
class TWMarketProvider(MarketDataProvider):
    session = MarketSession(tz="Asia/Taipei", open=dt.time(9, 0), close=dt.time(13, 35))

    def __init__(self):
        self._last_valid: dict[str, float] = {}
        self._nav_cache: dict[str, float] = {}
        self._nav_at = 0.0
        self._lock = threading.Lock()

    def display_symbol(self, code: str) -> str:
        sym = symbol_of(code)
        return INDEX_LABELS.get(sym, sym)

    # ---- 即時報價 ----
    def fetch_quotes(self, codes: list[str]) -> dict[str, Quote]:
        codes = list(dict.fromkeys(c for c in codes if c))
        out: dict[str, Quote] = {}
        for i in range(0, len(codes), BATCH):
            chunk = codes[i:i + BATCH]
            url = f"{QUOTE_URL}?ex_ch={'|'.join(chunk)}&json=1&delay=0&_={int(time.time() * 1000)}"
            data = _get_json(url)
            for row in data.get("msgArray", []):
                code = f"{row.get('ex', 'tse')}_{row.get('c', '')}.tw"
                q = self._parse(code, row)
                if q:
                    out[code] = q
        # 回應的代號大小寫可能與 watchlist 不同，做一次不分大小寫對應
        lower = {k.lower(): v for k, v in out.items()}
        return {c: lower[c.lower()] for c in codes if c.lower() in lower}

    def _parse(self, code: str, r: dict) -> Quote | None:
        prev = _to_float(r.get("y"))
        price, stale = self._resolve_price(code, r, prev)
        if price is None and prev is None:
            return None
        hi = _to_float(r.get("h"))
        lo = _to_float(r.get("l"))
        if price is not None:
            hi = max(hi, price) if hi else price
            lo = min(lo, price) if lo else price
        return Quote(
            code=code, price=price, prev_close=prev,
            open=_to_float(r.get("o")), high=hi, low=lo,
            time=r.get("t", ""), stale=stale,
        )

    def _resolve_price(self, code: str, r: dict, prev: float | None) -> tuple[float | None, bool]:
        z = _to_float(r.get("z"))
        if z is None:
            ask, bid = _first_level(r.get("a")), _first_level(r.get("b"))
            if ask and bid:
                z = round((ask + bid) / 2, 4)
            elif ask or bid:
                z = ask or bid
            else:
                z = _to_float((r.get("trade") or {}).get("z")) or self._last_valid.get(code)
        if z is not None:
            with self._lock:
                self._last_valid[code] = z
            return z, False
        return prev, True

    # ---- ETF 盤中預估淨值 ----
    def fetch_nav(self, codes: list[str]) -> dict[str, float]:
        if not codes:
            return {}
        if time.time() - self._nav_at > NAV_TTL:
            data = _get_json(ETF_URL)
            nav: dict[str, float] = {}
            for group in data.get("a1", []):
                for item in group.get("msgArray", []) or []:
                    f = _to_float(item.get("f"))
                    if item.get("a") and f:
                        nav[str(item["a"]).strip().upper()] = f
            self._nav_cache, self._nav_at = nav, time.time()
        return {c: self._nav_cache[symbol_of(c).upper()] for c in codes
                if symbol_of(c).upper() in self._nav_cache}


# ---- 全標的清單（觀察清單編輯視窗搜尋用）----
TWSE_ALL_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TPEX_ALL_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
# 4 碼股票，或 0 開頭 4~6 碼（ETF / ETN / REIT，可帶英文尾碼）；排除權證、債券
_SYMBOL_RE = __import__("re").compile(r"^(\d{4}|0\d{3,5}[A-Z]?)$")
_INDICES = [
    {"code": "tse_t00.tw", "symbol": "t00", "name": "加權指數", "history_ticker": "^TWII"},
    {"code": "otc_o00.tw", "symbol": "o00", "name": "櫃買指數", "history_ticker": ""},
]


def _universe_rows(ex: str, rows, code_key: str, name_key: str) -> list[dict]:
    out = []
    suffix = ".TW" if ex == "tse" else ".TWO"
    exch = "上市" if ex == "tse" else "上櫃"
    for r in rows:
        sym = str(r.get(code_key, "")).strip().upper()
        name = str(r.get(name_key, "")).strip()
        if not _SYMBOL_RE.match(sym) or not name:
            continue
        kind = "etf" if sym.startswith("0") else "stock"
        out.append({
            "market": "TW", "code": f"{ex}_{sym}.tw", "symbol": sym, "name": name,
            "kind": kind, "type_label": exch + ("ETF" if kind == "etf" else ""),
            "history_ticker": sym + suffix,
        })
    return out


def _tw_fetch_universe(self) -> list[dict]:
    items = [dict(i, market="TW", kind="index", type_label="指數") for i in _INDICES]
    errors = []
    for ex, url, ck, nk in (("tse", TWSE_ALL_URL, "Code", "Name"),
                            ("otc", TPEX_ALL_URL, "SecuritiesCompanyCode", "CompanyName")):
        try:
            items += _universe_rows(ex, _get_json(url, timeout=20), ck, nk)
        except Exception as exc:
            errors.append(f"{ex}: {exc}")
    if errors and len(items) <= len(_INDICES):
        raise RuntimeError("; ".join(errors))
    for e in errors:
        log.warning("universe partial failure %s", e)
    return items


TWMarketProvider.fetch_universe = _tw_fetch_universe


# ---- 槓桿基準自動判斷 ----
# 槓桿／反向 ETF：代號 0 開頭、結尾 L（正向）或 R（反向）。
# 依名稱判斷追蹤的台股指數；追蹤海外指數、原物料、匯率的不設（benchmark 必須同市場）。
_LEVERAGED_RE = re.compile(r"^0\d{4,5}[LR]$")
_AUTO_BENCHMARKS = (
    (("加權",), "tse_t00.tw"),                 # 臺灣加權正2／反1 → 加權指數
    (("台灣50", "臺灣50"), "tse_0050.tw"),      # 台灣50正2／反1 → 0050（追蹤同一指數）
    (("櫃買",), "otc_o00.tw"),                 # 櫃買指數槓桿
)


def auto_benchmark(code: str, name: str) -> str | None:
    """依代號與名稱推斷槓桿基準；判斷不出來回 None。"""
    sym = code.split("_", 1)[-1].split(".", 1)[0].upper()
    if not _LEVERAGED_RE.match(sym):
        return None
    for keys, bench in _AUTO_BENCHMARKS:
        if any(k in name for k in keys):
            return bench
    return None


def _tw_make_watch_item(self, info: dict) -> dict:
    item = MarketDataProvider.make_watch_item(self, info)
    bench = auto_benchmark(item["code"], item.get("name", ""))
    if bench and bench != item["code"]:
        item["benchmark"] = bench
    return item


TWMarketProvider.make_watch_item = _tw_make_watch_item
