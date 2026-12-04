"""NSPanel 懸浮視窗：毛玻璃、圓角、拖曳、置頂、跨桌面。"""
from __future__ import annotations

import AppKit
import objc
from AppKit import (
    NSAppearance, NSBackingStoreBuffered, NSBezierPath, NSColor, NSImage,
    NSMakeRect, NSPanel, NSScreen, NSView, NSVisualEffectView,
)

from .. import theme
from .row_view import ROW_HEIGHT, RowView, row_width

CORNER_RADIUS = 14.0
PAD_Y = 6.0

NSWindowStyleMaskBorderless = 0
NSWindowStyleMaskNonactivatingPanel = 1 << 7
NSNormalWindowLevel = 0
NSFloatingWindowLevel = 3
NSWindowCollectionBehaviorCanJoinAllSpaces = 1 << 0
NSWindowCollectionBehaviorStationary = 1 << 4
NSWindowCollectionBehaviorIgnoresCycle = 1 << 6
NSWindowCollectionBehaviorFullScreenAuxiliary = 1 << 8
NSVisualEffectBlendingModeBehindWindow = 0
NSVisualEffectStateActive = 1
NSImageResizingModeStretch = 1
SCREEN_MARGIN = 16.0


def _rounded_mask(radius):
    edge = radius * 2 + 1

    def draw(rect):
        NSColor.blackColor().set()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, radius, radius).fill()
        return True

    img = NSImage.imageWithSize_flipped_drawingHandler_((edge, edge), False, draw)
    img.setCapInsets_(AppKit.NSEdgeInsets(radius, radius, radius, radius))
    img.setResizingMode_(NSImageResizingModeStretch)
    return img


class TintView(NSView):
    """毛玻璃上的圓角底色層：毛玻璃主題用半透明壓住桌面顏色確保對比；實色主題 alpha=1 蓋滿。"""

    def initWithFrame_(self, frame):
        self = objc.super(TintView, self).initWithFrame_(frame)
        if self is None:
            return None
        self.rgba = (0.0, 0.0, 0.0, 0.0)
        return self

    @objc.python_method
    def set_rgba(self, rgba):
        self.rgba = tuple(rgba)
        self.setNeedsDisplay_(True)

    def mouseDownCanMoveWindow(self):
        return True

    def drawRect_(self, rect):
        if self.rgba[3] <= 0:
            return
        NSColor.colorWithSRGBRed_green_blue_alpha_(*self.rgba).setFill()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            self.bounds(), CORNER_RADIUS, CORNER_RADIUS).fill()


class FloatingPanel:
    """包裝 NSPanel；只能在主執行緒使用。"""

    def __init__(self, cfg, menu, delegate):
        self.cfg = cfg
        self.menu = menu
        self.rows: list[RowView] = []
        self.width = self._calc_width()

        style = NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel
        p = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, self.width, self._height(0)), style, NSBackingStoreBuffered, False)
        p.setOpaque_(False)
        p.setBackgroundColor_(NSColor.clearColor())
        p.setHasShadow_(True)
        p.setMovableByWindowBackground_(True)
        p.setHidesOnDeactivate_(False)
        p.setReleasedWhenClosed_(False)
        p.setFloatingPanel_(True)
        p.setBecomesKeyOnlyIfNeeded_(True)
        p.setTitle_("NanoTape")

        fx = NSVisualEffectView.alloc().initWithFrame_(p.contentView().bounds())
        fx.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
        fx.setState_(NSVisualEffectStateActive)
        fx.setMaskImage_(_rounded_mask(CORNER_RADIUS))
        fx.setAutoresizingMask_(2 | 16)  # width | height sizable
        fx.setMenu_(menu)
        p.setContentView_(fx)

        tint = TintView.alloc().initWithFrame_(fx.bounds())
        tint.setAutoresizingMask_(2 | 16)
        tint.setMenu_(menu)
        fx.addSubview_(tint)
        self.tint = tint

        self.panel, self.fx = p, fx
        self.apply_theme(cfg.get("theme"))
        self.apply_window_behavior()
        self.panel.setAlphaValue_(float(cfg.get("opacity", 1.0)))
        self._place_initial()
        p.setDelegate_(delegate)  # 放好初始位置後才掛 delegate，避免 windowDidMove_ 早觸發

    def _calc_width(self):
        return row_width(self.cfg.get("show_trend", True), self.cfg.get("show_change", True))

    def _height(self, n):
        return PAD_Y * 2 + ROW_HEIGHT * max(n, 1)

    # ---- 行為 ----
    def apply_window_behavior(self):
        self.panel.setLevel_(NSFloatingWindowLevel if self.cfg.get("always_on_top", True) else NSNormalWindowLevel)
        behavior = NSWindowCollectionBehaviorIgnoresCycle | NSWindowCollectionBehaviorFullScreenAuxiliary
        if self.cfg.get("join_all_spaces", True):
            behavior |= NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorStationary
        self.panel.setCollectionBehavior_(behavior)

    def apply_theme(self, key):
        pal = theme.get_palette(key)
        self.pal = pal
        name = "NSAppearanceNameDarkAqua" if pal.dark else "NSAppearanceNameAqua"
        self.panel.setAppearance_(NSAppearance.appearanceNamed_(name))
        self.fx.setMaterial_(pal.material)
        alpha = float(self.cfg.get("background_tint", 0.45)) if pal.glass else 1.0
        self.tint.set_rgba((*pal.base, max(0.0, min(1.0, alpha))))

    def set_opacity(self, value):
        self.panel.setAlphaValue_(value)

    def show(self):
        self.panel.orderFrontRegardless()

    # ---- 位置 ----
    def _place_initial(self):
        frame = self.panel.frame()
        h = frame.size.height
        win = self.cfg.get("window") or {}
        x, top = win.get("x"), win.get("top")
        if x is not None and top is not None and self._on_any_screen(x, top):
            self.panel.setFrame_display_(NSMakeRect(x, top - h, self.width, h), True)
            return
        vf = NSScreen.mainScreen().visibleFrame()
        corner = self.cfg.get("corner", "top-right")
        left = vf.origin.x + SCREEN_MARGIN
        right = vf.origin.x + vf.size.width - self.width - SCREEN_MARGIN
        bottom = vf.origin.y + SCREEN_MARGIN
        topy = vf.origin.y + vf.size.height - SCREEN_MARGIN
        px = left if "left" in corner else right
        py = (bottom if "bottom" in corner else topy - h)
        self.panel.setFrame_display_(NSMakeRect(px, py, self.width, h), True)

    @staticmethod
    def _on_any_screen(x, top):
        for s in NSScreen.screens():
            f = s.frame()
            if f.origin.x <= x + 20 <= f.origin.x + f.size.width and f.origin.y < top <= f.origin.y + f.size.height:
                return True
        return False

    def top_left(self):
        f = self.panel.frame()
        return f.origin.x, f.origin.y + f.size.height

    # ---- 內容 ----
    def render(self, models, color_mode):
        n = len(models)
        while len(self.rows) < n:
            rv = RowView.alloc().initWithFrame_(NSMakeRect(0, 0, self.width, ROW_HEIGHT))
            rv.setMenu_(self.menu)
            self.fx.addSubview_(rv)
            self.rows.append(rv)
        while len(self.rows) > n:
            self.rows.pop().removeFromSuperview()

        # 高度／寬度變動時固定左上角
        f = self.panel.frame()
        new_h = self._height(n)
        self.width = self._calc_width()
        if abs(f.size.height - new_h) > 0.5 or abs(f.size.width - self.width) > 0.5:
            top = f.origin.y + f.size.height
            self.panel.setFrame_display_(NSMakeRect(f.origin.x, top - new_h, self.width, new_h), True)

        for i, (rv, m) in enumerate(zip(self.rows, models)):
            y = new_h - PAD_Y - ROW_HEIGHT * (i + 1)
            rv.setFrame_(NSMakeRect(0, y, self.width, ROW_HEIGHT))
            rv.update(m, color_mode, i < n - 1, self.pal,
                      self.cfg.get("show_trend", True), self.cfg.get("show_change", True))
