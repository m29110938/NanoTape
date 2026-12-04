"""單列卡片繪製（flipped 座標，y 向下）。"""
from __future__ import annotations

import objc
from AppKit import (
    NSAttributedString, NSBezierPath, NSColor, NSFont, NSFontAttributeName,
    NSForegroundColorAttributeName, NSMakeRect, NSMutableAttributedString, NSView,
)

from .. import metrics, theme

ROW_HEIGHT = 56.0
PAD_X = 14.0
LEFT_W = 150.0
MID_W = 92.0
GAP = 12.0
RIGHT_W = 78.0   # 漲跌徽章 + 高低點位置條


def row_width(show_trend: bool, show_change: bool) -> float:
    """依顯示欄位算出面板寬度：左欄必顯示，中／右欄可關。"""
    w = PAD_X * 2 + LEFT_W
    if show_trend:
        w += MID_W
    if show_change:
        w += RIGHT_W + (GAP if show_trend else 0)
    return w

NSFontWeightRegular = 0.0
NSFontWeightMedium = 0.23
NSFontWeightSemibold = 0.3


def _c(rgba):
    return NSColor.colorWithSRGBRed_green_blue_alpha_(*rgba)


def _font(size, weight=NSFontWeightRegular, mono=False):
    if mono:
        return NSFont.monospacedDigitSystemFontOfSize_weight_(size, weight)
    return NSFont.systemFontOfSize_weight_(size, weight)


def _text(s, font, rgba):
    return NSAttributedString.alloc().initWithString_attributes_(
        s, {NSFontAttributeName: font, NSForegroundColorAttributeName: _c(rgba)})


def fmt_price(v):
    if v is None:
        return "--"
    return f"{v:,.2f}" if v >= 1000 else f"{v:.2f}"


def fmt_pct(v):
    return "--" if v is None else f"{v:+.2f}%"


class RowView(NSView):
    def initWithFrame_(self, frame):
        self = objc.super(RowView, self).initWithFrame_(frame)
        if self is None:
            return None
        self.model = None
        self.color_mode = "asian"
        self.pal = theme.get_palette(None)
        self.show_separator = True
        self.show_trend = True
        self.show_change = True
        return self

    def isFlipped(self):
        return True

    def mouseDownCanMoveWindow(self):
        return True

    @objc.python_method
    def update(self, model, color_mode, show_separator, pal, show_trend=True, show_change=True):
        self.model, self.color_mode, self.show_separator, self.pal = model, color_mode, show_separator, pal
        self.show_trend, self.show_change = show_trend, show_change
        self.setNeedsDisplay_(True)

    def drawRect_(self, rect):
        m = self.model
        if m is None:
            return
        w = self.bounds().size.width
        mode = self.color_mode
        dir_rgba = theme.direction_color(m.change_pct, mode, self.pal)

        if self.show_separator:
            _c(self.pal.separator).setFill()
            NSBezierPath.fillRect_(NSMakeRect(PAD_X, ROW_HEIGHT - 0.5, w - PAD_X * 2, 0.5))

        # ---- 左欄：名稱 / 價格 / 副標題 ----
        x = PAD_X
        _text(m.name, _font(11.5, NSFontWeightMedium), self.pal.text_dim).drawAtPoint_((x, 5))
        price_rgba = self.pal.text_faint if m.stale else self.pal.text
        _text(fmt_price(m.price), _font(16, NSFontWeightSemibold, mono=True), price_rgba).drawAtPoint_((x, 18))
        self._subtitle(m).drawAtPoint_((x, 39))

        # ---- 中欄：走勢線 + 區間漲跌（可關） ----
        mx = PAD_X + LEFT_W
        if self.show_trend:
            spark_rgba = theme.direction_color(m.trend_pct, mode, self.pal)
            self._sparkline(m.spark, NSMakeRect(mx, 9, MID_W, 24), spark_rgba, baseline=m.trend_days == 1)
            _text(f"{m.trend_days}D {fmt_pct(m.trend_pct)}", _font(9.5, NSFontWeightMedium, mono=True),
                  spark_rgba if m.trend_pct is not None else self.pal.text_faint).drawAtPoint_((mx, 37))

        # ---- 右欄：漲跌徽章 + 今日高低點位置條（可關） ----
        if self.show_change:
            rx = mx + (MID_W + GAP if self.show_trend else 0)
            rw = w - PAD_X - rx
            self._badge(fmt_pct(m.change_pct), dir_rgba, rx, rw)
            self._range_bar(m.range_pos, dir_rgba, rx, rw)

    @objc.python_method
    def _subtitle(self, m):
        f = _font(10, NSFontWeightRegular, mono=True)
        s = NSMutableAttributedString.alloc().init()
        s.appendAttributedString_(_text(m.symbol, f, self.pal.text_dim))
        if m.has_benchmark:
            lev = "--x" if m.leverage is None else f"{m.leverage:.2f}x"
            s.appendAttributedString_(_text(f" · {lev}", f, self.pal.text_dim))
        if m.show_nav:
            if m.premium is None:
                s.appendAttributedString_(_text(" · 溢 --", f, self.pal.text_dim))
            else:
                label = "溢" if m.premium >= 0 else "折"
                rgba = self.pal.amber if abs(m.premium) > metrics.PREMIUM_ALERT_PCT else self.pal.text_dim
                s.appendAttributedString_(_text(" · ", f, self.pal.text_dim))
                s.appendAttributedString_(_text(f"{label} {m.premium:+.2f}%", f, rgba))
        return s

    @objc.python_method
    def _sparkline(self, series, r, rgba, baseline=False):
        if len(series) < 2:
            _c(self.pal.track).setFill()
            NSBezierPath.fillRect_(NSMakeRect(r.origin.x, r.origin.y + r.size.height / 2, r.size.width, 1))
            return
        lo, hi = min(series), max(series)
        span = (hi - lo) or 1.0
        n = len(series)
        pts = [(r.origin.x + r.size.width * i / (n - 1),
                r.origin.y + r.size.height * (1 - (v - lo) / span)) for i, v in enumerate(series)]

        fill = NSBezierPath.bezierPath()
        fill.moveToPoint_((pts[0][0], r.origin.y + r.size.height))
        for p in pts:
            fill.lineToPoint_(p)
        fill.lineToPoint_((pts[-1][0], r.origin.y + r.size.height))
        fill.closePath()
        _c((*rgba[:3], 0.12)).setFill()
        fill.fill()

        if baseline:  # 當日走勢：昨收參考虛線
            by = pts[0][1]
            dash = NSBezierPath.bezierPath()
            dash.moveToPoint_((r.origin.x, by))
            dash.lineToPoint_((r.origin.x + r.size.width, by))
            dash.setLineWidth_(0.75)
            dash.setLineDash_count_phase_([2.0, 2.0], 2, 0.0)
            _c(self.pal.text_faint).setStroke()
            dash.stroke()

        line = NSBezierPath.bezierPath()
        line.moveToPoint_(pts[0])
        for p in pts[1:]:
            line.lineToPoint_(p)
        line.setLineWidth_(1.5)
        line.setLineJoinStyle_(1)
        line.setLineCapStyle_(1)
        _c(rgba).setStroke()
        line.stroke()

        ex, ey = pts[-1]
        _c(rgba).setFill()
        NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(ex - 2, ey - 2, 4, 4)).fill()

    @objc.python_method
    def _badge(self, label, rgba, rx, rw):
        t = _text(label, _font(11.5, NSFontWeightSemibold, mono=True), rgba)
        size = t.size()
        bw, bh = size.width + 16, 20.0
        bx = rx + rw - bw
        path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(bx, 8, bw, bh), bh / 2, bh / 2)
        _c((*rgba[:3], 0.20)).setFill()
        path.fill()
        t.drawAtPoint_((bx + 8, 8 + (bh - size.height) / 2))

    @objc.python_method
    def _range_bar(self, pos, rgba, rx, rw):
        y, h = 39.0, 3.0
        _c(self.pal.track).setFill()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(rx, y, rw, h), 1.5, 1.5).fill()
        if pos is None:
            return
        cx, cy, rad = rx + rw * pos, y + h / 2, 3.5
        _c(rgba).setFill()
        NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(cx - rad, cy - rad, rad * 2, rad * 2)).fill()
