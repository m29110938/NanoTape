"""智慧節能排程：任一市場交易中 → 快速刷新，否則降頻。"""
from __future__ import annotations

from providers import get_provider


def any_market_open(markets: set[str]) -> bool:
    for m in markets:
        p = get_provider(m)
        if p and p.is_trading():
            return True
    return False


def refresh_interval(markets: set[str], cfg: dict) -> float:
    if any_market_open(markets):
        return float(cfg.get("fast_interval_sec", 5))
    return float(cfg.get("slow_interval_sec", 900))
