"""資料管線：provider → 指標 → RowModel 快照。在背景執行緒呼叫，不得碰 AppKit。"""
from __future__ import annotations

import datetime as dt
import logging
import threading
from collections import defaultdict
from dataclasses import dataclass, field

from providers import Quote, get_provider

from . import metrics

log = logging.getLogger("nanotape.service")


@dataclass(frozen=True)
class RowModel:
    name: str
    symbol: str
    price: float | None = None
    change_pct: float | None = None
    has_benchmark: bool = False
    leverage: float | None = None
    show_nav: bool = False
    premium: float | None = None
    spark: tuple[float, ...] = field(default_factory=tuple)
    trend_days: int = metrics.DEFAULT_TREND_DAYS
    trend_pct: float | None = None
    range_pos: float | None = None
    stale: bool = False


class DataService:
    def __init__(self):
        self._lock = threading.Lock()
        self.watchlist: list[dict] = []
        self._quotes: dict[str, Quote] = {}
        self._nav: dict[str, float] = {}
        self._history: dict[str, list[tuple[dt.date, float]]] = {}
        self._intraday: dict[str, tuple[dt.date, list[float]]] = {}

    def set_watchlist(self, items: list[dict]) -> None:
        with self._lock:
            self.watchlist = list(items)

    def markets(self) -> set[str]:
        return {str(i.get("market", "TW")).upper() for i in self.watchlist}

    def _by_market(self) -> dict[str, list[dict]]:
        groups: dict[str, list[dict]] = defaultdict(list)
        for it in self.watchlist:
            groups[str(it.get("market", "TW")).upper()].append(it)
        return groups

    # ---- 背景執行緒呼叫 ----
    def refresh_quotes(self) -> None:
        for market, items in self._by_market().items():
            p = get_provider(market)
            if p is None:
                log.warning("market %s 沒有註冊 provider", market)
                continue
            codes = [i["code"] for i in items] + [i["benchmark"] for i in items if i.get("benchmark")]
            try:
                quotes = p.fetch_quotes(codes)
                with self._lock:
                    self._quotes.update(quotes)
            except Exception as exc:
                log.warning("[%s] quotes failed: %s", market, exc)
            nav_codes = [i["code"] for i in items if i.get("show_nav")]
            if nav_codes:
                try:
                    nav = p.fetch_nav(nav_codes)
                    with self._lock:
                        self._nav.update(nav)
                except Exception as exc:
                    log.warning("[%s] nav failed: %s", market, exc)

    def refresh_history(self, daily: bool = True, intraday: bool = False) -> None:
        for market, items in self._by_market().items():
            p = get_provider(market)
            if p is None:
                continue
            tickers = [i["history_ticker"] for i in items if i.get("history_ticker")]
            if daily:
                try:
                    hist = p.fetch_history(tickers)
                    with self._lock:
                        self._history.update(hist)
                except Exception as exc:
                    log.warning("[%s] history failed: %s", market, exc)
            if intraday:
                try:
                    intra = p.fetch_intraday(tickers)
                    with self._lock:
                        self._intraday.update(intra)
                except Exception as exc:
                    log.warning("[%s] intraday failed: %s", market, exc)

    # ---- 產生快照 ----
    def snapshot(self, trend_days: int = metrics.DEFAULT_TREND_DAYS) -> list[RowModel]:
        days = metrics.normalize_trend_days(trend_days)
        with self._lock:
            quotes, nav, history = dict(self._quotes), dict(self._nav), dict(self._history)
            intraday = dict(self._intraday)
            items = list(self.watchlist)
        rows = []
        for it in items:
            p = get_provider(it.get("market", "TW"))
            code = it["code"]
            q = quotes.get(code)
            price = q.price if q else None
            chg = metrics.pct_change(price, q.prev_close if q else None)

            lev = None
            if it.get("benchmark"):
                bq = quotes.get(it["benchmark"])
                bchg = metrics.pct_change(bq.price, bq.prev_close) if bq else None
                lev = metrics.leverage_ratio(chg, bchg)

            prem = metrics.premium_pct(price, nav.get(code)) if it.get("show_nav") else None

            spark: list[float] = []
            ticker = it.get("history_ticker")
            if p is not None and ticker in history:
                today, trading = p.session.today(), p.is_trading()
                if days == 1:
                    spark = metrics.intraday_trend(history[ticker], intraday.get(ticker), price,
                                                   q.prev_close if q else None, today)
                else:
                    spark = metrics.daily_trend(history[ticker], price, today, trading, days)
            rows.append(RowModel(
                name=it.get("name", code),
                symbol=p.display_symbol(code) if p else code,
                price=price,
                change_pct=chg,
                has_benchmark=bool(it.get("benchmark")),
                leverage=lev,
                show_nav=bool(it.get("show_nav")),
                premium=prem,
                spark=tuple(spark),
                trend_days=days,
                trend_pct=metrics.trend_pct(spark, days),
                range_pos=metrics.range_position(price, q.low if q else None, q.high if q else None),
                stale=bool(q and q.stale),
            ))
        return rows
