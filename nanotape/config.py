"""config.json / watchlist.json 讀寫。"""
from __future__ import annotations

import json
import logging
import os
import shutil
import sys
import tempfile
from pathlib import Path

# 打包成 .app（PyInstaller）時 sys.frozen 為 True，範本檔在 sys._MEIPASS
FROZEN = bool(getattr(sys, "frozen", False))
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))


def _data_dir() -> Path:
    """使用者資料位置：環境變數 NANOTAPE_DATA_DIR > .app 用 Application Support > 原始碼執行用專案資料夾。"""
    env = os.environ.get("NANOTAPE_DATA_DIR")
    if env:
        return Path(env).expanduser()
    if FROZEN:
        return Path.home() / "Library" / "Application Support" / "NanoTape"
    return Path(__file__).resolve().parent.parent


ROOT = _data_dir()
ROOT.mkdir(parents=True, exist_ok=True)
CONFIG_PATH = ROOT / "config.json"
CONFIG_EXAMPLE = RESOURCE_DIR / "config.example.json"
WATCHLIST_PATH = ROOT / "watchlist.json"
WATCHLIST_EXAMPLE = RESOURCE_DIR / "watchlist.example.json"
CACHE_DIR = ROOT / "cache"

log = logging.getLogger("nanotape.config")

DEFAULTS = {
    "theme": "dark_glass",
    "color_mode": "asian",
    "always_on_top": True,
    "join_all_spaces": True,
    "opacity": 1.0,
    "background_tint": 0.45,
    "corner": "top-right",
    "window": {"x": None, "top": None},
    "fast_interval_sec": 5,
    "slow_interval_sec": 900,
    "history_interval_sec": 3600,
    "trend_days": 5,
    "show_trend": True,
    "show_change": True,
}


def load_config() -> dict:
    if not CONFIG_PATH.exists() and CONFIG_EXAMPLE.exists():
        shutil.copyfile(CONFIG_EXAMPLE, CONFIG_PATH)
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        user = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        cfg.update({k: v for k, v in user.items() if k != "window"})
        cfg["window"].update(user.get("window") or {})
    except (OSError, ValueError) as exc:
        log.warning("config.json 讀取失敗，使用預設值：%s", exc)
    return cfg


def save_config(cfg: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=ROOT, prefix=".config.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_PATH)


def load_watchlist() -> list[dict]:
    if not WATCHLIST_PATH.exists() and WATCHLIST_EXAMPLE.exists():
        shutil.copyfile(WATCHLIST_EXAMPLE, WATCHLIST_PATH)
    try:
        items = json.loads(WATCHLIST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        log.error("watchlist.json 讀取失敗：%s", exc)
        return []
    if not isinstance(items, list):
        return []
    out = []
    for it in items:
        if isinstance(it, dict) and it.get("code"):
            it.setdefault("market", "TW")
            it.setdefault("name", it["code"])
            out.append(it)
    return out


def watchlist_mtime() -> float:
    try:
        return WATCHLIST_PATH.stat().st_mtime
    except OSError:
        return 0.0


def save_watchlist(items: list[dict]) -> None:
    fd, tmp = tempfile.mkstemp(dir=ROOT, prefix=".watchlist.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, WATCHLIST_PATH)
