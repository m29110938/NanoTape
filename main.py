"""NanoTape 進入點：.venv/bin/python main.py"""
import fcntl
import logging
import os
import sys

from AppKit import NSApplication, NSMenu, NSMenuItem
from PyObjCTools import AppHelper

from nanotape import APP_NAME
from nanotape.app import AppController

NSApplicationActivationPolicyAccessory = 1


def build_main_menu(app):
    """Accessory app 不顯示選單列，但快捷鍵（⌘C/⌘V/⌘A/⌘Z/⌘W/⌘Q）要靠 mainMenu 才會生效。"""
    def submenu(title, entries):
        item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, None, "")
        menu = NSMenu.alloc().initWithTitle_(title)
        for label, action, key, mask in entries:
            it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(label, action, key)
            if mask is not None:
                it.setKeyEquivalentModifierMask_(mask)
            menu.addItem_(it)
        item.setSubmenu_(menu)
        return item

    cmd, cmd_shift = 1 << 20, (1 << 20) | (1 << 17)
    main_menu = NSMenu.alloc().init()
    main_menu.addItem_(submenu(APP_NAME, [(f"退出 {APP_NAME}", "terminate:", "q", None)]))
    main_menu.addItem_(submenu("編輯", [
        ("復原", "undo:", "z", None), ("重做", "redo:", "z", cmd_shift),
        ("剪下", "cut:", "x", None), ("拷貝", "copy:", "c", None),
        ("貼上", "paste:", "v", None), ("全選", "selectAll:", "a", cmd),
    ]))
    main_menu.addItem_(submenu("視窗", [("關閉", "performClose:", "w", None)]))
    app.setMainMenu_(main_menu)


from nanotape.config import CACHE_DIR, FROZEN  # noqa: E402

LOCK_PATH = os.path.join(CACHE_DIR, "nanotape.lock")
LOG_PATH = os.path.expanduser("~/Library/Logs/NanoTape.log")


def acquire_single_instance():
    """同時只跑一個 NanoTape：已經在跑就直接結束（回傳 None）。lock 檔要一直開著。"""
    os.makedirs(os.path.dirname(LOCK_PATH), exist_ok=True)
    fh = open(LOCK_PATH, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    fh.write(str(os.getpid()))
    fh.flush()
    return fh


def main():
    log_kw = {"filename": LOG_PATH} if FROZEN else {}  # .app 沒有終端機，記錄寫檔
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s", **log_kw)
    if sys.platform != "darwin":
        sys.exit(f"{APP_NAME} 只支援 macOS")
    lock = acquire_single_instance()
    if lock is None:
        logging.info("%s 已在執行中，略過這次啟動", APP_NAME)
        return
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    build_main_menu(app)
    controller = AppController.alloc().init()
    app.setDelegate_(controller)
    AppHelper.runEventLoop(installInterrupt=True)


if __name__ == "__main__":
    main()
