from __future__ import annotations

from pathlib import Path
import ctypes
import sys
import tkinter as tk
from tkinter import ttk

COLORS: dict[str, str] = {
    "bg_root": "#050706",
    "bg_surface": "#0B0F0D",
    "bg_elevated": "#111815",
    "bg_elevated_hover": "#18241E",
    "bg_row_alt": "#0E1411",
    "bg_select": "#132B1E",
    "border": "#1C2A22",
    "border_hover": "#2A4436",
    "neon": "#00FF7F",
    "neon_hover": "#38FF9C",
    "neon_pressed": "#00CC66",
    "neon_dim": "#0D2B1C",
    "text_primary": "#F0F6F2",
    "text_secondary": "#8FA699",
    "text_muted": "#5B7064",
    "text_on_neon": "#041008",
    "cyan": "#00E5FF",
    "amber": "#FFB800",
    "amber_bg": "#241C08",
    "amber_border": "#4D3B0E",
    "danger": "#FF4D6A",
    "danger_bg": "#2B1017",
    "danger_hover": "#3D1620",
    "danger_border": "#662030",
}

FONTS = {
    "title": ("Segoe UI", 19, "bold"),
    "badge": ("Segoe UI Semibold", 8),
    "subtitle": ("Segoe UI", 10),
    "section": ("Segoe UI Semibold", 10),
    "body": ("Segoe UI", 10),
    "body_bold": ("Segoe UI Semibold", 10),
    "small": ("Segoe UI", 9),
    "small_bold": ("Segoe UI Semibold", 9),
    "mono": ("Consolas", 9),
    "empty_title": ("Segoe UI Semibold", 13),
    "empty_sub": ("Segoe UI", 10),
}


def resource_path(filename: str) -> Path:
    """Resolve bundled resource path for both source runs and PyInstaller one-file EXE."""
    base_dir = getattr(sys, "_MEIPASS", None)
    if base_dir:
        return Path(base_dir) / filename
    return Path(__file__).resolve().parent.parent.parent / filename


def enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _hex_to_colorref(hex_color: str) -> int:
    value = hex_color.lstrip("#")
    r = int(value[0:2], 16)
    g = int(value[2:4], 16)
    b = int(value[4:6], 16)
    return (b << 16) | (g << 8) | r


def apply_dark_titlebar(window: tk.Tk) -> None:
    """Apply Windows 10/11 dark DWM window frame colors matching the root background."""
    if sys.platform != "win32":
        return
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
        dwmapi = ctypes.windll.dwmapi

        # DWMWA_USE_IMMERSIVE_DARK_MODE (20)
        dark_mode = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            20,
            ctypes.byref(dark_mode),
            ctypes.sizeof(dark_mode),
        )

        # Windows 11 frame, caption, and caption text colors
        border_color = ctypes.c_int(_hex_to_colorref(COLORS["border"]))
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            34,
            ctypes.byref(border_color),
            ctypes.sizeof(border_color),
        )

        caption_color = ctypes.c_int(_hex_to_colorref(COLORS["bg_root"]))
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            35,
            ctypes.byref(caption_color),
            ctypes.sizeof(caption_color),
        )

        text_color = ctypes.c_int(_hex_to_colorref(COLORS["text_primary"]))
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            36,
            ctypes.byref(text_color),
            ctypes.sizeof(text_color),
        )
    except Exception:
        pass


def configure_ttk_styles(root: tk.Tk) -> None:
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(
        "Neon.Treeview",
        background=COLORS["bg_surface"],
        foreground=COLORS["text_primary"],
        fieldbackground=COLORS["bg_surface"],
        borderwidth=0,
        relief="flat",
        rowheight=34,
        font=FONTS["body"],
    )
    style.map(
        "Neon.Treeview",
        background=[("selected", COLORS["bg_select"])],
        foreground=[("selected", COLORS["neon"])],
    )

    style.configure(
        "Neon.Treeview.Heading",
        background=COLORS["bg_elevated"],
        foreground=COLORS["text_secondary"],
        borderwidth=0,
        relief="flat",
        padding=(10, 8),
        font=FONTS["small_bold"],
    )
    style.map(
        "Neon.Treeview.Heading",
        background=[("active", COLORS["bg_elevated_hover"])],
        foreground=[("active", COLORS["neon"])],
    )

    style.layout(
        "Neon.Treeview",
        [("Neon.Treeview.treearea", {"sticky": "nswe"})],
    )

    style.configure(
        "Neon.Vertical.TScrollbar",
        background=COLORS["bg_elevated"],
        troughcolor=COLORS["bg_surface"],
        bordercolor=COLORS["bg_surface"],
        arrowcolor=COLORS["text_muted"],
        darkcolor=COLORS["bg_elevated"],
        lightcolor=COLORS["bg_elevated"],
        relief="flat",
        width=10,
    )
    style.map(
        "Neon.Vertical.TScrollbar",
        background=[
            ("active", COLORS["border_hover"]),
            ("pressed", COLORS["neon_dim"]),
        ],
        arrowcolor=[("active", COLORS["neon"])],
    )

    style.configure(
        "Neon.TCheckbutton",
        background=COLORS["bg_surface"],
        foreground=COLORS["text_secondary"],
        indicatorbackground=COLORS["bg_elevated"],
        indicatorforeground=COLORS["neon"],
        indicatorrelief="flat",
        indicatordiameter=15,
        indicatormargin=4,
        font=FONTS["small"],
        focuscolor=COLORS["bg_surface"],
    )
    style.map(
        "Neon.TCheckbutton",
        background=[("active", COLORS["bg_surface"])],
        foreground=[
            ("selected", COLORS["text_primary"]),
            ("active", COLORS["text_primary"]),
        ],
        indicatorbackground=[
            ("selected", COLORS["neon_dim"]),
            ("active", COLORS["bg_elevated_hover"]),
        ],
        indicatorforeground=[("selected", COLORS["neon"])],
    )

    style.configure(
        "Neon.TSpinbox",
        fieldbackground=COLORS["bg_elevated"],
        background=COLORS["bg_elevated"],
        foreground=COLORS["text_primary"],
        arrowcolor=COLORS["neon"],
        bordercolor=COLORS["border"],
        lightcolor=COLORS["border"],
        darkcolor=COLORS["border"],
        insertcolor=COLORS["neon"],
        padding=(6, 3),
        font=FONTS["small_bold"],
    )
    style.map(
        "Neon.TSpinbox",
        bordercolor=[("focus", COLORS["neon"])],
        fieldbackground=[("disabled", COLORS["bg_root"])],
        foreground=[("disabled", COLORS["text_muted"])],
    )
