"""打包 NanoTape.app（PyInstaller，內含 Python 與所有套件）與安裝用 .dmg。

用法：
    .venv/bin/pip install -r requirements.txt -r requirements-dev.txt
    .venv/bin/python tools/build_app.py

產出：
    dist/NanoTape.app
    dist/NanoTape-<版本>-<架構>.dmg
"""
from __future__ import annotations

import os
import platform
import plistlib
import shutil
import subprocess
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
sys.path.insert(0, PROJECT)

import make_icon  # noqa: E402
from nanotape import APP_NAME, __version__  # noqa: E402

BUNDLE_ID = "io.github.nanotape"
BUILD = os.path.join(PROJECT, "build")
DIST = os.path.join(PROJECT, "dist")


def run(cmd, **kw):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def build_app() -> str:
    icns = make_icon.main(os.path.join(BUILD, "icon"))
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
         "--name", APP_NAME,
         "--icon", icns,
         "--osx-bundle-identifier", BUNDLE_ID,
         "--workpath", os.path.join(BUILD, "pyinstaller"),
         "--specpath", BUILD,
         "--distpath", DIST,
         "--add-data", f"{os.path.join(PROJECT, 'config.example.json')}:.",
         "--add-data", f"{os.path.join(PROJECT, 'watchlist.example.json')}:.",
         "--collect-submodules", "providers",
         "--collect-data", "yfinance",
         "--collect-all", "curl_cffi",
         "--exclude-module", "tkinter",
         os.path.join(PROJECT, "main.py")], cwd=PROJECT)

    app = os.path.join(DIST, f"{APP_NAME}.app")
    plist_path = os.path.join(app, "Contents", "Info.plist")
    with open(plist_path, "rb") as f:
        info = plistlib.load(f)
    info.update({
        "CFBundleDisplayName": APP_NAME,
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": __version__,
        "LSUIElement": True,              # 不出現在 Dock / ⌘Tab
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.finance",
    })
    with open(plist_path, "wb") as f:
        plistlib.dump(info, f)
    # 改過 Info.plist 要重新 ad-hoc 簽名，否則 Apple Silicon 會拒絕執行
    run(["codesign", "--force", "--deep", "--sign", "-", app])
    return app


def build_dmg(app: str) -> str:
    arch = platform.machine()  # arm64 / x86_64
    dmg = os.path.join(DIST, f"{APP_NAME}-{__version__}-{arch}.dmg")
    stage = os.path.join(BUILD, "dmg")
    shutil.rmtree(stage, ignore_errors=True)
    os.makedirs(stage)
    run(["ditto", app, os.path.join(stage, f"{APP_NAME}.app")])
    os.symlink("/Applications", os.path.join(stage, "Applications"))
    if os.path.exists(dmg):
        os.remove(dmg)
    run(["hdiutil", "create", "-volname", APP_NAME, "-srcfolder", stage,
         "-fs", "HFS+", "-format", "UDZO", "-ov", dmg])
    return dmg


if __name__ == "__main__":
    app = build_app()
    dmg = build_dmg(app)
    print("\nApp:", app)
    print("DMG:", dmg)
