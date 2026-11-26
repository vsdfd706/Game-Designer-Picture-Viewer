"""Design tokens for a lightweight, general-purpose image viewer.

Single source of truth for colour, typography, spacing and layout. Every
visual value used by ``gameview.py`` and ``ui/*`` comes from here.

Direction: dark neutral surfaces with one bright accent (teal) used for the
canvas navigation controls, keyboard focus and active states. No cards,
badges, group labels or rules under text. Hierarchy comes from alignment and
whitespace, not decoration.
"""
from typing import Dict, List, Tuple

RGBA = Tuple[int, int, int, int]

# -- surfaces ---------------------------------------------------------------
C_CANVAS: RGBA = (22, 24, 28, 255)
C_TOOLBAR: RGBA = (30, 33, 38, 255)
C_STATUS: RGBA = (26, 29, 34, 255)

# -- lines ------------------------------------------------------------------
C_BORDER: RGBA = (62, 68, 76, 255)
C_BORDER_SOFT: RGBA = (44, 48, 54, 255)

# -- text -------------------------------------------------------------------
C_TEXT: RGBA = (234, 238, 242, 255)
C_TEXT_2: RGBA = (158, 166, 174, 255)
C_DIM: RGBA = (104, 112, 120, 255)

# -- accent / semantics -----------------------------------------------------
# Bright teal is the jump colour: it appears only on canvas navigation,
# keyboard focus and active states — never as a large background.
C_ACCENT: RGBA = (86, 207, 197, 255)
C_ACCENT_BRIGHT: RGBA = (132, 234, 226, 255)
C_ACCENT_DIM: RGBA = (34, 82, 79, 255)
C_OK: RGBA = (94, 202, 132, 255)
C_WARN: RGBA = (232, 178, 84, 255)
C_ERROR: RGBA = (242, 108, 108, 255)
C_TITLE_BTN_HOVER: RGBA = (255, 255, 255, 26)
C_TITLE_CLOSE_HOVER: RGBA = (229, 87, 87, 255)

# -- control states ---------------------------------------------------------
C_BTN: RGBA = (0, 0, 0, 0)
C_BTN_HOVER: RGBA = (255, 255, 255, 18)
C_BTN_ACTIVE: RGBA = (86, 207, 197, 40)
C_BTN_FOCUS: RGBA = (86, 207, 197, 26)
C_BTN_DISABLED: RGBA = (0, 0, 0, 0)
C_BTN_DISABLED_TEXT: RGBA = (88, 94, 101, 255)

# -- overlays ---------------------------------------------------------------
C_TOAST_BG: RGBA = (36, 40, 46, 244)
C_TOOLTIP_BG: RGBA = (40, 44, 50, 248)

# -- thumbnail filmstrip ----------------------------------------------------
C_THUMB_BG: RGBA = (25, 28, 33, 255)
C_THUMB_ITEM: RGBA = (38, 43, 49, 255)
C_THUMB_ACTIVE: RGBA = (86, 207, 197, 42)
C_THUMB_BORDER: RGBA = (86, 207, 197, 255)
C_THUMB_TEXT: RGBA = (150, 158, 166, 255)

STATUS_COLORS: Dict[str, RGBA] = {
    "ok": C_OK, "warn": C_WARN, "error": C_ERROR, "info": C_TEXT_2,
}

# Neutral transparency checker, kept close to the dark canvas so transparent
# PNGs remain readable without a busy backdrop.
CHECKER_LIGHT: RGBA = (42, 46, 52, 255)
CHECKER_DARK: RGBA = (33, 36, 41, 255)

# -- typography -------------------------------------------------------------
FONT_UI: List[str] = ["Microsoft YaHei", "Segoe UI", "Arial"]
FONT_MONO: List[str] = ["Cascadia Mono", "Consolas", "Menlo", "Arial"]
FS: Dict[str, int] = {
    "caption": 11,
    "small": 12,
    "body": 13,
    "title": 14,
    "value": 13,
    "toast": 12,
}
NAV_FONT_SIZE: int = 46

# -- spacing / geometry -----------------------------------------------------
SPACING: Dict[str, int] = {"xs": 4, "sm": 8, "md": 12, "lg": 18}
WIN_W: int = 1100
WIN_H: int = 720
MIN_W: int = 640
MIN_H: int = 420
# No toolbar: the canvas runs from the status bar to the top of the window.
TOOLBAR_H: int = 0
STATUS_H: int = 34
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

PALETTE: Dict[str, RGBA] = {k: v for k, v in globals().items()
                            if k.startswith("C_") and isinstance(v, tuple)}

__all__ = [name for name in globals()
           if name.startswith(("C_", "FONT_", "FS", "SPACING", "CHECKER_",
                               "STATUS_COLORS", "WIN_", "MIN_", "TOOLBAR_",
                               "BTN_", "NAV_", "TITLE_", "STATUS_",
                               "THUMB_", "MAX_DISPLAY_", "TOOLTIP_", "TOAST_",
                               "PALETTE", "RGBA"))]
