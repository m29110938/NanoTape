"""MarketDataProvider 抽象介面。新增市場請參考 CLAUDE.md「Multi-Market Provider 擴充規範」。"""
from __future__ import annotations

import datetime as dt
from abc import ABC, abstractmethod
from dataclasses import dataclass
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Quote:
    code: str
    price: float | None
    prev_close: float | None
    open: float | None = None
    high: float | None = None
    low: float | None = None
    time: str = ""
    stale: bool = False  # True = 沒有即時成交，價格來自 fallback（昨收）


@dataclass(frozen=True)
class MarketSession:
    tz: str
    open: dt.time
    close: dt.time
    weekdays: tuple[int, ...] = (0, 1, 2, 3, 4)

    def now(self) -> dt.datetime:
        return dt.datetime.now(ZoneInfo(self.tz))

    def is_open(self, now: dt.datetime | None = None) -> bool:
        now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(ZoneInfo(self.tz))
        if now.weekday() not in self.weekdays:
            return False
        return self.open <= now.time() <= self.close

    def today(self) -> dt.date:
        return self.now().date()


class MarketDataProvider(ABC):
    market: str = ""
    session: MarketSession

    def is_trading(self, now: dt.datetime | None = None) -> bool:
        return self.session.is_open(now)

    @abstractmethod
    def fetch_quotes(self, codes: list[str]) -> dict[str, Quote]:
        """一次批次抓取所有代號的即時報價。"""

    def fetch_nav(self, codes: list[str]) -> dict[str, float]:
        """盤中預估淨值；不支援的市場回傳空 dict。"""
        return {}

    def fetch_history(self, tickers: list[str]) -> dict[str, list[tuple[dt.date, float]]]:
        from .yf_history import fetch_closes
        return fetch_closes(tickers)

    def fetch_intraday(self, tickers: list[str]) -> dict[str, tuple[dt.date, list[float]]]:
        """最近一個交易日的盤中走勢（1 日區間用）。"""
        from .yf_history import fetch_intraday
        return fetch_intraday(tickers)

    def display_symbol(self, code: str) -> str:
        return code

    def fetch_universe(self) -> list[dict]:
        """可搜尋的全部標的。每筆至少要有 market / code / symbol / name / kind / history_ticker。
        kind：index / stock / etf；type_label 為顯示用（如「上市」「上櫃ETF」）。
        不支援搜尋的市場回傳空 list。"""
        return []

    def make_watch_item(self, info: dict) -> dict:
        """搜尋結果 → watchlist.json 的一筆。"""
        item = {"market": self.market, "code": info["code"], "name": info["name"]}
        if info.get("history_ticker"):
            item["history_ticker"] = info["history_ticker"]
        if info.get("kind") == "etf":
            item["show_nav"] = True
        return item
