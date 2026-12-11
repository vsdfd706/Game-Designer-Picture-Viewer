"""RefLens — 轻量的通用图片浏览工具。

界面保持已调好的极简布局：无工具栏、无边框、顶边悬停控制条、边缘翻页箭头、
图片无边框。打开 / 缩放 / 旋转 / 全屏 / 缩略图均为按需操作，不增加常驻控件。

Python : 3.10+
依赖   : Pillow, pyglet 2.x
"""
import sys, os, time, threading, ctypes, queue, subprocess
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageChops
except ImportError:
    print("需要 Pillow：pip install Pillow")
    sys.exit(1)

try:
    from PIL import ImageGrab
except ImportError:
    ImageGrab = None

import pyglet
from pyglet.window import key, mouse
from pyglet.graphics import Batch, Group
from pyglet.shapes import Rectangle, Line
from pyglet.gl import (
    glClearColor, glEnable, glDisable, glBlendFunc, glScissor,
    glBindTexture, glTexParameteri, glTexParameterf, glGenerateMipmap,
    glGetIntegerv, glGetFloatv, glGetString,
    GL_SCISSOR_TEST, GL_TEXTURE_2D,
    GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T,
    GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_CLAMP_TO_EDGE,
    GL_LINEAR, GL_NEAREST, GL_LINEAR_MIPMAP_LINEAR,
    GL_MAX_TEXTURE_SIZE, GL_EXTENSIONS,
    GL_BLEND, GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA,
)

if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

from ui import theme as T
from ui.theme import *                      # colours, fonts, layout tokens
from ui.widgets import Button as Btn, Toast, Tooltip


def _ensure_brand_font():
    """Register HarmonyOS Sans SC with pyglet so UI text matches the brand.

    If the font is already installed system-wide, pyglet sees it directly.
    Otherwise load the bundled TTF (works from both source and onefile exe,
    where PyInstaller unpacks data to sys._MEIPASS).
    """
    if pyglet.font.have_font("HarmonyOS Sans SC"):
        return
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for rel in ("assets/fonts/HarmonyOS_Sans_SC_Regular.ttf",
                "assets/fonts/HarmonyOS_Sans_SC_Bold.ttf"):
        path = os.path.join(base, rel)
        if os.path.isfile(path):
            try:
                pyglet.font.add_file(path)
            except Exception as exc:
                print("字体加载失败:", rel, exc)
    # If it is still unavailable, FONT_UI falls through to Microsoft YaHei.


_ensure_brand_font()

ANISO_EXT_MAX = 0x84FF
ANISO_EXT = 0x84FE

# Formats that Pillow registers but that are not still images are excluded.
NON_IMAGE_FORMATS = {"PDF", "EPS", "PS"}

# Ctrl+V pasted screenshots are saved next to the app so they survive a restart.
# Set False to keep them in memory only (status bar will show "剪贴板" as source).
PASTE_AUTOSAVE = True
PASTE_DIR_NAME = "Pastes"

APP_VERSION = "1.2.0"


# ---------------------------------------------------------------------------
# Right-click menu registry — THE extension point.
#
# Adding a feature = adding one dict below. Layout, hit-testing, separators,
# hints and dispatch are all derived from this list; no drawing or event code
# needs to change. Fields:
#   label  : str, or callable(ctx) -> str for labels that change with state
#   group  : consecutive entries with a different group get a separator
#   hint   : short right-aligned text (shortcut, version, ...)
#   when   : callable(ctx) -> bool; False shows the entry greyed out
#   run    : callable(window) -> None, invoked on click
# ctx = {"path", "has_img", "real_file", "thumbs", "fullscreen"}
# ---------------------------------------------------------------------------
CONTEXT_MENU = [
    {"label": "打开图片…", "group": "文件", "hint": "Ctrl+O",
     "run": lambda w: w._open_dialog()},
    {"label": "粘贴截图", "group": "文件", "hint": "Ctrl+V",
     "run": lambda w: w._paste()},
    {"label": "另存为…", "group": "文件", "hint": "Ctrl+S",
     "when": lambda c: c["has_img"],
     "run": lambda w: w._save_as()},

    {"label": "复制文件路径", "group": "路径",
     "when": lambda c: bool(c["path"]),
     "run": lambda w: _menu_copy_path(w)},
    {"label": "在文件夹中显示", "group": "路径",
     "when": lambda c: c["real_file"],
     "run": lambda w: _menu_reveal(w)},

    {"label": "适应窗口", "group": "视图", "hint": "F",
     "when": lambda c: c["has_img"],
     "run": lambda w: w._fit()},
    {"label": "原始大小", "group": "视图", "hint": "1",
     "when": lambda c: c["has_img"],
     "run": lambda w: w._zoom1()},
    {"label": "旋转 90°", "group": "视图", "hint": "R",
     "when": lambda c: c["has_img"],
     "run": lambda w: w._rotate()},
    {"label": lambda c: "隐藏缩略图" if c["thumbs"] else "缩略图列表",
     "group": "视图", "hint": "T",
     "run": lambda w: w._toggle_thumbs()},
    {"label": lambda c: "退出全屏" if c["fullscreen"] else "全屏查看",
     "group": "视图", "hint": "F11",
     "run": lambda w: w._toggle_fullscreen()},

    {"label": "关于 RefLens", "group": "关于", "hint": "v" + APP_VERSION,
     "run": lambda w: w._show_about()},
]


def _menu_copy_path(window):
    ok = copy_text(window._menu_path)
    window.toast.show("已复制文件路径" if ok else "复制失败",
                      "ok" if ok else "error")


def _menu_reveal(window):
    ok = reveal_in_explorer(window._menu_path)
    window.toast.show("已打开所在文件夹" if ok else "打开失败",
                      "ok" if ok else "error")


def _menu_panel_image(w, h, header_h):
    """Rounded RefLens context panel with a soft drop shadow.

    The returned RGBA image carries shadow margins, so the sprite is drawn at
    (x - MENU_SHADOW_PAD, y - MENU_SHADOW_PAD). Header band, top Mint anchor
    and border are baked in and clipped to the rounded outline: one texture
    instead of stacking rectangles that would square off the corners.
    """
    pad = MENU_SHADOW_PAD
    W, H = int(w + pad * 2), int(h + pad * 2)
    box = [pad, pad, pad + w, pad + h]
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    # Shadow sits a few pixels lower, blurred for a soft lift off the canvas.
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle(
        [box[0], box[1] + 4, box[2], box[3] + 4],
        radius=MENU_RADIUS, fill=C_MENU_SHADOW)
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(9)))

    panel = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(panel)
    d.rounded_rectangle(box, radius=MENU_RADIUS, fill=C_MENU_BG)
    if header_h:
        # PIL y grows downward, so the header is the TOP of the panel.
        d.rectangle([box[0], box[1], box[2], box[1] + header_h],
                    fill=C_MENU_HEADER)
    # One anchor: a short Mint rule on the top edge.
    d.rectangle([box[0] + MENU_PAD, box[1] + 1,
                 box[0] + MENU_PAD + MENU_ANCHOR_W, box[1] + 3],
                fill=C_MENU_ANCHOR)
    d.rounded_rectangle(box, radius=MENU_RADIUS,
                        outline=C_BORDER_SOFT, width=1)
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=MENU_RADIUS, fill=255)
    panel.putalpha(ImageChops.multiply(panel.getchannel("A"), mask))
    canvas.alpha_composite(panel)
    return canvas


def _supported_extensions():
    """Every extension Pillow can decode, plus common aliases it does not list."""
    exts = set()
    try:
        registered = Image.registered_extensions()
    except Exception:
        registered = {}
    for ext, fmt in registered.items():
        if ext and ext.startswith(".") and fmt not in NON_IMAGE_FORMATS:
            exts.add(ext.lower())
    if not exts:
        exts.update({".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp",
                     ".tif", ".tiff", ".ico", ".tga", ".dds", ".psd"})
    exts.update({".jfif", ".jpe", ".pjpeg", ".pjp", ".j2k", ".j2c",
                 ".apng", ".heic", ".heif", ".avif", ".jxl"})
    return exts


SUPPORTED_EXTS = _supported_extensions()


def _make_filter():
    patterns = ";".join("*" + e for e in sorted(SUPPORTED_EXTS))
    return "支持的图片\0" + patterns + "\0所有文件\0*.*\0\0"


IMAGE_FILTER = _make_filter()

SAVE_FILTER = ("PNG 图片\0*.png\0"
               "JPEG 图片\0*.jpg;*.jpeg\0"
               "BMP 图片\0*.bmp\0"
               "WebP 图片\0*.webp\0"
               "GIF 图片\0*.gif\0"
               "所有文件\0*.*\0\0")

MAGIC = (
    (b"\x89PNG\r\n\x1a\n", "PNG"),
    (b"\xff\xd8\xff", "JPEG"),
    (b"GIF87a", "GIF"), (b"GIF89a", "GIF"),
    (b"BM", "BMP"),
    (b"II*\x00", "TIFF"), (b"MM\x00*", "TIFF"),
    (b"\x00\x00\x01\x00", "ICO"),
    (b"8BPS", "PSD"),
)
EXT_FORMAT = {
    ".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".jfif": "JPEG",
    ".jpe": "JPEG", ".pjpeg": "JPEG", ".gif": "GIF", ".bmp": "BMP",
    ".tif": "TIFF", ".tiff": "TIFF", ".ico": "ICO", ".psd": "PSD",
    ".webp": "WEBP",
}
NEEDS_PLUGIN = {".heic", ".heif", ".avif", ".jxl"}


def build_file_list(folder):
    try:
        items = [e.path for e in os.scandir(folder)
                 if e.is_file() and Path(e.name).suffix.lower() in SUPPORTED_EXTS]
        return sorted(items, key=lambda p: os.path.basename(p).lower())
    except Exception:
        return []


def sniff_format(path):
    try:
        with open(path, "rb") as f:
            head = f.read(32)
    except Exception:
        return ""
    for sig, fmt in MAGIC:
        if head.startswith(sig):
            return fmt
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WebP"
    return ""


def describe_error(path, exc):
    """Return (title, detail, hint) with actionable information."""
    path = str(path)
    name = os.path.basename(path)
    ext = Path(path).suffix.lower()
    sniff = sniff_format(path)

    if not os.path.isfile(path):
        return ("无法打开图片", f"找不到文件：{name}", "请确认文件仍然存在")
    if ext in NEEDS_PLUGIN:
        return ("无法识别的格式", f"{ext.upper()} 需要额外的解码插件",
                "请安装对应插件后重试，例如 pillow-heif / pillow-avif")
    if sniff and ext in EXT_FORMAT and EXT_FORMAT[ext] != sniff:
        return ("扩展名与内容不符", f"{name} 的内容看起来是 {sniff} 图片",
                f"把扩展名改为 .{sniff.lower()} 后重试即可打开")
    if sniff and ext not in SUPPORTED_EXTS:
        return ("扩展名不受支持", f"{ext or '(无扩展名)'} 不在支持列表中，但内容是 {sniff}",
                f"把扩展名改为 .{sniff.lower()} 后重试即可打开")
    if ext not in SUPPORTED_EXTS:
        return ("不支持的格式", f"{ext or '(无扩展名)'} 不是可识别的图片格式",
                "常见支持：PNG / JPG / GIF / BMP / WebP / TIFF / TGA / ICO / PSD")
    hint = str(exc)[:140]
    low = hint.lower()
    if "cannot identify image file" in low:
        hint = "文件内容不是有效的图片数据，请确认文件完整"
    elif "truncated" in low or "unexpected end" in low:
        hint = "文件不完整，可能在传输中中断，请重新获取"
    elif "decompression bomb" in low:
        hint = "图片尺寸异常过大，已拒绝解码"
    return ("图片解码失败",
            f"{name} 可能已损坏或不是有效的 {ext.upper().lstrip('.')} 图片",
            hint)


# ---------------------------------------------------------------------------
# Native Windows pickers. The bundled Python has no tkinter, so Win32 common
# dialogs are used instead. Other platforms fall back to tkinter.
# ---------------------------------------------------------------------------
class OPENFILENAMEW(ctypes.Structure):
    _fields_ = [
        ("lStructSize", ctypes.wintypes.DWORD),
        ("hwndOwner", ctypes.wintypes.HWND),
        ("hInstance", ctypes.wintypes.HINSTANCE),
        ("lpstrFilter", ctypes.wintypes.LPCWSTR),
        ("lpstrCustomFilter", ctypes.wintypes.LPWSTR),
        ("nMaxCustFilter", ctypes.wintypes.DWORD),
        ("nFilterIndex", ctypes.wintypes.DWORD),
        ("lpstrFile", ctypes.wintypes.LPWSTR),
        ("nMaxFile", ctypes.wintypes.DWORD),
        ("lpstrFileTitle", ctypes.wintypes.LPWSTR),
        ("nMaxFileTitle", ctypes.wintypes.DWORD),
        ("lpstrInitialDir", ctypes.wintypes.LPCWSTR),
        ("lpstrTitle", ctypes.wintypes.LPCWSTR),
        ("Flags", ctypes.wintypes.DWORD),
        ("nFileOffset", ctypes.wintypes.WORD),
        ("nFileExtension", ctypes.wintypes.WORD),
        ("lpstrDefExt", ctypes.wintypes.LPCWSTR),
        ("lCustData", ctypes.wintypes.LPARAM),
        ("lpfnHook", ctypes.c_void_p),
        ("lpTemplateName", ctypes.wintypes.LPCWSTR),
        ("pvReserved", ctypes.c_void_p),
        ("dwReserved", ctypes.wintypes.DWORD),
        ("FlagsEx", ctypes.wintypes.DWORD),
    ]


def _common_file_dialog(save, default_name=""):
    from ctypes import wintypes

    flags = 0x00000008 | 0x00001000 | 0x00000800 | 0x00000004
    if save:
        flags |= 0x00000002          # OFN_OVERWRITEPROMPT
    file_buf = ctypes.create_unicode_buffer(default_name or "", 32768)
    filter_buf = ctypes.create_unicode_buffer(SAVE_FILTER if save else IMAGE_FILTER)
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.lpstrFilter = ctypes.cast(filter_buf, wintypes.LPCWSTR)
    ofn.lpstrFile = ctypes.cast(file_buf, wintypes.LPWSTR)
    ofn.nMaxFile = len(file_buf)
    ofn.Flags = flags
    ofn.lpstrTitle = "另存为图片" if save else "打开图片"
    if save:
        ofn.lpstrDefExt = "png"
    api = (ctypes.windll.comdlg32.GetSaveFileNameW if save
           else ctypes.windll.comdlg32.GetOpenFileNameW)
    api.argtypes = [ctypes.POINTER(OPENFILENAMEW)]
    api.restype = wintypes.BOOL
    if not api(ctypes.byref(ofn)):
        return ""
    return file_buf.value


def win_pick_file():
    return _common_file_dialog(False)


def win_save_file(default_name=""):
    from ctypes import wintypes
    return _common_file_dialog(True, default_name)


def win_pick_folder():
    from ctypes import wintypes

    class BROWSEINFOW(ctypes.Structure):
        _fields_ = [
            ("hwndOwner", wintypes.HWND),
            ("pidlRoot", ctypes.c_void_p),
            ("pszDisplayName", wintypes.LPWSTR),
            ("lpszTitle", wintypes.LPCWSTR),
            ("ulFlags", wintypes.UINT),
            ("lpfn", ctypes.c_void_p),
            ("lParam", wintypes.LPARAM),
            ("iImage", ctypes.c_int),
        ]

    display_buf = ctypes.create_unicode_buffer(260)
    path_buf = ctypes.create_unicode_buffer(32768)
    title_buf = ctypes.create_unicode_buffer("选择图片文件夹")
    bi = BROWSEINFOW()
    bi.pszDisplayName = ctypes.cast(display_buf, wintypes.LPWSTR)
    bi.lpszTitle = ctypes.cast(title_buf, wintypes.LPCWSTR)
    bi.ulFlags = 0x00000001 | 0x00000040 | 0x00000010

    browse = ctypes.windll.shell32.SHBrowseForFolderW
    browse.argtypes = [ctypes.POINTER(BROWSEINFOW)]
    browse.restype = ctypes.c_void_p
    pidl = browse(ctypes.byref(bi))
    if not pidl:
        return ""

    path = ""
    get_path = ctypes.windll.shell32.SHGetPathFromIDListW
    get_path.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    get_path.restype = wintypes.BOOL
    if get_path(pidl, path_buf):
        path = path_buf.value
    free = ctypes.windll.ole32.CoTaskMemFree
    free.argtypes = [ctypes.c_void_p]
    free(pidl)
    return path


def pick_image_file():
    if sys.platform == "win32":
        return win_pick_file()
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    path = filedialog.askopenfilename(
        filetypes=[("图片", "*" + " *".join(sorted(SUPPORTED_EXTS))), ("所有", "*.*")])
    root.destroy()
    return path


def save_image_to(img, path):
    """Save a PIL image, picking the encoder from the extension the user typed."""
    fmt = EXT_FORMAT.get(Path(path).suffix.lower(), "PNG")
    out = img
    if fmt == "JPEG" and out.mode in ("RGBA", "LA", "P"):
        bg = Image.new("RGB", out.size, (255, 255, 255))
        rgba = out.convert("RGBA")
        bg.paste(rgba, mask=rgba.getchannel("A"))
        out = bg
    elif out.mode not in ("RGB", "RGBA", "L", "LA"):
        out = out.convert("RGBA")
    out.save(path, fmt)
    return fmt


def pick_save_file(default_name=""):
    if sys.platform == "win32":
        return win_save_file(default_name)
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    path = filedialog.asksaveasfilename(
        initialfile=default_name or "截图.png",
        filetypes=[("PNG 图片", "*.png"), ("JPEG 图片", "*.jpg"),
                   ("BMP 图片", "*.bmp"), ("WebP 图片", "*.webp"),
                   ("所有文件", "*.*")])
    root.destroy()
    return path


def pick_image_folder():
    if sys.platform == "win32":
        return win_pick_folder()
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    folder = filedialog.askdirectory()
    root.destroy()
    return folder


def copy_text(text):
    """Copy text to the system clipboard via Win32 API with short retries."""
    text = str(text)
    if sys.platform != "win32":
        return False
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002
    from ctypes import wintypes
    u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
    # Explicit signatures are required on 64-bit Python: without them the
    # HWND/HANDLE args get truncated and OpenClipboard silently fails.
    u32.OpenClipboard.argtypes = [wintypes.HWND]
    u32.OpenClipboard.restype = wintypes.BOOL
    u32.EmptyClipboard.argtypes = []
    u32.EmptyClipboard.restype = wintypes.BOOL
    u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    u32.SetClipboardData.restype = wintypes.HANDLE
    u32.CloseClipboard.argtypes = []
    u32.CloseClipboard.restype = wintypes.BOOL
    k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k32.GlobalAlloc.restype = wintypes.HGLOBAL
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalLock.restype = wintypes.LPVOID
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalUnlock.restype = wintypes.BOOL
    for _ in range(10):
        try:
            if not u32.OpenClipboard(0):
                time.sleep(0.02)
                continue
            try:
                u32.EmptyClipboard()
                data = ctypes.create_unicode_buffer(text)
                h = k32.GlobalAlloc(GMEM_MOVEABLE, ctypes.sizeof(data))
                ptr = k32.GlobalLock(h)
                ctypes.memmove(ptr, data, ctypes.sizeof(data))
                k32.GlobalUnlock(h)
                if not u32.SetClipboardData(CF_UNICODETEXT, h):
                    k32.GlobalFree(h)
                    continue
            finally:
                u32.CloseClipboard()
            return True
        except Exception:
            time.sleep(0.02)
    return False


def reveal_in_explorer(path):
    """Open File Explorer with the file selected (falls back to its folder)."""
    path = os.path.abspath(path)
    if not os.path.exists(path):
        return False
    try:
        if sys.platform == "win32":
            # /select, highlights the file; explorer may return non-zero even
            # on success, so don't rely on the return code.
            subprocess.Popen(["explorer", "/select,", path])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
        return True
    except Exception:
        return False


def make_checker_canvas(cw, ch, c1, c2, square=16):
    img = Image.new("RGBA", (cw, ch))
    d = ImageDraw.Draw(img)
    for y in range(0, ch, square):
        y2 = min(y + square, ch)
        for x in range(0, cw, square):
            x2 = min(x + square, cw)
            fill = c1 if ((x // square + y // square) % 2 == 0) else c2
            d.rectangle([x, y, x2 - 1, y2 - 1], fill=fill)
    data = pyglet.image.ImageData(cw, ch, "RGBA", img.tobytes(), pitch=-ch * 4)
    tex = data.get_texture()
    glBindTexture(GL_TEXTURE_2D, tex.id)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
    return tex


def gl_max_texture_size():
    buf = (ctypes.c_int * 1)()
    try:
        glGetIntegerv(GL_MAX_TEXTURE_SIZE, buf)
        return max(1024, int(buf[0]))
    except Exception:
        return 4096


def gl_anisotropy_limit():
    try:
        ext = glGetString(GL_EXTENSIONS)
        if ext:
            text = ctypes.string_at(ext).decode("ascii", "ignore")
            if "GL_EXT_texture_filter_anisotropic" not in text:
                return 1.0
        val = ctypes.c_float()
        glGetFloatv(ANISO_EXT_MAX, ctypes.byref(val))
        return min(8.0, max(1.0, float(val.value)))
    except Exception:
        return 1.0


class ShapeLayer:
    """Reusable batched rectangles and lines."""

    def __init__(self):
        self.batch = Batch()
        self.bg_group = Group(1)
        self.fg_group = Group(5)
        self._rects = {}
        self._lines = {}

    def rect(self, name, x, y, w, h, color, foreground=False):
        sh = self._rects.get(name)
        group = self.fg_group if foreground else self.bg_group
        if sh is None:
            sh = Rectangle(x, y, w, h, color=color,
                           batch=self.batch, group=group)
            self._rects[name] = sh
        else:
            if sh.x != x:
                sh.x = x
            if sh.y != y:
                sh.y = y
            if sh.width != w:
                sh.width = w
            if sh.height != h:
                sh.height = h
            if sh.color != color:
                sh.color = color
            if sh.group is not group:
                sh.group = group
            sh.visible = True
        return sh

    def line(self, name, x, y, x2, y2, color, visible=True, foreground=True):
        sh = self._lines.get(name)
        group = self.fg_group if foreground else self.bg_group
        if sh is None:
            sh = Line(x, y, x2, y2, color=color,
                      batch=self.batch, group=group)
            self._lines[name] = sh
        else:
            if (sh.x, sh.y, sh.x2, sh.y2) != (x, y, x2, y2):
                sh.x, sh.y, sh.x2, sh.y2 = x, y, x2, y2
            if sh.color != color:
                sh.color = color
            if sh.group is not group:
                sh.group = group
            sh.visible = visible
        return sh

    def hide_prefix(self, prefix):
        for group in (self._lines, self._rects):
            for name, sh in group.items():
                if name.startswith(prefix):
                    sh.visible = False

    def draw(self):
        self.batch.draw()


class TextLayer:
    """Named, reused pyglet labels in one batch."""

    FONT = T.FONT_UI

    def __init__(self):
        self.batch = Batch()
        self.group = Group(10)
        self._labels = {}

    def set(self, name, text, x, y, color=C_TEXT, size=11,
            ax="left", ay="baseline", bold=False, font=None):
        text = str(text)
        font = tuple(font) if font else tuple(self.FONT)
        spec = (size, color, ax, ay, bold, font)
        entry = self._labels.get(name)
        if entry is None or entry["spec"] != spec:
            if entry is not None:
                entry["label"].delete()
            kwargs = dict(
                font_name=list(font), font_size=size, color=color,
                x=x, y=y, anchor_x=ax, anchor_y=ay,
                batch=self.batch, group=self.group)
            try:
                label = pyglet.text.Label(
                    text, weight="bold" if bold else "normal", **kwargs)
            except TypeError:
                label = pyglet.text.Label(text, bold=bold, **kwargs)
            self._labels[name] = {"label": label, "spec": spec, "text": text}
            return
        label = entry["label"]
        if entry["text"] != text:
            label.text = text
            entry["text"] = text
        if label.x != x:
            label.x = x
        if label.y != y:
            label.y = y

    def hide_prefix(self, prefix):
        for name, entry in self._labels.items():
            if name.startswith(prefix) and entry["text"]:
                entry["label"].text = ""
                entry["text"] = ""

    def draw(self):
        self.batch.draw()


class Viewport:
    def __init__(self):
        self.zoom = 1.0
        self.ox = 0.0
        self.oy = 0.0

    def fit(self, iw, ih, cw, ch):
        if iw <= 0 or ih <= 0 or cw <= 0 or ch <= 0:
            return
        self.zoom = min(cw / iw, ch / ih)
        self.ox = (cw - iw * self.zoom) / 2
        self.oy = (ch - ih * self.zoom) / 2

    def pan(self, dx, dy):
        self.ox += dx
        self.oy += dy

    def zoom_at(self, cx, cy, factor):
        new_zoom = max(0.02, min(64.0, self.zoom * factor))
        ratio = new_zoom / self.zoom
        self.ox = cx - (cx - self.ox) * ratio
        self.oy = cy - (cy - self.oy) * ratio
        self.zoom = new_zoom

    def img_rect(self, iw, ih):
        return self.ox, self.oy, iw * self.zoom, ih * self.zoom

    def to_img(self, cx, cy):
        return (cx - self.ox) / self.zoom, (cy - self.oy) / self.zoom


class ImageLoader:
    """Background decode with a stale-request guard and two-stage display."""

    def __init__(self):
        self.path = ""
        self.source = None
        self.format = ""
        self.texture = None
        self.sprite = None
        self.tex_w = 0
        self.tex_h = 0
        self.rotation = 0          # clockwise degrees: 0 / 90 / 180 / 270
        self.max_texture_size = MAX_DISPLAY_TEXTURE
        self.anisotropy = 1.0
        self._lock = threading.Lock()
        self._load_req = 0
        self._load_result = None

    @property
    def pil_img(self):
        return self.source

    @property
    def iw(self):
        if not self.source:
            return 0
        return self.source.size[1] if self.rotation % 180 else self.source.size[0]

    @property
    def ih(self):
        if not self.source:
            return 0
        return self.source.size[0] if self.rotation % 180 else self.source.size[1]

    @staticmethod
    def _transpose(im, rotation):
        t = getattr(Image, "Transpose", Image)
        return {
            90: t.ROTATE_270,      # PIL rotates counter-clockwise
            180: t.ROTATE_180,
            270: t.ROTATE_90,
        }.get(rotation % 360, None)

    def rotated_source(self):
        if self.source is None or not self.rotation:
            return self.source
        mode = self._transpose(self.source, self.rotation)
        return self.source.transpose(mode) if mode else self.source

    def rotate(self, degrees=90):
        """Rotate the current image and re-upload its texture."""
        if self.source is None:
            return False
        self.rotation = (self.rotation + degrees) % 360
        self._upload(self._make_display(self.rotated_source()))
        return True

    def load(self, path):
        path = str(path)
        if path != self.path:
            self.rotation = 0
        self.path = path
        req = self._load_req + 1
        self._load_req = req

        def emit(result):
            with self._lock:
                if req == self._load_req:
                    self._load_result = result

        def worker():
            # A reduced draft appears first so large images show up instantly.
            try:
                with Image.open(path) as im:
                    fmt = im.format or ""
                    try:
                        im.draft("RGB", (2048, 2048))
                    except Exception:
                        pass
                    try:
                        im.seek(0)
                    except Exception:
                        pass
                    im.load()
                    quick = self._normalize(im.copy())
                emit((req, quick, self._make_display(quick), fmt, None, "preview"))
            except Exception:
                pass

            # Full resolution replaces the draft for crisp zoomed-in views.
            try:
                with Image.open(path) as im:
                    fmt = im.format or ""
                    try:
                        im.seek(0)
                    except Exception:
                        pass
                    im.load()
                    full = self._normalize(im.copy())
                emit((req, full, self._make_display(full), fmt, None, "full"))
            except Exception as exc:
                emit((req, None, None, "", describe_error(path, exc), "error"))

        threading.Thread(target=worker, daemon=True, name="viewer-load").start()

    def set_pil(self, img, path=""):
        """Accept an in-memory image (clipboard paste) without a disk round-trip.

        Uses the same request guard as load(), so a decode still in flight from
        a previous open cannot overwrite the freshly pasted picture.
        """
        if path != self.path:
            self.rotation = 0
        self.path = path
        if path and Path(path).suffix.lower() == ".png":
            self.format = "PNG"
        elif not path:
            self.format = "剪贴板"
        else:
            self.format = ""
        req = self._load_req + 1
        self._load_req = req
        source = self._normalize(img.copy())
        with self._lock:
            self._load_result = (req, source, self._make_display(source),
                                 self.format, None, "full")

    def poll(self):
        with self._lock:
            result = self._load_result
            self._load_result = None
        if result is None:
            return None
        req, source, display, fmt, error, stage = result
        if req != self._load_req:
            return None
        if error:
            return ("error", error)
        self.source = source
        if fmt:
            self.format = fmt
        # A rotation requested while decoding was in flight must survive the
        # full-resolution replacement.
        if self.rotation:
            display = self._make_display(self.rotated_source())
        self._upload(display)
        return ("loaded", stage)

    @staticmethod
    def _normalize(img):
        if img.mode not in ("RGB", "RGBA", "L", "LA"):
            return img.convert("RGBA")
        return img

    @staticmethod
    def _resample():
        return getattr(getattr(Image, "Resampling", Image), "LANCZOS")

    def _make_display(self, img):
        if max(img.size) > self.max_texture_size:
            out = img.copy()
            out.thumbnail((self.max_texture_size, self.max_texture_size),
                          self._resample())
            return out
        return img

    def _configure_texture(self, tex):
        if tex is None or tex.id is None:
            return
        glBindTexture(GL_TEXTURE_2D, tex.id)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER,
                        GL_LINEAR_MIPMAP_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        if self.anisotropy > 1.0:
            try:
                glTexParameterf(GL_TEXTURE_2D, ANISO_EXT, self.anisotropy)
            except Exception:
                pass

    def _upload(self, display):
        if display is None:
            return
        rgba = display if display.mode == "RGBA" else display.convert("RGBA")
        w, h = rgba.size
        if w <= 0 or h <= 0:
            return
        data = pyglet.image.ImageData(w, h, "RGBA", rgba.tobytes(), pitch=-w * 4)
        # Upload level 0 before generating mipmaps: some drivers otherwise
        # sample empty mip levels and render the image black.
        tex = data.get_texture()
        self._configure_texture(tex)
        glBindTexture(GL_TEXTURE_2D, tex.id)
        try:
            glGenerateMipmap(GL_TEXTURE_2D)
        except Exception:
            pass

        old_sprite, old_tex = self.sprite, self.texture
        self.texture = tex
        self.sprite = pyglet.sprite.Sprite(tex)
        self.tex_w, self.tex_h = w, h
        if old_sprite is not None:
            try:
                old_sprite.delete()
            except Exception:
                pass
        if old_tex is not None and getattr(old_tex, "id", None) is not None:
            try:
                old_tex.delete()
            except Exception:
                pass

    def clear(self):
        self.path = ""
        self.source = None
        self.format = ""
        self.rotation = 0
        if self.sprite is not None:
            try:
                self.sprite.delete()
            except Exception:
                pass
        if self.texture is not None and getattr(self.texture, "id", None) is not None:
            try:
                self.texture.delete()
            except Exception:
                pass
        self.sprite = None
        self.texture = None
        self.tex_w = self.tex_h = 0

    def invalidate(self):
        """Discard in-flight decodes so a failed open cannot be overwritten."""
        self._load_req += 1
        self.clear()

    def dispose(self):
        self.clear()


class ImageWindow(pyglet.window.Window):
    def __init__(self):
        super().__init__(WIN_W, WIN_H, caption="RefLens",
                         resizable=True, vsync=True,
                         style=self.WINDOW_STYLE_BORDERLESS)
        try:
            self.set_min_size(MIN_W, MIN_H)
        except AttributeError:
            self.set_minimum_size(MIN_W, MIN_H)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)

        try:
            base = os.path.dirname(
                sys.executable if getattr(sys, "frozen", False) else __file__)
            ico = os.path.join(base, "app.ico")
            if os.path.exists(ico):
                self.set_icon(pyglet.image.load(ico))
        except Exception:
            pass

        # Thumbnail filmstrip is hidden until T is pressed: no added chrome.
        self.thumbs_visible = False
        self.thumb_items = []          # [{path, name, texture, sprite}]
        self.thumb_offset = 0.0
        self._thumb_queue = queue.Queue()
        self._thumb_generation = 0
        self._thumb_hover = -1

        self.text = TextLayer()
        self.chrome_shapes = ShapeLayer()
        self.thumb_shapes = ShapeLayer()
        self.canvas_shapes = ShapeLayer()
        self.nav_text = TextLayer()
        self.loader = ImageLoader()
        self.loader.max_texture_size = min(MAX_DISPLAY_TEXTURE, gl_max_texture_size())
        self.loader.anisotropy = gl_anisotropy_limit()
        self.vp = Viewport()
        self.checker_sprite = None

        self.toast = Toast()
        self.toast_shapes = ShapeLayer()
        self.toast_text = TextLayer()
        self.tooltip = Tooltip()
        self._hover_btn = None
        self._hover_elapsed = 0.0
        self._focus_idx = -1

        self.file_list = []
        self.file_idx = 0
        self.error_info = None
        self._last_fit_path = ""
        self._user_adjusted = False
        self._panning = False
        self._canvas_hover = False
        self._last_cw = self._cw()
        self._last_ch = self._ch()

        # Borderless window: a title strip is revealed when the pointer is
        # near the top edge, then fades out. It carries window controls.
        self._title_shown = 0.0
        self._title_hover = False
        self._win_drag = False
        self._drag_origin = (0, 0)
        self._drag_screen = None
        self._nav_side = 0   # -1 = left edge, 1 = right edge, 0 = none
        self._title_btns = self._build_title_btns()
        self.title_shapes = ShapeLayer()
        self.title_text = TextLayer()

        # Right-click context menu (recreated on demand; drawn on its own
        # layers so it sits above everything else).
        self.menu_shapes = ShapeLayer()
        self.menu_text = TextLayer()
        self._menu_open = False
        self._menu_x = 0.0
        self._menu_y = 0.0
        self._menu_items = []          # [{label, action, enabled}]
        self._menu_path = ""           # path the menu was opened for
        self._menu_hover = -1
        self._menu_rect = (0, 0, 0, 0)  # x, y, w, h for hit-testing / dismissal
        self._menu_rows = []           # registry rows + separators for this popup
        self._menu_ctx = {}
        self._menu_panel_sprite = None
        self._menu_panel_key = None

        # About overlay (opened from the menu, never a permanent control).
        self.about_shapes = ShapeLayer()
        self.about_text = TextLayer()
        self._about_open = False

        self._build_btns()
        self._rebuild_checker()
        pyglet.clock.schedule_interval(self._tick, 1 / 60)
        if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
            self._open(sys.argv[1])

    # -- geometry -----------------------------------------------------------
    def _cw(self):
        return max(1, self.width)

    def _ch(self):
        strip = THUMB_STRIP_H if self.thumbs_visible else 0
        return max(1, self.height - TOOLBAR_H - STATUS_H - strip)

    def _cy(self):
        return STATUS_H + (THUMB_STRIP_H if self.thumbs_visible else 0)

    def _in_thumbs(self, my):
        return self.thumbs_visible and STATUS_H <= my < STATUS_H + THUMB_STRIP_H

    def _rebuild_checker(self):
        old = self.checker_sprite
        if old is not None:
            tex = old.image
            try:
                old.delete()
            except Exception:
                pass
            if tex is not None and getattr(tex, "id", None) is not None:
                try:
                    tex.delete()
                except Exception:
                    pass
        tex = make_checker_canvas(self._cw(), self._ch(),
                                  CHECKER_LIGHT, CHECKER_DARK)
        self.checker_sprite = pyglet.sprite.Sprite(tex, x=0, y=STATUS_H)

    def _build_title_btns(self):
        # Minimise / maximise-restore / close, right-aligned in the title strip.
        return [Btn(0, 0, TITLE_BTN_W, TITLE_H, s)
                for s in ("─", "□", "✕")]

    def _title_btns_layout(self):
        x = self.width
        for btn in reversed(self._title_btns):
            x -= TITLE_BTN_W
            btn.x, btn.y = x, self.height - TITLE_H
        return x

    def _build_btns(self):
        self._tip_buttons = {}
        self._last_click_time = 0.0
        self.b_prev = Btn(NAV_MARGIN, 0, NAV_W, NAV_H, "‹")
        self.b_next = Btn(NAV_MARGIN, 0, NAV_W, NAV_H, "›")
        self._nav_btns = [self.b_prev, self.b_next]
        self._tip_buttons[id(self.b_prev)] = "上一张 (←)"
        self._tip_buttons[id(self.b_next)] = "下一张 (→)"
        self._relayout_btns()

    def _relayout_btns(self):
        nav_y = self._cy() + (self._ch() - NAV_H) / 2
        self.b_prev.x, self.b_prev.y = NAV_MARGIN, nav_y
        self.b_next.x = self.width - NAV_MARGIN - NAV_W
        self.b_next.y = nav_y

    def _update_button_states(self):
        self.b_prev.enabled = self.b_next.enabled = len(self.file_list) > 1

    # -- frame --------------------------------------------------------------
    def _tick(self, dt):
        self.toast.tick(dt)
        self._tick_title(dt)
        self._update_tooltip(dt)
        self._update_button_states()
        self._drain_thumbs()
        result = self.loader.poll()
        if result is None:
            return
        kind, payload = result
        if kind == "loaded":
            if self.loader.path != self._last_fit_path:
                self.vp.fit(self.loader.iw, self.loader.ih, self._cw(), self._ch())
                self._last_fit_path = self.loader.path
                self._user_adjusted = False
            self.error_info = None
            if payload == "full":
                self.set_caption(f"RefLens — {os.path.basename(self.loader.path)}")
        elif kind == "error":
            self.error_info = payload
            self.loader.clear()
            self.set_caption("RefLens")
            self.toast.show(payload[0], "error")

    def on_draw(self):
        glClearColor(C_CANVAS[0] / 255, C_CANVAS[1] / 255,
                     C_CANVAS[2] / 255, 1.0)
        self.clear()
        self._draw_chrome()
        self._draw_thumbs()
        self._draw_tooltip()
        self.chrome_shapes.draw()
        self.thumb_shapes.draw()
        self._draw_thumb_sprites()
        self._draw_canvas()
        self._draw_nav()
        self.text.draw()
        self._draw_toast()
        self._draw_title()
        self._draw_menu()
        self._draw_about()

    def _draw_canvas(self):
        sp = self.loader.sprite
        if sp is None or not self.loader.tex_w or not self.loader.tex_h:
            self.canvas_shapes.hide_prefix("img_")
            self.text.hide_prefix("zoom_")
            self.text.hide_prefix("ph_")
            self._draw_placeholder()
            self.canvas_shapes.draw()
            return

        self.text.hide_prefix("ph_")
        iw, ih = self.loader.iw, self.loader.ih
        ox, oy, sw, sh = self.vp.img_rect(iw, ih)
        bx, by = ox, self._cy() + oy

        glEnable(GL_SCISSOR_TEST)
        sx0 = max(0, int(bx))
        sy0 = max(self._cy(), int(by))
        sx1 = min(self._cw(), int(bx + sw))
        sy1 = min(self._cy() + self._ch(), int(by + sh))
        if sx1 > sx0 and sy1 > sy0:
            glScissor(sx0, sy0, sx1 - sx0, sy1 - sy0)
            if self.checker_sprite is not None:
                self.checker_sprite.draw()
        glScissor(0, self._cy(), self._cw(), self._ch())
        sp.update(x=bx, y=by,
                  scale_x=sw / self.loader.tex_w,
                  scale_y=sh / self.loader.tex_h)
        sp.draw()

        # No outline around the image: the picture is the only content.
        self.canvas_shapes.hide_prefix("img_")
        self.text.hide_prefix("zoom_")
        glDisable(GL_SCISSOR_TEST)

    def _nav_visible(self):
        return self._nav_side != 0 and len(self.file_list) > 1

    def _nav_side_at(self, mx, my):
        """Return -1 in the left edge band, 1 in the right, 0 elsewhere."""
        if not (self._cy() <= my < self.height - TOOLBAR_H):
            return 0
        if self._in_title_zone(my):
            return 0
        if mx <= NAV_ZONE_W:
            return -1
        if mx >= self.width - NAV_ZONE_W:
            return 1
        return 0

    def _draw_nav(self):
        """Bare arrow on the hovered edge only - no plate, frame or badge."""
        self.nav_text.hide_prefix("nav_")
        if not self._nav_visible():
            return
        i = 0 if self._nav_side < 0 else 1
        btn = self._nav_btns[i]
        if not btn.enabled:
            return
        bby = self.height - btn.y - btn.h
        col = C_ACCENT_BRIGHT if btn.hovered else C_ACCENT
        self.nav_text.set(f"nav_{i}", btn.text,
                          btn.x + btn.w / 2, bby + btn.h / 2 + 1,
                          col, NAV_FONT_SIZE, ax="center", ay="center",
                          bold=True)
        self.nav_text.draw()

    def _draw_placeholder(self):
        cx, cy = self._cw() / 2, self._cy() + self._ch() / 2
        if self.error_info:
            title, detail, hint = self.error_info
            self.text.set("ph_title", title, cx, cy + 24, C_ERROR,
                          T.FS["title"], ax="center", ay="center", bold=True)
            self.text.set("ph_detail", detail, cx, cy - 2, C_TEXT,
                          T.FS["small"], ax="center", ay="center")
            self.text.set("ph_hint", hint, cx, cy - 30, C_DIM,
                          T.FS["caption"], ax="center", ay="center")
        elif not self.loader.path:
            self.text.set("ph_title", "RefLens", cx, cy + 24, C_TEXT_2,
                          T.FS["title"], ax="center", ay="center")
            self.text.set("ph_detail", "打开一张图片开始浏览", cx, cy - 2,
                          C_DIM, T.FS["small"], ax="center", ay="center")
            self.text.set("ph_hint", "双击画布或 Ctrl+O 打开  ·  拖入图片或文件夹  ·  ← → 切换",
                          cx, cy - 30, C_DIM, T.FS["caption"],
                          ax="center", ay="center")

    def _status_left(self):
        if self.error_info:
            title, detail, _ = self.error_info
            return f"无法打开：{title} — {detail}"
        if not self.loader.path:
            return "就绪 · 双击画布或 Ctrl+O 打开图片，也可拖入图片 / 文件夹"
        name = os.path.basename(self.loader.path)
        if self.loader.source is None:
            return f"加载中… {name}"
        try:
            b = os.path.getsize(self.loader.path)
            size_s = (f"{b / 1048576:.1f} MB" if b >= 1048576
                      else f"{b / 1024:.0f} KB")
        except Exception:
            size_s = "—"
        fmt = self.loader.format or (Path(name).suffix.upper().lstrip(".") or "?")
        return (f"{name}  ·  {self.loader.iw} × {self.loader.ih}"
                f"  ·  {fmt}  ·  {size_s}")

    def _tick_title(self, dt):
        target = 1.0 if (self._title_hover or self._win_drag) else 0.0
        speed = TITLE_FADE_IN if target else TITLE_FADE_OUT
        self._title_shown += (target - self._title_shown) * min(1.0, dt * speed)

    def _draw_title(self):
        """Fade a compact window-control strip in near the top edge only."""
        if self._title_shown < 0.01:
            self.title_shapes.hide_prefix("title_")
            self.title_text.hide_prefix("title_")
            return

        W, H = self.width, self.height
        a = self._title_shown
        bg = (C_TOOLBAR[0], C_TOOLBAR[1], C_TOOLBAR[2],
              int(C_TOOLBAR[3] * a))
        s = self.title_shapes
        s.rect("title_bg", 0, H - TITLE_H, W, TITLE_H, bg, foreground=True)

        self._title_btns_layout()
        for i, btn in enumerate(self._title_btns):
            if btn.hovered:
                col = (C_TITLE_CLOSE_HOVER if i == 2 else C_TITLE_BTN_HOVER)
                s.rect(f"title_hover_{i}", btn.x, btn.y, btn.w, btn.h,
                       col, foreground=True)
            tcol = (C_TEXT if i != 2 else
                    (C_ERROR if btn.hovered else C_TEXT_2))
            self.title_text.set(f"title_btn_{i}", btn.text,
                                btn.x + btn.w / 2, btn.y + TITLE_H / 2 + 1,
                                (*tcol[:3], int(tcol[3] * a)),
                                T.FS["small"], ax="center", ay="center")

        name = os.path.basename(self.loader.path) if self.loader.path else "RefLens"
        limit = max(8, (W - 4 * TITLE_BTN_W - 32) // 12)
        if len(name) > limit:
            name = name[:limit - 1] + "…"
        self.title_text.set("title_name", name, TOOLBAR_PAD_X,
                            H - TITLE_H / 2 + 1,
                            (*C_TEXT_2[:3], int(C_TEXT_2[3] * a)),
                            T.FS["small"], ay="center")
        s.draw()
        self.title_text.draw()

    def _draw_chrome(self):
        W, H = self.width, self.height
        s = self.chrome_shapes
        for prefix in ("status_", "toolbar_", "tool_", "btn_"):
            s.hide_prefix(prefix)
            self.text.hide_prefix(prefix)

        s.rect("status_bg", 0, 0, W, STATUS_H, C_STATUS)
        s.line("status_top", 0, STATUS_H, W, STATUS_H, C_BORDER_SOFT,
               foreground=False)
        msg = self._status_left()
        limit = max(20, (W - 200) // 11)
        if len(msg) > limit:
            msg = msg[:limit - 1] + "…"
        kind = "error" if self.error_info else "info"
        self.text.set("status_msg", msg, TOOLBAR_PAD_X, STATUS_H / 2,
                      T.STATUS_COLORS[kind], T.FS["small"], ay="center")

        if self.loader.source is not None:
            rotation = f"  ·  旋转 {self.loader.rotation}°" if self.loader.rotation else ""
            if self.file_list:
                metrics = (f"{self.file_idx + 1}/{len(self.file_list)}"
                           f"  ·  {self.vp.zoom * 100:.0f}%{rotation}")
            else:
                metrics = f"{self.vp.zoom * 100:.0f}%{rotation}"
        else:
            metrics = "—"
        self.text.set("status_metrics", metrics, W - TOOLBAR_PAD_X,
                      STATUS_H / 2, C_TEXT_2, T.FS["small"],
                      ax="right", ay="center", font=T.FONT_MONO)

    # -- thumbnail filmstrip (on demand, T) ---------------------------------
    def _clear_thumbs(self):
        self._thumb_generation += 1
        for item in self.thumb_items:
            sp, tex = item.get("sprite"), item.get("texture")
            if sp is not None:
                try:
                    sp.delete()
                except Exception:
                    pass
            if tex is not None and getattr(tex, "id", None) is not None:
                try:
                    tex.delete()
                except Exception:
                    pass
        self.thumb_items = []
        self.thumb_offset = 0.0
        self._thumb_hover = -1
        while True:
            try:
                self._thumb_queue.get_nowait()
            except queue.Empty:
                break

    def _build_thumbs(self, folder):
        self._clear_thumbs()
        files = build_file_list(folder)
        if not files:
            return
        gen = self._thumb_generation
        for p in files:
            self.thumb_items.append({"path": p, "name": os.path.basename(p),
                                     "texture": None, "sprite": None})

        def worker(paths, generation):
            resample = ImageLoader._resample()
            for path in paths:
                try:
                    with Image.open(path) as im:
                        im.thumbnail((THUMB_IMG_W * 2, THUMB_IMG_H * 2), resample)
                        out = im.copy()
                except Exception:
                    out = None
                if generation == self._thumb_generation:
                    self._thumb_queue.put((path, out, generation))

        threading.Thread(target=worker, args=(files, gen), daemon=True,
                         name="viewer-thumbs").start()

    def _drain_thumbs(self):
        for _ in range(8):
            try:
                path, pil, gen = self._thumb_queue.get_nowait()
            except queue.Empty:
                break
            if gen != self._thumb_generation or pil is None:
                continue
            item = next((it for it in self.thumb_items if it["path"] == path), None)
            if item is None or item["texture"] is not None:
                continue
            try:
                rgba = pil if pil.mode == "RGBA" else pil.convert("RGBA")
                data = pyglet.image.ImageData(
                    rgba.width, rgba.height, "RGBA", rgba.tobytes(),
                    pitch=-rgba.width * 4)
                tex = data.get_texture()
                glBindTexture(GL_TEXTURE_2D, tex.id)
                glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
                glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
                item["texture"] = tex
                item["sprite"] = pyglet.sprite.Sprite(tex)
            except Exception:
                pass

    def _thumb_index_at(self, mx):
        if not self.thumbs_visible or not self.thumb_items:
            return None
        idx = int((mx - 8 + self.thumb_offset) // THUMB_ITEM_W)
        return idx if 0 <= idx < len(self.thumb_items) else None

    def _draw_thumbs(self):
        s = self.thumb_shapes
        s.hide_prefix("thumb_")
        self.text.hide_prefix("thumb_")
        if not self.thumbs_visible or not self.thumb_items:
            return
        y0 = STATUS_H
        s.rect("thumb_bg", 0, y0, self.width, THUMB_STRIP_H,
               C_THUMB_BG, foreground=True)
        s.line("thumb_top", 0, y0, self.width, y0, C_BORDER_SOFT,
               foreground=False)
        max_off = max(0.0, len(self.thumb_items) * THUMB_ITEM_W
                      - self.width + 16)
        self.thumb_offset = max(0.0, min(max_off, self.thumb_offset))
        start = max(0, int(self.thumb_offset // THUMB_ITEM_W))
        end = min(len(self.thumb_items), start + self.width // THUMB_ITEM_W + 2)
        sy = y0 + 30
        for i in range(start, end):
            item = self.thumb_items[i]
            x = 8 + i * THUMB_ITEM_W - self.thumb_offset
            if x + THUMB_IMG_W < 0 or x > self.width:
                continue
            selected = i == self.file_idx and item["path"] == self.loader.path
            if selected or i == self._thumb_hover:
                col = C_THUMB_ACTIVE if selected else C_BTN_HOVER
                s.rect(f"thumb_hl_{i}", x - 4, y0 + 4, THUMB_ITEM_W - 8,
                       THUMB_STRIP_H - 8, col, foreground=True)
            s.rect(f"thumb_slot_{i}", x + 2, sy + 2, THUMB_IMG_W - 4,
                   THUMB_IMG_H - 4, C_THUMB_ITEM, foreground=True)
            name = item["name"]
            if len(name) > 12:
                name = name[:11] + "…"
            self.text.set(f"thumb_name_{i}", name, x + THUMB_IMG_W / 2,
                          y0 + 14, C_THUMB_BORDER if selected else C_THUMB_TEXT,
                          T.FS["caption"], ax="center", ay="center")

    def _draw_thumb_sprites(self):
        if not self.thumbs_visible or not self.thumb_items:
            return
        sy = STATUS_H + 30
        for i, item in enumerate(self.thumb_items):
            sp = item.get("sprite")
            if sp is None:
                continue
            x = 8 + i * THUMB_ITEM_W - self.thumb_offset
            if x + THUMB_IMG_W < 0 or x > self.width:
                continue
            k = min(THUMB_IMG_W / max(1, sp.width),
                    THUMB_IMG_H / max(1, sp.height))
            sp.update(x=x + (THUMB_IMG_W - sp.width * k) / 2,
                      y=sy + (THUMB_IMG_H - sp.height * k) / 2,
                      scale_x=k, scale_y=k)
            sp.draw()

    def _update_tooltip(self, dt):
        if self._hover_btn is None:
            self.tooltip.visible = False
            return
        self._hover_elapsed += dt
        if self._hover_elapsed < self.tooltip.delay:
            self.tooltip.visible = False
            return
        btn = self._hover_btn
        self.tooltip.text = self._tip_buttons.get(id(btn), "")
        if not self.tooltip.text:
            self.tooltip.visible = False
            return
        w = max(96, min(260, len(self.tooltip.text) * 11 + 20))
        bby = self.height - btn.y - btn.h
        ty = bby + btn.h + 8
        if ty + 24 > self.height:
            ty = bby - 28
        self.tooltip.x = max(6, min(btn.x, self.width - w - 6))
        self.tooltip.y = ty
        self.tooltip.visible = True

    def _draw_tooltip(self):
        if not self.tooltip.visible:
            self.chrome_shapes.hide_prefix("tip_")
            self.text.hide_prefix("tip_")
            return
        t = self.tooltip
        s = self.chrome_shapes
        s.hide_prefix("tip_")
        w = max(96, min(260, len(t.text) * 11 + 20))
        s.rect("tip_bg", t.x, t.y, w, 24, C_TOOLTIP_BG, foreground=True)
        self.text.set("tip_text", t.text, t.x + 9, t.y + 12,
                      C_TEXT, T.FS["caption"], ay="center")

    def _draw_toast(self):
        if not self.toast.visible:
            self.toast_shapes.hide_prefix("toast_")
            self.toast_text.hide_prefix("toast_")
            return
        alpha = min(1.0, self.toast.remaining / 0.4)
        bg = (C_TOAST_BG[0], C_TOAST_BG[1], C_TOAST_BG[2],
              int(C_TOAST_BG[3] * alpha))
        col = T.STATUS_COLORS[self.toast.kind]
        # Keep the toast above the filmstrip when thumbnails are expanded.
        x, y, w, h = TOOLBAR_PAD_X, self._cy() + 16, 260, 30
        s = self.toast_shapes
        s.hide_prefix("toast_")
        s.rect("toast_bg", x, y, w, h, bg)
        self.toast_text.set("toast_msg", self.toast.message,
                            x + 14, y + h / 2 + 0.5, col,
                            T.FS["toast"], ay="center")
        self.toast_shapes.draw()
        self.toast_text.draw()

    # -- events -------------------------------------------------------------
    def on_resize(self, w, h):
        if not hasattr(self, "_groups_def"):
            super().on_resize(w, h)
            return
        old_cw, old_ch = self._last_cw, self._last_ch
        super().on_resize(w, h)
        self._relayout_btns()
        cw, ch = self._cw(), self._ch()
        if self.loader.pil_img and old_cw > 0 and old_ch > 0:
            if not self._user_adjusted:
                self.vp.fit(self.loader.iw, self.loader.ih, cw, ch)
            else:
                ix, iy = self.vp.to_img(old_cw / 2, old_ch / 2)
                self.vp.ox = cw / 2 - ix * self.vp.zoom
                self.vp.oy = ch / 2 - iy * self.vp.zoom
        if (cw, ch) != (self._last_cw, self._last_ch):
            self._rebuild_checker()
        self._last_cw, self._last_ch = cw, ch

    def _in_title_zone(self, my):
        return my >= self.height - TITLE_H

    def _title_btn_at(self, mx, my):
        # Buttons are laid out in native pyglet coords (origin at bottom),
        # so hit-test with my directly -- flipping it misses every button.
        for i, btn in enumerate(self._title_btns):
            if btn.hit(mx, my):
                return i
        return -1

    def _cursor_pos(self):
        """Return the pointer in top-down screen coords (immune to moves)."""
        try:
            p = ctypes.wintypes.POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
            return (p.x, p.y)
        except Exception:
            return None

    def _win_cmd(self, cmd):
        """Send a ShowWindow command to the native Win32 window."""
        try:
            ctypes.windll.user32.ShowWindow(self._hwnd, cmd)
        except Exception:
            pass

    def _title_action(self, idx):
        if idx == 0:
            self._win_cmd(6)          # SW_MINIMIZE
        elif idx == 1:
            zoomed = False
            try:
                zoomed = bool(ctypes.windll.user32.IsZoomed(self._hwnd))
            except Exception:
                pass
            self._win_cmd(9 if zoomed else 3)  # SW_RESTORE / SW_MAXIMIZE
        elif idx == 2:
            self.close()

    def on_mouse_press(self, mx, my, button, mods):
        if self._about_open:
            self._close_about()
            return
        bmy = self.height - my

        # Context menu takes priority while open.
        if self._menu_open:
            if button == mouse.RIGHT:
                self._close_menu()
                return
            if button == mouse.LEFT:
                idx = self._menu_item_at(mx, my)
                if idx >= 0:
                    self._menu_action(idx)
                else:
                    self._close_menu()
                return

        if button == mouse.RIGHT:
            self._open_menu(mx, my)
            return

        if button == mouse.LEFT and self._in_title_zone(my):
            idx = self._title_btn_at(mx, my)
            if idx >= 0:
                self._title_action(idx)
                return
            # Track the cursor in *screen* coords: window-relative mx/my
            # jump after each move and make the window oscillate.
            self._win_drag = True
            self._drag_origin = self.get_location()
            self._drag_screen = self._cursor_pos() or (mx, my)
            return

        if self._in_thumbs(my):
            if button == mouse.LEFT:
                idx = self._thumb_index_at(mx)
                if idx is not None:
                    self._open(self.thumb_items[idx]["path"])
            return

        self._canvas_hover = self._cy() <= my < self.height - TOOLBAR_H
        self._nav_side = self._nav_side_at(mx, my)
        if button == mouse.LEFT:
            if self._nav_visible():
                idx = 0 if self._nav_side < 0 else 1
                btn = self._nav_btns[idx]
                if btn.enabled and btn.hit(mx, bmy):
                    self._btn_click(btn)
                    return
            now = time.monotonic()
            if self._canvas_hover and now - self._last_click_time < 0.35:
                self._open_dialog()
                self._last_click_time = 0.0
            else:
                self._last_click_time = now
        if button in (mouse.LEFT, mouse.MIDDLE) and self._canvas_hover:
            self._panning = True

    def on_mouse_release(self, mx, my, button, mods):
        if button in (mouse.LEFT, mouse.MIDDLE):
            self._panning = False
            self._win_drag = False

    def on_mouse_drag(self, mx, my, dx, dy, buttons, mods):
        if self._win_drag:
            ox, oy = self._drag_origin
            cur = self._cursor_pos()
            if cur is not None and self._drag_screen is not None:
                sx, sy = self._drag_screen
                # Both are top-down screen coords; no y flip, no feedback.
                self.set_location(int(ox + cur[0] - sx),
                                  int(oy + cur[1] - sy))
            return
        if self._panning:
            self.vp.pan(dx, dy)
            self._user_adjusted = True

    def on_mouse_motion(self, mx, my, dx, dy):
        if self._about_open:
            return
        if self._menu_open:
            self._menu_hover = self._menu_item_at(mx, my)
            return
        bmy = self.height - my
        self._canvas_hover = (self._cy() <= my < self.height - TOOLBAR_H
                              and not self._in_title_zone(my))
        self._nav_side = self._nav_side_at(mx, my)
        self._thumb_hover = self._thumb_index_at(mx) if self._in_thumbs(my) else -1
        in_title = self._in_title_zone(my)
        self._title_hover = in_title
        for i, btn in enumerate(self._title_btns):
            btn.hovered = in_title and btn.hit(mx, my)
        nav_hit = self._nav_visible()
        hover = None
        for i, btn in enumerate(self._nav_btns):
            on_side = (i == 0 and self._nav_side < 0) or \
                      (i == 1 and self._nav_side > 0)
            btn.hovered = nav_hit and on_side and btn.hit(mx, bmy)
            if btn.hovered:
                hover = btn
        if hover is not self._hover_btn:
            self._hover_btn = hover
            self._hover_elapsed = 0.0

    def on_mouse_leave(self, x=0, y=0):
        self._canvas_hover = False
        self._title_hover = False
        self._win_drag = False
        self._nav_side = 0
        self._thumb_hover = -1
        self._hover_btn = None
        for btn in self._nav_btns + self._title_btns:
            btn.hovered = False

    # -- context menu -------------------------------------------------------
    def _wrap_menu_path(self, text, max_w, max_lines=2):
        """Wrap a path into at most max_lines lines that fit max_w."""
        try:
            from PIL import ImageFont
            font = ImageFont.truetype("msyh.ttc", T.FS["small"])
            measure = lambda s: font.getlength(s)
        except Exception:
            measure = lambda s: len(s) * T.FS["small"] * 0.72
        lines, cur = [], ""
        for ch in text:
            if measure(cur + ch) <= max_w:
                cur += ch
            else:
                lines.append(cur)
                cur = ch
                if len(lines) == max_lines:
                    break
        if len(lines) < max_lines and cur:
            lines.append(cur)
        if lines:
            consumed = sum(len(x) for x in lines)
            if consumed < len(text):
                last = lines[-1]
                while measure(last + "…") > max_w and last:
                    last = last[:-1]
                lines[-1] = last + "…"
        return lines or [""]

    def _menu_path_h(self):
        """Header band: top inset, group label, gap, path lines, bottom inset."""
        return (MENU_HEADER_TOP + MENU_HEADER_LABEL_H + MENU_HEADER_GAP
                + len(self._menu_lines) * MENU_PATH_LINE_H
                + MENU_HEADER_BOTTOM
                if self._menu_lines else 0)

    def _menu_context(self):
        """Snapshot of everything a menu entry might need to decide itself."""
        path = self.loader.path or ""
        return {
            "path": path,
            "has_img": self.loader.source is not None,
            "real_file": bool(path) and os.path.isfile(path),
            "thumbs": self.thumbs_visible,
            "fullscreen": self.fullscreen,
        }

    def _open_menu(self, mx, my):
        ctx = self._menu_context()
        self._menu_path = ctx["path"]
        self._menu_ctx = ctx

        # Turn the registry into concrete rows. A separator is inserted every
        # time the group changes; disabled rows stay visible but greyed out.
        rows, last_group = [], None
        for entry in CONTEXT_MENU:
            group = entry.get("group", "")
            if last_group is not None and group != last_group:
                rows.append({"sep": True})
            last_group = group
            row = dict(entry)
            label = row.get("label", "")
            row["label"] = label(ctx) if callable(label) else label
            cond = row.get("when")
            row["enabled"] = True if cond is None else bool(cond(ctx))
            rows.append(row)
        self._menu_rows = rows

        n_sep = sum(1 for r in rows if r.get("sep"))
        n_item = len(rows) - n_sep
        self._menu_lines = self._wrap_menu_path(
            ctx["path"] or "（剪贴板图片，无磁盘路径）",
            MENU_W - MENU_PAD * 2) if (ctx["has_img"] or ctx["path"]) else []
        path_h = self._menu_path_h()

        # Comfortable row height by default; compact only when the window
        # cannot fit the whole registry (e.g. at the 640x420 minimum size).
        for row_h in (MENU_ROW_H, MENU_ROW_H_COMPACT):
            h = path_h + n_sep * MENU_SEP_H + n_item * row_h + MENU_PAD
            if h <= self.height - 16 or row_h == MENU_ROW_H_COMPACT:
                break
        self._menu_row_h = row_h

        # Keep room for the shadow unless the window is too short, in which
        # case showing the whole menu wins over the soft edge.
        inset = (MENU_SHADOW_PAD
                 if h + MENU_SHADOW_PAD * 2 <= self.height else 4)
        x = max(inset, min(mx, self.width - MENU_W - inset))
        y = max(inset, min(my, self.height - h - inset))
        self._menu_x, self._menu_y = x, y
        self._menu_rect = (x, y, MENU_W, h)
        self._menu_hover = -1
        self._menu_open = True

    def _close_menu(self):
        self._menu_open = False
        self.menu_shapes.hide_prefix("menu_")
        self.menu_text.hide_prefix("menu_")

    def _menu_item_at(self, mx, my):
        """Walk rows top-down; separators occupy space but cannot be hit."""
        if not self._menu_open:
            return -1
        x, y, w, h = self._menu_rect
        if not (x <= mx <= x + w and y <= my <= y + h):
            return -1
        cursor = y + h - self._menu_path_h()
        for i, row in enumerate(self._menu_rows):
            rh = MENU_SEP_H if row.get("sep") else self._menu_row_h
            bottom = cursor - rh
            if bottom <= my <= cursor:
                return -1 if row.get("sep") else i
            cursor = bottom
        return -1

    def _menu_action(self, idx):
        if idx < 0 or idx >= len(self._menu_rows):
            return
        row = self._menu_rows[idx]
        if row.get("sep") or not row.get("enabled", True):
            return
        self._close_menu()
        try:
            row["run"](self)
        except Exception as exc:
            self.toast.show(f"操作失败：{str(exc)[:48]}", "error")

    def _draw_menu(self):
        if not self._menu_open:
            return
        x, y, w, h = self._menu_rect
        s = self.menu_shapes
        s.hide_prefix("menu_")
        self.menu_text.hide_prefix("menu_")

        # Rounded panel + soft shadow, cached by size. Drawn before the batch
        # so it sits behind the hover fills, rules and labels.
        path_h = self._menu_path_h()
        key = (int(w), int(h), int(path_h))
        if self._menu_panel_key != key:
            img = _menu_panel_image(w, h, path_h)
            data = pyglet.image.ImageData(img.width, img.height, "RGBA",
                                          img.tobytes(), pitch=-img.width * 4)
            self._menu_panel_sprite = pyglet.sprite.Sprite(data)
            self._menu_panel_key = key
        sp = self._menu_panel_sprite
        sp.x, sp.y = x - MENU_SHADOW_PAD, y - MENU_SHADOW_PAD
        sp.draw()

        # Header: a quiet group label above the full path, both inset from the
        # rounded edge so the corner curve stays clean.
        path_top = y + h - MENU_HEADER_TOP
        if self._menu_lines:
            self.menu_text.set("menu_header_label", "当前位置", x + MENU_PAD,
                               path_top - MENU_HEADER_LABEL_H / 2,
                               C_DIM, T.FS["caption"], ay="center")
            for i, line in enumerate(self._menu_lines):
                self.menu_text.set(
                    f"menu_path_{i}", line, x + MENU_PAD,
                    path_top - MENU_HEADER_LABEL_H - MENU_HEADER_GAP
                    - MENU_PATH_LINE_H * (i + 0.5),
                    C_TEXT_2, T.FS["small"], ay="center")
            s.line("menu_sep_path", x + MENU_PAD, y + h - path_h,
                   x + w - MENU_PAD, y + h - path_h,
                   C_BORDER_SOFT, foreground=True)

        # One pass over registry rows and group separators alike.
        cursor = y + h - path_h
        row_h = self._menu_row_h
        for i, row in enumerate(self._menu_rows):
            if row.get("sep"):
                sy = cursor - MENU_SEP_H / 2
                s.line(f"menu_sep_{i}", x + MENU_PAD + 8, sy,
                       x + w - MENU_PAD - 8, sy,
                       C_BORDER_SOFT, foreground=True)
                cursor -= MENU_SEP_H
                continue
            iy = cursor - row_h
            enabled = row.get("enabled", True)
            if i == self._menu_hover and enabled:
                s.rect(f"menu_hover_{i}", x + 6, iy + 3, w - 12, row_h - 4,
                       C_MENU_HOVER, foreground=True)
                s.rect(f"menu_bar_{i}", x + 6, iy + 6, 3, row_h - 12,
                       C_MENU_ANCHOR, foreground=True)
            col = C_TEXT if enabled else C_DIM
            self.menu_text.set(f"menu_item_{i}", row["label"], x + MENU_PAD,
                               iy + row_h / 2, col, T.FS["small"], ay="center")
            hint = row.get("hint", "")
            if hint:
                self.menu_text.set(f"menu_hint_{i}", hint, x + w - MENU_PAD,
                                   iy + row_h / 2,
                                   C_DIM if enabled else C_BTN_DISABLED_TEXT,
                                   T.FS["caption"], ax="right", ay="center",
                                   font=T.FONT_MONO)
            cursor = iy
        s.draw()
        self.menu_text.draw()

    # -- about overlay ------------------------------------------------------
    _ABOUT_KEYS = (
        ("打开图片", "Ctrl+O", "缩放", "滚轮 / + -"),
        ("粘贴截图", "Ctrl+V", "旋转 90°", "R"),
        ("另存为", "Ctrl+S", "适应 / 原始", "F / 1"),
        ("路径信息", "右键", "缩略图 / 全屏", "T / F11"),
    )

    def _show_about(self):
        self._close_menu()
        self._about_open = True

    def _close_about(self):
        self._about_open = False
        self.about_shapes.hide_prefix("about_")
        self.about_text.hide_prefix("about_")

    def _draw_about(self):
        if not self._about_open:
            return
        s = self.about_shapes
        s.hide_prefix("about_")
        self.about_text.hide_prefix("about_")
        s.rect("about_mask", 0, 0, self.width, self.height,
               C_OVERLAY, foreground=True)

        x = (self.width - ABOUT_W) / 2
        y = (self.height - ABOUT_H) / 2
        s.rect("about_card", x, y, ABOUT_W, ABOUT_H,
               C_MENU_BG, foreground=True)
        s.line("about_accent", x, y + ABOUT_H, x + ABOUT_W, y + ABOUT_H,
               C_ACCENT, foreground=True)
        for edge in ("l", "r", "b"):
            if edge == "l":
                p = (x, y, x, y + ABOUT_H)
            elif edge == "r":
                p = (x + ABOUT_W, y, x + ABOUT_W, y + ABOUT_H)
            else:
                p = (x, y, x + ABOUT_W, y)
            s.line(f"about_edge_{edge}", *p, C_BORDER, foreground=True)

        top = y + ABOUT_H
        self.about_text.set("about_title", "RefLens", x + MENU_PAD,
                            top - 38, C_TEXT, ABOUT_TITLE_FS,
                            bold=True, ay="center")
        self.about_text.set("about_ver", "v" + APP_VERSION,
                            x + ABOUT_W - MENU_PAD, top - 38, C_ACCENT,
                            T.FS["small"], ax="right", ay="center",
                            font=T.FONT_MONO)
        self.about_text.set("about_sub", "Reference Lens · 轻量通用图片查看器",
                            x + MENU_PAD, top - 64, C_TEXT_2,
                            T.FS["small"], ay="center")
        s.line("about_sep_top", x + MENU_PAD, top - 84,
               x + ABOUT_W - MENU_PAD, top - 84,
               C_BORDER_SOFT, foreground=True)

        col_x = (x + MENU_PAD, x + ABOUT_W / 2 + 4)
        for i, (left, left_key, right, right_key) in enumerate(self._ABOUT_KEYS):
            ry = top - 108 - i * ABOUT_ROW_H
            self.about_text.set(f"about_l_{i}", left, col_x[0], ry,
                                C_TEXT_2, T.FS["small"], ay="center")
            self.about_text.set(f"about_lk_{i}", left_key, col_x[1] - 24, ry,
                                C_ACCENT, T.FS["small"],
                                ax="right", ay="center")
            self.about_text.set(f"about_r_{i}", right,
                                x + ABOUT_W / 2 + 12, ry,
                                C_TEXT_2, T.FS["small"], ay="center")
            self.about_text.set(f"about_rk_{i}", right_key,
                                x + ABOUT_W - MENU_PAD, ry,
                                C_ACCENT, T.FS["small"],
                                ax="right", ay="center")

        s.line("about_sep_bot", x + MENU_PAD, y + 50,
               x + ABOUT_W - MENU_PAD, y + 50,
               C_BORDER_SOFT, foreground=True)
        self.about_text.set("about_foot", "右键可访问全部功能  ·  点击任意处或 Esc 关闭",
                            x + ABOUT_W / 2, y + 27, C_DIM,
                            T.FS["caption"], ax="center", ay="center")
        s.draw()
        self.about_text.draw()

    def on_mouse_scroll(self, mx, my, sx, sy):
        if self._menu_open or self._about_open:
            return
        if self._in_thumbs(my):
            max_off = max(0.0, len(self.thumb_items) * THUMB_ITEM_W
                          - self.width + 16)
            self.thumb_offset = max(0.0, min(
                max_off, self.thumb_offset + (sx + sy) * 36))
            return
        if self._in_title_zone(my):
            return
        if self._cy() <= my < self.height - TOOLBAR_H:
            steps = max(1, min(4, int(abs(sy)) or 1))
            factor = 1.12 ** steps
            self.vp.zoom_at(mx, my - self._cy(), factor if sy > 0 else 1 / factor)
            self._user_adjusted = True

    def on_key_press(self, sym, mods):
        if sym == key.ESCAPE:
            if self._about_open:
                self._close_about()
            elif self._menu_open:
                self._close_menu()
            elif self.fullscreen:
                self._toggle_fullscreen()
            else:
                self.close()
        elif sym == key.F11:
            self._toggle_fullscreen()
        elif sym == key.O and mods & key.MOD_CTRL:
            self._open_dialog()
        elif sym == key.V and mods & key.MOD_CTRL:
            self._paste()
        elif sym == key.S and mods & key.MOD_CTRL:
            self._save_as()
        elif sym in (key.RIGHT, key.DOWN):
            self._next()
        elif sym in (key.LEFT, key.UP):
            self._prev()
        elif sym in (key.PLUS, key.EQUAL):
            self._zoom(1.5)
        elif sym == key.MINUS:
            self._zoom(1 / 1.5)
        elif sym == key.F:
            self._fit()
        elif sym == key.R:
            self._rotate()
        elif sym == key.T:
            self._toggle_thumbs()
        elif sym == key._1:
            self._zoom1()

    def on_file_drop(self, x, y, paths):
        if not paths:
            return
        first = str(paths[0])
        if os.path.isdir(first):
            files = build_file_list(first)
            if files:
                self.file_list = files
                self.file_idx = 0
                self._build_thumbs(first)
                self._open(files[0])
            else:
                self.loader.invalidate()
                self.error_info = ("文件夹中没有图片", "该文件夹里没有可识别的图片",
                                   "请确认目录中包含受支持的图片格式")
                self.toast.show(self.error_info[0], "warn")
            return
        if len(paths) > 1:
            self.file_list = sorted(
                [str(p) for p in paths if os.path.isfile(str(p))
                 and Path(str(p)).suffix.lower() in SUPPORTED_EXTS],
                key=lambda p: os.path.basename(p).lower())
            if self.file_list:
                self.file_idx = 0
                self._build_thumbs(os.path.dirname(first))
                self._open(self.file_list[0])
                return
        self._open(first)

    def on_close(self):
        self._clear_thumbs()
        self.loader.dispose()
        old = self.checker_sprite
        if old is not None:
            tex = old.image
            try:
                old.delete()
            except Exception:
                pass
            if tex is not None and getattr(tex, "id", None) is not None:
                try:
                    tex.delete()
                except Exception:
                    pass
        super().on_close()

    # -- actions ------------------------------------------------------------
    def _btn_click(self, btn):
        if btn == self.b_prev:
            self._prev()
        elif btn == self.b_next:
            self._next()

    def _paste(self):
        """Ctrl+V: take an image straight from the system clipboard."""
        if ImageGrab is None or not hasattr(ImageGrab, "grabclipboard"):
            self.toast.show("当前环境不支持读取剪贴板图片", "warn")
            return
        try:
            data = ImageGrab.grabclipboard()
        except Exception as exc:
            self.toast.show(f"读取剪贴板失败：{exc}", "error")
            return

        if isinstance(data, list):       # files copied in Explorer
            for p in data:
                if Path(str(p)).suffix.lower() in SUPPORTED_EXTS:
                    self._open(str(p))
                    return
            self.toast.show("剪贴板里没有图片文件", "warn")
            return

        if not isinstance(data, Image.Image):
            self.toast.show("剪贴板里没有图片 — 先截屏，再按 Ctrl+V", "warn")
            return

        img = data
        saved = self._save_paste(img) if PASTE_AUTOSAVE else ""
        if saved:
            folder = os.path.dirname(saved)
            self.file_list = build_file_list(folder)
            if saved in self.file_list:
                self.file_idx = self.file_list.index(saved)
            self._build_thumbs(folder)
        else:
            self.file_list = []
            self.file_idx = 0
            self._clear_thumbs()

        self.error_info = None
        self._last_fit_path = None       # force a fit even when path is empty
        self.loader.set_pil(img, saved)
        tail = f" → {os.path.basename(saved)}" if saved else "（仅内存）"
        self.toast.show(f"已粘贴 {img.width}×{img.height}{tail}", "ok")

    def _save_paste(self, img):
        try:
            base = os.path.dirname(
                sys.executable if getattr(sys, "frozen", False) else __file__)
            folder = os.path.join(base, PASTE_DIR_NAME)
            os.makedirs(folder, exist_ok=True)
            stem = time.strftime("截图_%Y%m%d_%H%M%S")
            path = os.path.join(folder, stem + ".png")
            i = 1
            while os.path.exists(path):
                path = os.path.join(folder, f"{stem}_{i}.png")
                i += 1
            out = img if img.mode in ("RGB", "RGBA", "L", "LA") else img.convert("RGBA")
            out.save(path)
            return path
        except Exception:
            return ""

    def _save_as(self):
        """Ctrl+S: save the current image under a name and folder of your choice."""
        source = self.loader.rotated_source()   # include any rotation applied
        if source is None:
            self.toast.show("先打开或粘贴一张图片再保存", "warn")
            return
        if self.loader.path and os.path.isfile(self.loader.path):
            default = self.loader.path       # dialog opens in the current folder
        else:
            default = time.strftime("截图_%Y%m%d_%H%M%S.png")
        try:
            path = pick_save_file(default)
        except Exception as exc:
            self.toast.show(f"保存对话框打开失败：{exc}", "error")
            return
        if not path:
            return
        try:
            fmt = save_image_to(source, path)
        except Exception as exc:
            self.toast.show(f"保存失败：{exc}", "error")
            return

        self.loader.path = path
        self.loader.format = fmt
        self._last_fit_path = path
        folder = os.path.dirname(path)
        self.file_list = build_file_list(folder)
        if path in self.file_list:
            self.file_idx = self.file_list.index(path)
        self._build_thumbs(folder)
        self.set_caption(f"RefLens — {os.path.basename(path)}")
        self.toast.show(f"已保存：{os.path.basename(path)}", "ok")

    def _open_dialog(self):
        try:
            path = pick_image_file()
            if path:
                self._open(path)
        except Exception as exc:
            self.loader.invalidate()
            self.error_info = ("无法打开图片", str(exc), "请检查文件与权限")
            self.toast.show(self.error_info[0], "error")

    def _open(self, path):
        path = str(path)
        self.error_info = None
        self._last_fit_path = ""
        if not os.path.isfile(path):
            self.loader.invalidate()
            self.error_info = ("无法打开图片", f"找不到文件：{os.path.basename(path)}",
                               "请确认文件仍然存在")
            self.toast.show(self.error_info[0], "error")
            return
        folder = os.path.dirname(path)
        if not self.file_list or os.path.dirname(self.file_list[0]) != folder:
            self.file_list = build_file_list(folder)
            self.file_idx = 0
            self._build_thumbs(folder)
        if path in self.file_list:
            self.file_idx = self.file_list.index(path)
        self.loader.load(path)

    def _next(self):
        if len(self.file_list) < 2:
            return
        self.file_idx = (self.file_idx + 1) % len(self.file_list)
        self._open(self.file_list[self.file_idx])

    def _prev(self):
        if len(self.file_list) < 2:
            return
        self.file_idx = (self.file_idx - 1) % len(self.file_list)
        self._open(self.file_list[self.file_idx])

    def _zoom(self, factor):
        if self.loader.pil_img:
            self.vp.zoom_at(self._cw() / 2, self._ch() / 2, factor)
            self._user_adjusted = True

    def _fit(self):
        if self.loader.pil_img:
            self.vp.fit(self.loader.iw, self.loader.ih, self._cw(), self._ch())
            self._user_adjusted = False

    def _zoom1(self):
        if self.loader.pil_img:
            self.vp.zoom = 1.0
            self.vp.ox = (self._cw() - self.loader.iw) / 2
            self.vp.oy = (self._ch() - self.loader.ih) / 2
            self._user_adjusted = True

    def _rotate(self):
        if not self.loader.rotate(90):
            self.toast.show("先打开一张图片再旋转", "warn")
            return
        self._last_fit_path = ""
        self.vp.fit(self.loader.iw, self.loader.ih, self._cw(), self._ch())
        self._user_adjusted = False
        self.toast.show(f"已顺时针旋转 90°（当前 {self.loader.rotation}°）", "ok")

    def _toggle_thumbs(self):
        self.thumbs_visible = not self.thumbs_visible
        self._refresh_geometry()
        self.toast.show("已显示缩略图（T 键隐藏，滚轮横向浏览）" if self.thumbs_visible
                        else "已隐藏缩略图", "info")

    def _toggle_fullscreen(self):
        try:
            self.set_fullscreen(not self.fullscreen)
        except Exception as exc:
            self.toast.show(f"无法切换全屏：{str(exc)[:48]}", "error")
            return
        self._refresh_geometry()
        self.toast.show("已进入全屏，按 Esc 或 F11 退出" if self.fullscreen
                        else "已退出全屏", "info")

    def _refresh_geometry(self):
        """Re-layout after the canvas area changes without a window resize."""
        self._relayout_btns()
        self._rebuild_checker()
        if self.loader.pil_img:
            self.vp.fit(self.loader.iw, self.loader.ih, self._cw(), self._ch())
            self._user_adjusted = False
        self._last_cw, self._last_ch = self._cw(), self._ch()


if __name__ == "__main__":
    pyglet.options["vsync"] = True
    win = ImageWindow()
    pyglet.app.run()
