"""產生 NanoTape 的 App icon（向量繪製 → 各尺寸 PNG → .icns）。

用法：.venv/bin/python tools/make_icon.py <輸出資料夾>
產出：<輸出資料夾>/AppIcon.icns、AppIcon-1024.png
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile

from AppKit import (
    NSAffineTransform, NSBezierPath, NSBitmapImageFileTypePNG, NSBitmapImageRep,
    NSCalibratedRGBColorSpace, NSColor, NSGradient, NSGraphicsContext, NSMakeRect,
    NSShadow,
)

RED = (1.0, 0.33, 0.31)
# 走勢點（0~1），整體向上、帶一點起伏
SERIES = (0.10, 0.30, 0.20, 0.42, 0.33, 0.58, 0.50, 0.92)


def _c(r, g, b, a=1.0):
    return NSColor.colorWithSRGBRed_green_blue_alpha_(r, g, b, a)


def draw(size: int) -> NSBitmapImageRep:
    rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, size, size, 8, 4, True, False, NSCalibratedRGBColorSpace, 0, 0)
    ctx = NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.setCurrentContext_(ctx)
    ctx.setShouldAntialias_(True)
    t = NSAffineTransform.transform()
    t.scaleBy_(size / 1024.0)
    t.concat()

    # ---- 底板：macOS 圓角方形 + 陰影 + 深色漸層 ----
    body_rect = NSMakeRect(100, 100, 824, 824)
    body = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(body_rect, 185, 185)
    NSGraphicsContext.saveGraphicsState()
    sh = NSShadow.alloc().init()
    sh.setShadowOffset_((0, -12))
    sh.setShadowBlurRadius_(28)
    sh.setShadowColor_(_c(0, 0, 0, 0.35))
    sh.set()
    _c(0.08, 0.09, 0.11).setFill()
    body.fill()
    NSGraphicsContext.restoreGraphicsState()

    NSGradient.alloc().initWithStartingColor_endingColor_(
        _c(0.17, 0.19, 0.24), _c(0.05, 0.06, 0.08)).drawInBezierPath_angle_(body, -90)

    NSGraphicsContext.saveGraphicsState()
    body.addClip()
    # 毛玻璃感：上半部淡淡的反光
    gloss = NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(-120, 600, 1264, 700))
    NSGradient.alloc().initWithStartingColor_endingColor_(
        _c(1, 1, 1, 0.10), _c(1, 1, 1, 0.0)).drawInBezierPath_angle_(gloss, -90)

    # ---- 左上：名稱／價格條（呼應面板的一列卡片） ----
    _c(1, 1, 1, 0.38).setFill()
    NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(210, 772, 230, 34), 17, 17).fill()
    _c(1, 1, 1, 0.92).setFill()
    NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(210, 690, 330, 58), 29, 29).fill()

    # ---- 走勢線 ----
    x0, x1, y0, y1 = 210.0, 780.0, 270.0, 620.0
    n = len(SERIES)
    pts = [(x0 + (x1 - x0) * i / (n - 1), y0 + (y1 - y0) * v) for i, v in enumerate(SERIES)]

    # 昨收參考虛線
    base_y = pts[0][1]
    dash = NSBezierPath.bezierPath()
    dash.moveToPoint_((190, base_y))
    dash.lineToPoint_((834, base_y))
    dash.setLineWidth_(9)
    dash.setLineCapStyle_(1)
    dash.setLineDash_count_phase_([1.0, 30.0], 2, 0.0)
    _c(1, 1, 1, 0.28).setStroke()
    dash.stroke()

    # 線下漸層填色
    fill = NSBezierPath.bezierPath()
    fill.moveToPoint_((pts[0][0], 150))
    for p in pts:
        fill.lineToPoint_(p)
    fill.lineToPoint_((pts[-1][0], 150))
    fill.closePath()
    NSGradient.alloc().initWithStartingColor_endingColor_(
        _c(*RED, 0.42), _c(*RED, 0.0)).drawInBezierPath_angle_(fill, -90)

    line = NSBezierPath.bezierPath()
    line.moveToPoint_(pts[0])
    for p in pts[1:]:
        line.lineToPoint_(p)
    line.setLineWidth_(38)
    line.setLineJoinStyle_(1)
    line.setLineCapStyle_(1)
    _c(*RED).setStroke()
    line.stroke()

    # 尾端現價圓點（光暈 + 實心 + 白心）
    ex, ey = pts[-1]
    for r, a in ((82, 0.18), (58, 0.30)):
        _c(*RED, a).setFill()
        NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(ex - r, ey - r, r * 2, r * 2)).fill()
    _c(*RED).setFill()
    NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(ex - 40, ey - 40, 80, 80)).fill()
    _c(1, 1, 1, 0.95).setFill()
    NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(ex - 17, ey - 17, 34, 34)).fill()
    NSGraphicsContext.restoreGraphicsState()

    # 底板內緣細亮邊
    inner = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(102, 102, 820, 820), 183, 183)
    inner.setLineWidth_(4)
    _c(1, 1, 1, 0.10).setStroke()
    inner.stroke()

    NSGraphicsContext.restoreGraphicsState()
    return rep


def _save(rep, path):
    rep.representationUsingType_properties_(NSBitmapImageFileTypePNG, None).writeToFile_atomically_(path, True)


def main(out_dir: str) -> str:
    os.makedirs(out_dir, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        iconset = os.path.join(tmp, "AppIcon.iconset")
        os.makedirs(iconset)
        for base in (16, 32, 128, 256, 512):
            _save(draw(base), os.path.join(iconset, f"icon_{base}x{base}.png"))
            _save(draw(base * 2), os.path.join(iconset, f"icon_{base}x{base}@2x.png"))
        icns = os.path.join(out_dir, "AppIcon.icns")
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", icns], check=True)
    _save(draw(1024), os.path.join(out_dir, "AppIcon-1024.png"))
    return icns


if __name__ == "__main__":
    print(main(sys.argv[1] if len(sys.argv) > 1 else "build"))
