"""指標計算（純函式，無 I/O）。"""
from __future__ import annotations

import datetime as dt

FLAT_THRESHOLD_PCT = 0.15     # benchmark 漲跌幅絕對值低於此值 → 槓桿比回 None
PREMIUM_ALERT_PCT = 0.8       # 折溢價絕對值超過此值 → 琥珀色
TREND_DAYS = (1, 5, 7, 30)   # 走勢區間選項（交易日）
DEFAULT_TREND_DAYS = 5


def pct_change(price: float | None, prev: float | None) -> float | None:
    if price is None or not prev:
        return None
    return (price - prev) / prev * 100.0


def leverage_ratio(target_pct: float | None, bench_pct: float | None) -> float | None:
    if target_pct is None or bench_pct is None:
        return None
    if abs(bench_pct) < FLAT_THRESHOLD_PCT:
        return None
    return target_pct / bench_pct


def premium_pct(price: float | None, nav: float | None) -> float | None:
    if price is None or not nav:
        return None
    return (price - nav) / nav * 100.0


def normalize_trend_days(value) -> int:
    try:
        v = int(value)
    except (TypeError, ValueError):
        return DEFAULT_TREND_DAYS
    return v if v in TREND_DAYS else DEFAULT_TREND_DAYS


def daily_trend(history: list[tuple[dt.date, float]], live: float | None,
                today: dt.date, trading: bool, days: int) -> list[float]:
    """日 K 收盤併入即時價，取最後 days + 1 個點（第一點是區間起點的收盤）。"""
    pts = list(history)
    if live is not None and pts:
        if pts[-1][0] == today:
            pts[-1] = (today, live)
        elif trading:
            pts.append((today, live))
    return [v for _, v in pts][-(days + 1):]


def intraday_trend(history: list[tuple[dt.date, float]],
                   intraday: tuple[dt.date, list[float]] | None,
                   live: float | None, prev_close: float | None, today: dt.date) -> list[float]:
    """當日走勢：第一點為前一交易日收盤，接 5 分 K，最後接即時價。
    走勢日就是今天時，起點用報價的昨收（yfinance 日 K 偶有缺漏，會與當日漲跌對不上）。"""
    if intraday is None:
        return []
    day, bars = intraday
    if day == today and prev_close:
        base = prev_close
    else:
        base = next((v for d, v in reversed(history) if d < day), None)
    if base is None:
        return []
    series = [base, *bars]
    if live is not None and day == today:  # 收盤後即時價＝收盤價（含 13:30 集合競價）
        series.append(live)
    return series


def trend_pct(series: list[float], days: int) -> float | None:
    """區間漲跌幅：最後一點對第一點。日 K 點數不足 days + 1 時回 None。"""
    if len(series) < 2 or (days > 1 and len(series) < days + 1):
        return None
    base = series[0]
    return (series[-1] - base) / base * 100.0 if base else None


def range_position(price: float | None, low: float | None, high: float | None) -> float | None:
    if price is None or low is None or high is None:
        return None
    if high <= low:
        return 0.5
    return min(1.0, max(0.0, (price - low) / (high - low)))
