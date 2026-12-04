"""自我更新：打包的 .app 從 GitHub Release 下載新版 dmg 替換；原始碼執行用 git pull。

流程（都在背景執行緒，UI 由 app.py 負責）：
    check() → UpdateInfo
    prepare(info) → 下載並把新版複製到 <App>.new（.app）／ git pull（原始碼）
    relaunch(staged) → 起一支 shell，等本程式結束後換檔並重新開啟；呼叫端接著 terminate
"""
from __future__ import annotations

import json
import os
import platform
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import APP_NAME, __version__
from .config import CACHE_DIR, FROZEN

REPO = "m29110938/NanoTape"
LATEST_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
SOURCE_DIR = Path(__file__).resolve().parent.parent
HEADERS = {"User-Agent": f"{APP_NAME}/{__version__}", "Accept": "application/vnd.github+json"}


class UpdateError(Exception):
    pass


@dataclass
class UpdateInfo:
    current: str
    latest: str
    available: bool
    dmg_url: str | None = None      # .app 模式：本機架構的 dmg
    dmg_size: int = 0
    page_url: str = RELEASES_PAGE
    can_install: bool = True        # False → 只能開下載頁（無本機架構 dmg、App 所在位置不可寫入）


def parse_version(tag: str) -> tuple[int, ...]:
    tag = tag.strip().lstrip("vV")
    parts = []
    for p in tag.split("."):
        num = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(num) if num else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def app_bundle_path() -> Path | None:
    """打包模式下目前執行的 NanoTape.app；原始碼執行回 None。"""
    if not FROZEN:
        return None
    p = Path(sys.executable).resolve()
    for parent in p.parents:
        if parent.suffix == ".app":
            return parent
    return None


def _run(cmd, cwd=None, timeout=120) -> str:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise UpdateError((r.stderr or r.stdout).strip() or f"{cmd[0]} 失敗（{r.returncode}）")
    return r.stdout.strip()


# ---- 檢查 ----
def check() -> UpdateInfo:
    if FROZEN:
        return _check_release()
    return _check_git()


def _check_release() -> UpdateInfo:
    req = urllib.request.Request(LATEST_API, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        raise UpdateError(f"無法連線 GitHub：{exc}") from exc
    latest = str(data.get("tag_name", "")).lstrip("vV")
    if not latest:
        raise UpdateError("GitHub 沒有回傳版本號")
    info = UpdateInfo(current=__version__, latest=latest, available=is_newer(latest, __version__),
                      page_url=data.get("html_url") or RELEASES_PAGE)
    suffix = f"-{platform.machine()}.dmg"
    asset = next((a for a in data.get("assets", []) if str(a.get("name", "")).endswith(suffix)), None)
    if asset:
        info.dmg_url = asset.get("browser_download_url")
        info.dmg_size = int(asset.get("size") or 0)
    app = app_bundle_path()
    info.can_install = bool(info.dmg_url and app and os.access(app.parent, os.W_OK))
    return info


def _check_git() -> UpdateInfo:
    if not (SOURCE_DIR / ".git").exists():
        raise UpdateError("原始碼資料夾不是 git clone，請到 GitHub 下載新版")
    _run(["git", "fetch", "--quiet", "origin"], cwd=SOURCE_DIR)
    behind = int(_run(["git", "rev-list", "--count", "HEAD..@{u}"], cwd=SOURCE_DIR) or 0)
    head = _run(["git", "rev-parse", "--short", "HEAD"], cwd=SOURCE_DIR)
    upstream = _run(["git", "rev-parse", "--short", "@{u}"], cwd=SOURCE_DIR)
    return UpdateInfo(current=f"{__version__}（{head}）", latest=upstream, available=behind > 0)


# ---- 下載／準備 ----
def prepare(info: UpdateInfo) -> Path | None:
    """.app：下載 dmg、掛載、複製新版到 <App>.new 並驗證，回傳該路徑。原始碼：git pull，回傳 None。"""
    if not FROZEN:
        _run(["git", "pull", "--ff-only", "--quiet"], cwd=SOURCE_DIR)
        return None
    app = app_bundle_path()
    if not (info.can_install and app):
        raise UpdateError("無法自動安裝")
    work = Path(tempfile.mkdtemp(prefix="update-", dir=_cache_dir()))
    dmg = work / "NanoTape.dmg"
    req = urllib.request.Request(info.dmg_url, headers={"User-Agent": HEADERS["User-Agent"]})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp, open(dmg, "wb") as fh:
            shutil.copyfileobj(resp, fh, 1 << 20)
    except Exception as exc:
        shutil.rmtree(work, ignore_errors=True)
        raise UpdateError(f"下載失敗：{exc}") from exc
    if info.dmg_size and dmg.stat().st_size != info.dmg_size:
        shutil.rmtree(work, ignore_errors=True)
        raise UpdateError("下載的檔案大小不符")

    mnt = work / "mnt"
    mnt.mkdir()
    staged = app.with_name(app.name + ".new")
    try:
        _run(["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen",
              "-mountpoint", str(mnt), str(dmg)])
        try:
            src = mnt / f"{APP_NAME}.app"
            if not src.exists():
                raise UpdateError("dmg 內找不到 NanoTape.app")
            shutil.rmtree(staged, ignore_errors=True)
            _run(["ditto", str(src), str(staged)])
        finally:
            subprocess.run(["hdiutil", "detach", "-quiet", "-force", str(mnt)], capture_output=True)
        with open(staged / "Contents" / "Info.plist", "rb") as fh:
            ver = plistlib.load(fh).get("CFBundleShortVersionString", "")
        if parse_version(ver) != parse_version(info.latest):
            raise UpdateError(f"新版版本號不符（{ver}）")
        _run(["codesign", "--verify", "--deep", str(staged)])
        subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(staged)], capture_output=True)
    except Exception:
        shutil.rmtree(staged, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return staged


def _cache_dir() -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR


# ---- 換檔並重開 ----
def relaunch(staged: Path | None, pid: int | None = None) -> None:
    """起一支獨立 shell：等 pid 結束 → （.app）以 staged 取代舊版 → 重新開啟。呼叫端隨後自行結束程式。"""
    pid = pid or os.getpid()
    q = shlex.quote
    lines = [f"while kill -0 {pid} 2>/dev/null; do sleep 0.2; done"]
    if staged is not None:
        app = app_bundle_path() or staged.with_name(staged.name[:-len(".new")])
        old = app.with_name(app.name + ".old")
        lines += [
            f"rm -rf {q(str(old))}",
            f"mv {q(str(app))} {q(str(old))} && mv {q(str(staged))} {q(str(app))} "
            f"&& rm -rf {q(str(old))} || {{ [ -e {q(str(app))} ] || mv {q(str(old))} {q(str(app))}; }}",
            f"open {q(str(app))}",
        ]
    else:
        lines.append(f"cd {q(str(SOURCE_DIR))} && nohup {q(sys.executable)} main.py >>\"$HOME/Library/Logs/NanoTape.log\" 2>&1 &")
    subprocess.Popen(["/bin/sh", "-c", "\n".join(lines)], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
