"""AppController：主執行緒排程、背景派工、右鍵選單。"""
from __future__ import annotations

import logging
import threading
import time

import objc
from AppKit import (
    NSAlert, NSApp, NSAttributedString, NSFont, NSFontAttributeName, NSMenu, NSMenuItem,
    NSWorkspace,
)
from Foundation import NSURL
from Foundation import NSObject, NSRunLoop, NSRunLoopCommonModes, NSTimer
from PyObjCTools import AppHelper

from . import APP_NAME, metrics, theme, updater
from .config import load_config, load_watchlist, save_config, watchlist_mtime
from .scheduler import any_market_open, refresh_interval
from .service import DataService
from .ui.panel import FloatingPanel
from .ui.watchlist_editor import WatchlistEditor

log = logging.getLogger("nanotape.app")

OPACITY_LEVELS = (1.0, 0.8, 0.5)
NSControlStateValueOff, NSControlStateValueOn = 0, 1
INTRADAY_INTERVAL_SEC = 300   # 1 日走勢在盤中的 5 分 K 重抓間隔


class AppController(NSObject):
    def init(self):
        self = objc.super(AppController, self).init()
        if self is None:
            return None
        self.cfg = load_config()
        self.service = DataService()
        self.service.set_watchlist(load_watchlist())
        self._wl_mtime = watchlist_mtime()
        self._quote_busy = False
        self._hist_busy = False
        self._next_quote = 0.0
        self._next_hist = 0.0
        self._next_intraday = 0.0
        self.editor = None
        self._update_busy = False
        self.menu = self._build_menu()
        self.panel = FloatingPanel(self.cfg, self.menu, self)
        self.panel.render(self._snapshot(), self.cfg["color_mode"])
        self.panel.show()
        timer = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(1.0, self, "tick:", None, True)
        NSRunLoop.currentRunLoop().addTimer_forMode_(timer, NSRunLoopCommonModes)
        self.timer = timer
        self.tick_(None)
        return self

    # ---- 排程 ----
    def tick_(self, _timer):
        now = time.time()
        mt = watchlist_mtime()
        if mt and mt != self._wl_mtime:
            self._wl_mtime = mt
            self._reload_watchlist()
        if not self._hist_busy and (now >= self._next_hist or
                                    (self._trend_days() == 1 and now >= self._next_intraday)):
            self._start_history()
        if not self._quote_busy and now >= self._next_quote:
            self._start_quotes()

    @objc.python_method
    def _start_quotes(self):
        self._quote_busy = True

        def work():
            try:
                self.service.refresh_quotes()
            except Exception:
                log.exception("refresh quotes")
            AppHelper.callAfter(self._quotes_done)

        threading.Thread(target=work, daemon=True, name="nanotape-quotes").start()

    @objc.python_method
    def _quotes_done(self):
        # 快照在主執行緒現做：背景執行緒跑的期間若觀察清單被編輯，才不會畫出舊順序
        self._quote_busy = False
        self._next_quote = time.time() + refresh_interval(self.service.markets(), self.cfg)
        self.panel.render(self._snapshot(), self.cfg["color_mode"])

    @objc.python_method
    def _trend_days(self):
        return metrics.normalize_trend_days(self.cfg.get("trend_days"))

    @objc.python_method
    def _snapshot(self):
        return self.service.snapshot(self._trend_days())

    @objc.python_method
    def _start_history(self):
        self._hist_busy = True
        now = time.time()
        daily = now >= self._next_hist
        intraday = self._trend_days() == 1 and now >= self._next_intraday

        def work():
            try:
                self.service.refresh_history(daily=daily, intraday=intraday)
            except Exception:
                log.exception("refresh history")
            AppHelper.callAfter(self._history_done, daily, intraday)

        threading.Thread(target=work, daemon=True, name="nanotape-history").start()

    @objc.python_method
    def _history_done(self, daily, intraday):
        self._hist_busy = False
        now = time.time()
        if daily:
            self._next_hist = now + float(self.cfg.get("history_interval_sec", 3600))
        if intraday:
            # 盤中 5 分鐘重抓；收盤後當日走勢不會再變，跟日 K 同頻率
            fast = any_market_open(self.service.markets())
            self._next_intraday = now + (INTRADAY_INTERVAL_SEC if fast
                                         else float(self.cfg.get("history_interval_sec", 3600)))
        self.panel.render(self._snapshot(), self.cfg["color_mode"])

    @objc.python_method
    def _reload_watchlist(self):
        items = load_watchlist()
        if not items:
            return
        self.service.set_watchlist(items)
        self.panel.render(self._snapshot(), self.cfg["color_mode"])
        self._next_quote = 0.0
        self._next_hist = 0.0
        self._next_intraday = 0.0

    # ---- 選單 ----
    @objc.python_method
    def _item(self, title, action, tag=0):
        it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
        it.setTarget_(self)
        it.setTag_(tag)
        return it

    @objc.python_method
    def _build_menu(self):
        menu = NSMenu.alloc().initWithTitle_(APP_NAME)
        menu.setAutoenablesItems_(False)
        menu.setDelegate_(self)

        header = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(APP_NAME, None, "")
        header.setAttributedTitle_(NSAttributedString.alloc().initWithString_attributes_(
            APP_NAME, {NSFontAttributeName: NSFont.boldSystemFontOfSize_(13)}))
        header.setEnabled_(False)
        menu.addItem_(header)
        menu.addItem_(NSMenuItem.separatorItem())

        menu.addItem_(self._item("即時刷新", "refreshNow:"))
        self.topmost_item = self._item("永遠置頂", "toggleTopmost:")
        menu.addItem_(self.topmost_item)

        op_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("透明度", None, "")
        op_menu = NSMenu.alloc().initWithTitle_("透明度")
        op_menu.setAutoenablesItems_(False)
        self.opacity_items = []
        for v in OPACITY_LEVELS:
            it = self._item(f"{int(v * 100)}%", "setOpacity:", int(v * 100))
            op_menu.addItem_(it)
            self.opacity_items.append(it)
        op_item.setSubmenu_(op_menu)
        menu.addItem_(op_item)

        th_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("主題", None, "")
        th_menu = NSMenu.alloc().initWithTitle_("主題")
        th_menu.setAutoenablesItems_(False)
        self.theme_items = []
        for idx, key in enumerate(theme.THEME_ORDER):
            it = self._item(theme.THEMES[key].label, "setTheme:", idx)
            th_menu.addItem_(it)
            self.theme_items.append(it)
        th_item.setSubmenu_(th_menu)
        menu.addItem_(th_item)

        tr_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("走勢區間", None, "")
        tr_menu = NSMenu.alloc().initWithTitle_("走勢區間")
        tr_menu.setAutoenablesItems_(False)
        self.trend_items = []
        for d in metrics.TREND_DAYS:
            it = self._item(f"近 {d} 日", "setTrendDays:", d)
            tr_menu.addItem_(it)
            self.trend_items.append(it)
        tr_item.setSubmenu_(tr_menu)
        menu.addItem_(tr_item)
        self.trend_menu_item = tr_item

        self.show_trend_item = self._item("顯示走勢圖", "toggleShowTrend:")
        menu.addItem_(self.show_trend_item)
        self.show_change_item = self._item("顯示當日漲跌", "toggleShowChange:")
        menu.addItem_(self.show_change_item)

        self.color_item = self._item("", "toggleColorMode:")
        menu.addItem_(self.color_item)
        menu.addItem_(NSMenuItem.separatorItem())
        menu.addItem_(self._item("編輯觀察清單…", "editWatchlist:"))
        self.update_item = self._item("檢查更新…", "checkUpdate:")
        menu.addItem_(self.update_item)
        menu.addItem_(NSMenuItem.separatorItem())
        menu.addItem_(self._item(f"退出 {APP_NAME}", "quitApp:"))
        self._sync_menu()
        return menu

    @objc.python_method
    def _sync_menu(self):
        self.topmost_item.setState_(NSControlStateValueOn if self.cfg.get("always_on_top") else NSControlStateValueOff)
        cur = int(round(float(self.cfg.get("opacity", 1.0)) * 100))
        for it in self.opacity_items:
            it.setState_(NSControlStateValueOn if it.tag() == cur else NSControlStateValueOff)
        cur_theme = theme.get_palette(self.cfg.get("theme")).key
        for it in self.theme_items:
            on = theme.THEME_ORDER[it.tag()] == cur_theme
            it.setState_(NSControlStateValueOn if on else NSControlStateValueOff)
        show_trend = self.cfg.get("show_trend", True)
        self.show_trend_item.setState_(NSControlStateValueOn if show_trend else NSControlStateValueOff)
        self.show_change_item.setState_(
            NSControlStateValueOn if self.cfg.get("show_change", True) else NSControlStateValueOff)
        self.trend_menu_item.setEnabled_(bool(show_trend))
        cur_days = self._trend_days()
        for it in self.trend_items:
            it.setState_(NSControlStateValueOn if it.tag() == cur_days else NSControlStateValueOff)
        asian = self.cfg.get("color_mode") != "western"
        self.color_item.setTitle_("配色：紅漲綠跌（切換為綠漲紅跌）" if asian else "配色：綠漲紅跌（切換為紅漲綠跌）")

    def menuNeedsUpdate_(self, menu):
        self._sync_menu()

    def refreshNow_(self, sender):
        self._next_quote = 0.0
        self._next_hist = 0.0
        self._next_intraday = 0.0
        self.tick_(None)

    def toggleTopmost_(self, sender):
        self.cfg["always_on_top"] = not self.cfg.get("always_on_top", True)
        self.panel.apply_window_behavior()
        self._save()

    def setOpacity_(self, sender):
        self.cfg["opacity"] = sender.tag() / 100.0
        self.panel.set_opacity(self.cfg["opacity"])
        self._save()

    def setTheme_(self, sender):
        self.cfg["theme"] = theme.THEME_ORDER[sender.tag()]
        self.panel.apply_theme(self.cfg["theme"])
        self.panel.render(self._snapshot(), self.cfg["color_mode"])
        self._save()

    def setTrendDays_(self, sender):
        self.cfg["trend_days"] = metrics.normalize_trend_days(sender.tag())
        self.panel.render(self._snapshot(), self.cfg["color_mode"])
        if self.cfg["trend_days"] == 1:
            self._next_intraday = 0.0   # 立刻補抓當日 5 分 K
            self.tick_(None)
        self._save()

    def toggleShowTrend_(self, sender):
        self.cfg["show_trend"] = not self.cfg.get("show_trend", True)
        self.panel.render(self._snapshot(), self.cfg["color_mode"])
        self._save()

    def toggleShowChange_(self, sender):
        self.cfg["show_change"] = not self.cfg.get("show_change", True)
        self.panel.render(self._snapshot(), self.cfg["color_mode"])
        self._save()

    def toggleColorMode_(self, sender):
        self.cfg["color_mode"] = "western" if self.cfg.get("color_mode") != "western" else "asian"
        self.panel.render(self._snapshot(), self.cfg["color_mode"])
        self._save()

    def editWatchlist_(self, sender):
        if self.editor is None:
            self.editor = WatchlistEditor.alloc().init().setup(self._watchlist_edited)
        self.editor.show()

    @objc.python_method
    def _watchlist_edited(self):
        self._wl_mtime = watchlist_mtime()
        self._reload_watchlist()

    # ---- 更新 ----
    def checkUpdate_(self, sender):
        if self._update_busy:
            return
        self._set_update_busy("檢查更新中…")

        def work():
            try:
                res = updater.check()
            except Exception as exc:
                res = exc
            AppHelper.callAfter(self._update_checked, res)

        threading.Thread(target=work, daemon=True).start()

    @objc.python_method
    def _set_update_busy(self, title=None):
        self._update_busy = title is not None
        self.update_item.setTitle_(title or "檢查更新…")
        self.update_item.setEnabled_(title is None)

    @objc.python_method
    def _alert(self, title, text, buttons=("好",)):
        if NSApp.respondsToSelector_("activate"):
            NSApp.activate()
        else:
            NSApp.activateIgnoringOtherApps_(True)
        alert = NSAlert.alloc().init()
        alert.setMessageText_(title)
        alert.setInformativeText_(text)
        for b in buttons:
            alert.addButtonWithTitle_(b)
        return alert.runModal() - 1000   # 0 = 第一顆按鈕

    @objc.python_method
    def _update_checked(self, res):
        self._set_update_busy()
        if isinstance(res, Exception):
            log.warning("update check failed: %s", res)
            self._alert("無法檢查更新", str(res))
            return
        if not res.available:
            self._alert("已是最新版本", f"{APP_NAME} {res.current}")
            return
        if not updater.FROZEN or res.can_install:
            if self._alert(f"有新版本 {res.latest}", f"目前版本 {res.current}",
                           ("更新並重新開啟", "稍後")) != 0:
                return
            self._set_update_busy("下載更新中…")

            def work():
                try:
                    out = ("ok", updater.prepare(res))
                except Exception as exc:
                    out = ("error", exc)
                AppHelper.callAfter(self._update_prepared, out)

            threading.Thread(target=work, daemon=True).start()
            return
        if self._alert(f"有新版本 {res.latest}", f"目前版本 {res.current}",
                       ("前往下載", "稍後")) == 0:
            NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(res.page_url))

    @objc.python_method
    def _update_prepared(self, out):
        kind, val = out
        if kind == "error":
            self._set_update_busy()
            log.warning("update failed: %s", val)
            self._alert("更新失敗", str(val))
            return
        log.info("update staged, relaunching")
        updater.relaunch(val)
        self.quitApp_(None)

    def quitApp_(self, sender):
        self._save()
        NSApp.terminate_(None)

    # ---- 視窗位置記憶 ----
    def windowDidMove_(self, notification):
        if getattr(self, "panel", None) is None:
            return
        x, top = self.panel.top_left()
        self.cfg["window"] = {"x": round(x, 1), "top": round(top, 1)}
        self._save()

    @objc.python_method
    def _save(self):
        try:
            save_config(self.cfg)
        except OSError as exc:
            log.warning("save config failed: %s", exc)
