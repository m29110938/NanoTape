"""yfinance 歷史價格（各市場共用）：日 K 收盤、最近一個交易日的 5 分 K。"""
from __future__ import annotations

import datetime as dt
import logging

log = logging.getLogger("nanotape.history")

KEEP_DAYS = 40          # 涵蓋最長 30 日區間（需 31 個收盤）再多留幾天
INTRADAY_INTERVAL = "5m"


def fetch_closes(tickers: list[str]) -> dict[str, list[tuple[dt.date, float]]]:
    tickers = [t for t in dict.fromkeys(tickers) if t]
    if not tickers:
        return {}
    import yfinance as yf

    out: dict[str, list[tuple[dt.date, float]]] = {}
    for ticker in tickers:
        try:
            df = yf.Ticker(ticker).history(period="3mo", interval="1d", auto_adjust=False)
            closes = df["Close"].dropna()
            out[ticker] = [(idx.date(), float(v)) for idx, v in closes.items()][-KEEP_DAYS:]
        except Exception as exc:  # 單檔失敗不影響其他檔
            log.warning("history %s failed: %s", ticker, exc)
    return out


def fetch_intraday(tickers: list[str]) -> dict[str, tuple[dt.date, list[float]]]:
    """最近一個交易日的 5 分 K 收盤：{ticker: (交易日, [close, ...])}。"""
    tickers = [t for t in dict.fromkeys(tickers) if t]
    if not tickers:
        return {}
    import yfinance as yf

    out: dict[str, tuple[dt.date, list[float]]] = {}
    for ticker in tickers:
        try:
            df = yf.Ticker(ticker).history(period="5d", interval=INTRADAY_INTERVAL, auto_adjust=False)
            closes = df["Close"].dropna()
            if closes.empty:
                continue
            day = closes.index[-1].date()
            out[ticker] = (day, [float(v) for idx, v in closes.items() if idx.date() == day])
        except Exception as exc:
            log.warning("intraday %s failed: %s", ticker, exc)
    return out
