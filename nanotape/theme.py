"""主題配色（淺色／深色／淺色毛玻璃／深色毛玻璃）與漲跌色（asian 紅漲綠跌 / western 綠漲紅跌）。

顏色皆為 sRGB RGBA tuple，由 UI 層轉 NSColor。
"""
from __future__ import annotations

from dataclasses import dataclass

NSVisualEffectMaterialPopover = 6
NSVisualEffectMaterialHUDWindow = 13


@dataclass(frozen=True)
class Palette:
    key: str
    label: str
    dark: bool                 # 決定 NSAppearance（DarkAqua / Aqua）
    glass: bool                # True：保留毛玻璃；False：實色底
    material: int              # NSVisualEffectView material
    base: tuple                # 底色 RGB；glass 時 alpha 取 config 的 background_tint，實色時 alpha=1
    text: tuple
    text_dim: tuple
    text_faint: tuple
    separator: tuple
    track: tuple
    red: tuple
    green: tuple
    flat: tuple
    amber: tuple


_DARK_INK = dict(
    text=(1.0, 1.0, 1.0, 0.92), text_dim=(1.0, 1.0, 1.0, 0.55), text_faint=(1.0, 1.0, 1.0, 0.30),
    separator=(1.0, 1.0, 1.0, 0.08), track=(1.0, 1.0, 1.0, 0.16),
    red=(1.00, 0.33, 0.31, 1.0), green=(0.20, 0.84, 0.45, 1.0),
    flat=(0.62, 0.62, 0.66, 1.0), amber=(1.00, 0.72, 0.16, 1.0),
)
_LIGHT_INK = dict(
    text=(0.0, 0.0, 0.0, 0.88), text_dim=(0.0, 0.0, 0.0, 0.55), text_faint=(0.0, 0.0, 0.0, 0.30),
    separator=(0.0, 0.0, 0.0, 0.08), track=(0.0, 0.0, 0.0, 0.12),
    red=(0.86, 0.15, 0.15, 1.0), green=(0.05, 0.58, 0.28, 1.0),
    flat=(0.45, 0.45, 0.50, 1.0), amber=(0.80, 0.47, 0.00, 1.0),
)

THEMES: dict[str, Palette] = {
    "light": Palette("light", "淺色", False, False, NSVisualEffectMaterialPopover,
                     (0.965, 0.965, 0.972), **_LIGHT_INK),
    "dark": Palette("dark", "深色", True, False, NSVisualEffectMaterialHUDWindow,
                    (0.110, 0.110, 0.122), **_DARK_INK),
    "light_glass": Palette("light_glass", "淺色毛玻璃", False, True, NSVisualEffectMaterialPopover,
                           (1.0, 1.0, 1.0), **_LIGHT_INK),
    "dark_glass": Palette("dark_glass", "深色毛玻璃", True, True, NSVisualEffectMaterialHUDWindow,
                          (0.06, 0.06, 0.08), **_DARK_INK),
}
THEME_ORDER = ("light", "dark", "light_glass", "dark_glass")
DEFAULT_THEME = "dark_glass"


def get_palette(key: str | None) -> Palette:
    return THEMES.get(key or DEFAULT_THEME, THEMES[DEFAULT_THEME])


def direction_color(value: float | None, mode: str, pal: Palette):
    if value is None or abs(value) < 1e-9:
        return pal.flat
    up = value > 0
    if mode == "western":
        return pal.green if up else pal.red
    return pal.red if up else pal.green
