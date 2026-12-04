"""觀察清單編輯視窗：上方模糊搜尋加入、下方清單編輯（改名、折溢價、槓桿基準、排序、移除）。

每次變更立即寫入 watchlist.json 並通知 AppController 重載（只能在主執行緒使用）。
"""
from __future__ import annotations

import threading

import objc
from AppKit import (
    NSApp, NSBezelStyleRounded, NSFont, NSButton, NSButtonCell, NSMakeRect, NSPopUpButtonCell,
    NSScrollView, NSSearchField, NSTableColumn, NSTableView, NSWindow,
)
from Foundation import NSIndexSet, NSObject
from PyObjCTools import AppHelper

from providers import get_provider

from .. import search
from ..config import load_watchlist, save_watchlist

WIN_W, WIN_H = 640.0, 560.0
MARGIN = 16.0

NSWindowStyleMaskTitled = 1 << 0
NSWindowStyleMaskClosable = 1 << 1
NSWindowStyleMaskMiniaturizable = 1 << 2
NSSwitchButton = 3
NSBackingStoreBuffered = 2
NSTableViewSelectionHighlightStyleRegular = 0

# 槓桿基準固定候選（再加上清單內其他標的）
BASE_BENCHMARKS = [("tse_t00.tw", "加權指數"), ("otc_o00.tw", "櫃買指數")]


def _sel_name(sel) -> str:
    return sel.decode() if isinstance(sel, bytes) else str(sel)


def _table(frame, columns, owner, editable=()):
    scroll = NSScrollView.alloc().initWithFrame_(frame)
    scroll.setHasVerticalScroller_(True)
    scroll.setBorderType_(2)  # NSBezelBorder
    table = NSTableView.alloc().initWithFrame_(NSMakeRect(0, 0, frame.size.width, frame.size.height))
    for ident, title, width in columns:
        col = NSTableColumn.alloc().initWithIdentifier_(ident)
        col.headerCell().setStringValue_(title)
        col.setWidth_(width)
        col.setEditable_(ident in editable)
        table.addTableColumn_(col)
    table.setUsesAlternatingRowBackgroundColors_(True)
    table.setRowHeight_(24)
    table.setAllowsMultipleSelection_(False)
    table.setDataSource_(owner)
    table.setDelegate_(owner)
    scroll.setDocumentView_(table)
    return scroll, table


def _button(title, frame, target, action):
    b = NSButton.alloc().initWithFrame_(frame)
    b.setTitle_(title)
    b.setBezelStyle_(NSBezelStyleRounded)
    b.setTarget_(target)
    b.setAction_(action)
    return b


class WatchlistEditor(NSObject):
    @objc.python_method
    def setup(self, on_change):
        self.on_change = on_change
        self.items: list[dict] = load_watchlist()
        self.universe: list[dict] = search.cached_universe()
        self.results: list[dict] = []
        self.bench_options: list[tuple[str, str]] = []
        self.res_table = self.wl_table = None  # 建表時 data source 就會被呼叫，先佔位

        style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable
        w = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, WIN_W, WIN_H), style, NSBackingStoreBuffered, False)
        w.setTitle_("NanoTape · 觀察清單")
        w.setReleasedWhenClosed_(False)
        w.setDelegate_(self)
        w.center()
        cv = w.contentView()
        inner_w = WIN_W - MARGIN * 2

        # ---- 搜尋 ----
        top = WIN_H - MARGIN
        sf = NSSearchField.alloc().initWithFrame_(NSMakeRect(MARGIN, top - 26, inner_w, 26))
        sf.setPlaceholderString_("搜尋")
        sf.setDelegate_(self)
        sf.cell().setSendsSearchStringImmediately_(True)
        cv.addSubview_(sf)

        res_h = 190.0
        res_scroll, res_table = _table(
            NSMakeRect(MARGIN, top - 34 - res_h, inner_w, res_h),
            [("symbol", "代號", 90), ("name", "名稱", 330), ("type", "類型", 100), ("added", "", 60)],
            self)
        res_table.setTarget_(self)
        res_table.setDoubleAction_("addSelected:")
        cv.addSubview_(res_scroll)

        add_y = top - 34 - res_h - 36
        self.add_btn = _button("加入", NSMakeRect(WIN_W - MARGIN - 90, add_y, 90, 30), self, "addSelected:")
        cv.addSubview_(self.add_btn)

        # ---- 觀察清單 ----
        list_top = add_y - 10
        list_bottom = MARGIN + 40
        wl_scroll, wl_table = _table(
            NSMakeRect(MARGIN, list_bottom, inner_w, list_top - list_bottom),
            [("name", "名稱", 210), ("symbol", "代號", 90), ("type", "類型", 80),
             ("show_nav", "折溢價", 60), ("benchmark", "槓桿基準", 150)],
            self, editable=("name", "show_nav", "benchmark"))
        nav_cell = NSButtonCell.alloc().init()
        nav_cell.setButtonType_(NSSwitchButton)
        nav_cell.setTitle_("")
        wl_table.tableColumnWithIdentifier_("show_nav").setDataCell_(nav_cell)
        self.bench_cell = NSPopUpButtonCell.alloc().initTextCell_pullsDown_("", False)
        self.bench_cell.setControlSize_(1)  # small：一般下拉外觀，看得出可點
        self.bench_cell.setFont_(NSFont.systemFontOfSize_(NSFont.smallSystemFontSize()))
        wl_table.tableColumnWithIdentifier_("benchmark").setDataCell_(self.bench_cell)
        cv.addSubview_(wl_scroll)

        cv.addSubview_(_button("上移", NSMakeRect(MARGIN, MARGIN, 80, 30), self, "moveUp:"))
        cv.addSubview_(_button("下移", NSMakeRect(MARGIN + 86, MARGIN, 80, 30), self, "moveDown:"))
        cv.addSubview_(_button("移除", NSMakeRect(WIN_W - MARGIN - 90, MARGIN, 90, 30), self, "removeSelected:"))

        self.window, self.search_field = w, sf
        self.res_table, self.wl_table = res_table, wl_table
        self._rebuild_bench_options()
        self._refresh_add_button()
        self._load_universe_async()
        return self

    # ---- 顯示 ----
    @objc.python_method
    def show(self):
        self.items = load_watchlist()
        self._rebuild_bench_options()
        self.wl_table.reloadData()
        self.res_table.reloadData()
        self._refresh_add_button()
        if NSApp.respondsToSelector_("activate"):
            NSApp.activate()
        else:
            NSApp.activateIgnoringOtherApps_(True)
        self.window.makeKeyAndOrderFront_(None)
        self.window.makeFirstResponder_(self.search_field)

    @objc.python_method
    def _load_universe_async(self):
        def work():
            items = search.load_universe()
            AppHelper.callAfter(self._universe_loaded, items)
        threading.Thread(target=work, daemon=True, name="nanotape-universe").start()

    @objc.python_method
    def _universe_loaded(self, items):
        if items:
            self.universe = items
            self._run_search()

    # ---- 搜尋 ----
    def controlTextDidChange_(self, notification):
        self._run_search()

    @objc.python_method
    def _run_search(self):
        self.results = search.search(self.universe, self.search_field.stringValue())
        self.res_table.reloadData()
        if self.results:
            self.res_table.selectRowIndexes_byExtendingSelection_(NSIndexSet.indexSetWithIndex_(0), False)
        self._refresh_add_button()

    def control_textView_doCommandBySelector_(self, control, text_view, selector):
        if control is not self.search_field:
            return False
        name = _sel_name(selector)
        n = len(self.results)
        if name in ("moveDown:", "moveUp:") and n:
            row = self.res_table.selectedRow()
            row = min(n - 1, row + 1) if name == "moveDown:" else max(0, row - 1)
            self.res_table.selectRowIndexes_byExtendingSelection_(NSIndexSet.indexSetWithIndex_(row), False)
            self.res_table.scrollRowToVisible_(row)
            return True
        if name == "insertNewline:":
            self.addSelected_(None)
            return True
        return False

    @objc.python_method
    def _codes(self):
        return {i["code"].lower() for i in self.items}

    @objc.python_method
    def _refresh_add_button(self):
        row = self.res_table.selectedRow()
        ok = 0 <= row < len(self.results) and self.results[row]["code"].lower() not in self._codes()
        self.add_btn.setEnabled_(ok)

    def addSelected_(self, sender):
        row = self.res_table.selectedRow()
        if not (0 <= row < len(self.results)):
            return
        info = self.results[row]
        existing = [i for i, it in enumerate(self.items) if it["code"].lower() == info["code"].lower()]
        if existing:
            self._select_wl(existing[0])
            return
        p = get_provider(info.get("market", ""))
        if p is None:
            return
        self.items.append(p.make_watch_item(info))
        self._commit(select=len(self.items) - 1)
        self.search_field.setStringValue_("")
        self._run_search()
        self.window.makeFirstResponder_(self.search_field)

    # ---- 清單編輯 ----
    def moveUp_(self, sender):
        self._move(-1)

    def moveDown_(self, sender):
        self._move(1)

    @objc.python_method
    def _move(self, delta):
        i = self.wl_table.selectedRow()
        j = i + delta
        if not (0 <= i < len(self.items) and 0 <= j < len(self.items)):
            return
        self.items[i], self.items[j] = self.items[j], self.items[i]
        self._commit(select=j)

    def removeSelected_(self, sender):
        i = self.wl_table.selectedRow()
        if not (0 <= i < len(self.items)):
            return
        removed = self.items.pop(i)["code"]
        for it in self.items:  # 被當作基準的標的移除時，一併清掉引用
            if it.get("benchmark") == removed and removed not in dict(BASE_BENCHMARKS):
                it.pop("benchmark", None)
        self._commit(select=min(i, len(self.items) - 1))

    @objc.python_method
    def _select_wl(self, row):
        if 0 <= row < len(self.items):
            self.wl_table.selectRowIndexes_byExtendingSelection_(NSIndexSet.indexSetWithIndex_(row), False)
            self.wl_table.scrollRowToVisible_(row)

    @objc.python_method
    def _commit(self, select=None):
        save_watchlist(self.items)
        self._rebuild_bench_options()
        self.wl_table.reloadData()
        self.res_table.reloadData()
        if select is not None:
            self._select_wl(select)
        self._refresh_add_button()
        if self.on_change:
            self.on_change()

    @objc.python_method
    def _rebuild_bench_options(self):
        opts = [("", "無")] + list(BASE_BENCHMARKS)
        seen = {c for c, _ in opts}
        for it in self.items:
            if it["code"] not in seen:
                opts.append((it["code"], it.get("name", it["code"])))
                seen.add(it["code"])
            b = it.get("benchmark")
            if b and b not in seen:  # 基準不在清單裡（如自動設的 0050）→ 從全標的清單找名稱
                opts.append((b, self._name_of(b)))
                seen.add(b)
        self.bench_options = opts
        self.bench_cell.removeAllItems()
        self.bench_cell.addItemsWithTitles_([t for _, t in opts])

    @objc.python_method
    def _name_of(self, code):
        for u in self.universe:
            if u["code"].lower() == code.lower():
                return u.get("name", code)
        return code

    @objc.python_method
    def _type_label(self, code):
        for u in self.universe:
            if u["code"].lower() == code.lower():
                return u.get("type_label", "")
        return ""

    # ---- NSTableView data source ----
    def numberOfRowsInTableView_(self, table):
        if table is self.res_table:
            return len(self.results)
        if table is self.wl_table:
            return len(self.items)
        return 0

    def tableView_objectValueForTableColumn_row_(self, table, column, row):
        ident = column.identifier()
        if table is self.res_table:
            r = self.results[row]
            if ident == "symbol":
                return r.get("symbol", "")
            if ident == "name":
                return r.get("name", "")
            if ident == "type":
                return r.get("type_label", "")
            return "✓" if r["code"].lower() in self._codes() else ""
        it = self.items[row]
        if ident == "name":
            return it.get("name", "")
        if ident == "symbol":
            p = get_provider(it.get("market", ""))
            return p.display_symbol(it["code"]) if p else it["code"]
        if ident == "type":
            return self._type_label(it["code"])
        if ident == "show_nav":
            return 1 if it.get("show_nav") else 0
        if ident == "benchmark":
            codes = [c for c, _ in self.bench_options]
            b = it.get("benchmark", "")
            return codes.index(b) if b in codes else 0
        return ""

    def tableView_setObjectValue_forTableColumn_row_(self, table, value, column, row):
        if table is not self.wl_table or not (0 <= row < len(self.items)):
            return
        it = self.items[row]
        ident = column.identifier()
        if ident == "name":
            name = str(value or "").strip()
            if not name:
                return
            it["name"] = name
        elif ident == "show_nav":
            if value:
                it["show_nav"] = True
            else:
                it.pop("show_nav", None)
        elif ident == "benchmark":
            idx = int(value or 0)
            code = self.bench_options[idx][0] if 0 <= idx < len(self.bench_options) else ""
            if not code or code == it["code"]:
                it.pop("benchmark", None)
            else:
                it["benchmark"] = code
        else:
            return
        self._commit(select=row)

    def tableViewSelectionDidChange_(self, notification):
        if notification.object() is self.res_table:
            self._refresh_add_button()

    # ---- 視窗 ----
    def windowWillClose_(self, notification):
        self.window.makeFirstResponder_(None)  # 結束儲存格編輯，讓未按 Enter 的改名也寫入
