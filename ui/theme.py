"""Design tokens for a lightweight, general-purpose image viewer.

Single source of truth for colour, typography, spacing and layout. Every
visual value used by ``gameview.py`` and ``ui/*`` comes from here.

Direction: dark neutral surfaces with one bright accent (RefLens Mint) used
for the canvas navigation controls, keyboard focus and active states. No cards,
badges, group labels or rules under text. Hierarchy comes from alignment and
whitespace, not decoration.

Colour tokens follow the RefLens brand palette:
Mint 500 is the accent, Ink 900/950 the neutral surfaces. Mint stays an accent
on dark ground only — its contrast on white is 1.82:1, so it is never used for
text on a light background.
"""
from typing import Dict, List, Tuple

RGBA = Tuple[int, int, int, int]

# -- surfaces: Ink 950 / 900 ------------------------------------------------
C_CANVAS: RGBA = (17, 18, 23, 255)
C_TOOLBAR: RGBA = (28, 30, 37, 255)
C_STATUS: RGBA = (28, 30, 37, 255)

# -- lines ------------------------------------------------------------------
C_BORDER: RGBA = (72, 77, 92, 255)
C_BORDER_SOFT: RGBA = (48, 52, 64, 255)

# -- text: Ink 50 / 200 / 400 ----------------------------------------------
C_TEXT: RGBA = (243, 243, 246, 255)
C_TEXT_2: RGBA = (208, 210, 219, 255)
C_DIM: RGBA = (132, 138, 163, 255)

# -- accent / semantics -----------------------------------------------------
# RefLens Mint (#01DB8E) — canvas navigation, focus and active states only,
# never a large background. Ink ground keeps its contrast high.
C_ACCENT: RGBA = (1, 219, 142, 255)
C_ACCENT_BRIGHT: RGBA = (133, 254, 211, 255)   # Mint 200
C_ACCENT_DIM: RGBA = (0, 106, 69, 255)         # Mint 800
C_OK: RGBA = (46, 212, 122, 255)               # success
C_WARN: RGBA = (232, 182, 76, 255)             # warning
C_ERROR: RGBA = (232, 99, 106, 255)            # error
C_TITLE_BTN_HOVER: RGBA = (255, 255, 255, 26)
C_TITLE_CLOSE_HOVER: RGBA = (229, 87, 87, 255)

# -- control states ---------------------------------------------------------
C_BTN: RGBA = (0, 0, 0, 0)
C_BTN_HOVER: RGBA = (255, 255, 255, 18)
C_BTN_ACTIVE: RGBA = (1, 219, 142, 40)
C_BTN_FOCUS: RGBA = (1, 219, 142, 26)
C_BTN_DISABLED: RGBA = (0, 0, 0, 0)
C_BTN_DISABLED_TEXT: RGBA = (96, 102, 120, 255)

# -- overlays ---------------------------------------------------------------
C_TOAST_BG: RGBA = (28, 30, 37, 248)   # Ink 900
C_TOOLTIP_BG: RGBA = (40, 44, 50, 248)

# -- thumbnail filmstrip ----------------------------------------------------
C_THUMB_BG: RGBA = (21, 23, 29, 255)
C_THUMB_ITEM: RGBA = (40, 44, 56, 255)
C_THUMB_ACTIVE: RGBA = (1, 219, 142, 42)
C_THUMB_BORDER: RGBA = (1, 219, 142, 255)
C_THUMB_TEXT: RGBA = (173, 177, 193, 255)

STATUS_COLORS: Dict[str, RGBA] = {
    "ok": C_OK, "warn": C_WARN, "error": C_ERROR, "info": C_TEXT_2,
}

# Neutral transparency checker, kept close to the dark canvas so transparent
# PNGs remain readable without a busy backdrop.
CHECKER_LIGHT: RGBA = (42, 46, 52, 255)
CHECKER_DARK: RGBA = (33, 36, 41, 255)

# -- typography -------------------------------------------------------------
# RefLens brand typeface: HarmonyOS Sans SC. Loaded from a bundled file at
# startup (see gameview._ensure_brand_font) so it works on machines that do
# not have it installed. Layout sizes below follow the brand scale: Caption
# 14 / Body S 15 / Body M 17 — small text is legible at 100% DPI on 1080p.
FONT_UI: List[str] = ["HarmonyOS Sans SC", "Microsoft YaHei", "Segoe UI", "Arial"]
FONT_MONO: List[str] = ["Cascadia Mono", "Consolas", "Menlo", "Arial"]
FS: Dict[str, int] = {
    "caption": 14,
    "small": 15,
    "body": 17,
    "title": 17,
    "value": 15,
    "toast": 15,
}
NAV_FONT_SIZE: int = 52

# -- spacing / geometry -----------------------------------------------------
SPACING: Dict[str, int] = {"xs": 4, "sm": 8, "md": 12, "lg": 18}
WIN_W: int = 1100
WIN_H: int = 720
MIN_W: int = 640
MIN_H: int = 420
# No toolbar: the canvas runs from the status bar to the top of the window.
TOOLBAR_H: int = 0
STATUS_H: int = 40
TOOLBAR_PAD_X: int = 12
BTN_H: int = 30
BTN_GAP: int = 6
BTN_GROUP_GAP: int = 14
# Bottom filmstrip. Hidden by default; toggled with the 缩略图 button / T.
THUMB_STRIP_H: int = 104
THUMB_ITEM_W: int = 100
THUMB_IMG_W: int = 84
THUMB_IMG_H: int = 60
NAV_W: int = 64
NAV_H: int = 84
NAV_MARGIN: int = 12
# Pointer must enter this edge band to reveal the matching arrow; the middle
# of the canvas stays clean so navigation never distracts from the image.
NAV_ZONE_W: int = 96
# Borderless window: a hover-revealed title strip replaces the OS title bar.
TITLE_H: int = 36
TITLE_BTN_W: int = 40
TITLE_FADE_IN: float = 6.0
TITLE_FADE_OUT: float = 3.5
MAX_DISPLAY_TEXTURE: int = 8192
TOOLTIP_DELAY: float = 0.45
TOAST_TTL: float = 2.4

# -- on-demand overlays -----------------------------------------------------
# Right-click context menu: one registry-driven panel, no persistent chrome.
MENU_W: int = 300
MENU_PAD: int = 16
MENU_ROW_H: int = 34
MENU_ROW_H_COMPACT: int = 27
MENU_SEP_H: int = 11
MENU_PATH_LINE_H: int = 22
MENU_RADIUS: int = 12
MENU_SHADOW_PAD: int = 18
MENU_ANCHOR_W: int = 36
MENU_HEADER_LABEL_H: int = 20
MENU_HEADER_TOP: int = 12
MENU_HEADER_GAP: int = 6
MENU_HEADER_BOTTOM: int = 8
C_MENU_BG: RGBA = (34, 37, 45, 252)
C_MENU_HEADER: RGBA = (26, 29, 36, 255)
C_MENU_HOVER: RGBA = (1, 219, 142, 26)
C_MENU_SHADOW: RGBA = (0, 0, 0, 165)
C_MENU_ANCHOR: RGBA = (1, 219, 142, 255)
# About panel: opened from the context menu, closed on click / Esc.
ABOUT_W: int = 540
ABOUT_H: int = 322
ABOUT_ROW_H: int = 29
ABOUT_TITLE_FS: int = 24
C_OVERLAY: RGBA = (12, 14, 17, 205)

PALETTE: Dict[str, RGBA] = {k: v for k, v in globals().items()
                            if k.startswith("C_") and isinstance(v, tuple)}

__all__ = [name for name in globals()
           if name.startswith(("C_", "FONT_", "FS", "SPACING", "CHECKER_",
                               "STATUS_COLORS", "WIN_", "MIN_", "TOOLBAR_",
                               "BTN_", "NAV_", "TITLE_", "STATUS_",
                               "THUMB_", "MAX_DISPLAY_", "TOOLTIP_", "TOAST_",
                               "MENU_", "ABOUT_",
                               "PALETTE", "RGBA"))]
