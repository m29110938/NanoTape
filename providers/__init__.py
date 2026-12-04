"""Provider 註冊表：依 watchlist.json 的 market 欄位派發。"""
from __future__ import annotations

from .base import MarketDataProvider, MarketSession, Quote

_REGISTRY: dict[str, type[MarketDataProvider]] = {}
_INSTANCES: dict[str, MarketDataProvider] = {}


def register(market: str):
    def deco(cls: type[MarketDataProvider]):
        cls.market = market.upper()
        _REGISTRY[cls.market] = cls
        return cls
    return deco


def get_provider(market: str) -> MarketDataProvider | None:
    key = (market or "").upper()
    if key not in _REGISTRY:
        return None
    if key not in _INSTANCES:
        _INSTANCES[key] = _REGISTRY[key]()
    return _INSTANCES[key]


def available_markets() -> list[str]:
    return sorted(_REGISTRY)


# 註冊各市場（新增市場在此 import）
from . import tw  # noqa: E402,F401

__all__ = ["MarketDataProvider", "MarketSession", "Quote", "register", "get_provider", "available_markets"]
