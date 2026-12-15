# -*- coding: utf-8 -*-
"""
TaskFlow — портативный блокнот-задачник (Python 3, tkinter).
TaskFlow Notes. Версия 18.0.
Автор / Author: Information Security Specialist, Y. V. Kholostykh (GitHub: github.com/yvkholostykh)
"""

import os
import sys
import subprocess
import shutil


def _relaunch_detached():
    if os.environ.get("TASKFLOW_PY") == "1":
        return
    if getattr(sys, "frozen", False):
        return
    if sys.executable.lower().endswith("pythonw.exe"):
        return
    base = os.path.dirname(os.path.abspath(__file__))
    if os.path.basename(base) == "__pycache__":
        base = os.path.dirname(base)
    env = dict(os.environ)
    env["TASKFLOW_PY"] = "1"
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.Popen(
            [sys.executable, os.path.abspath(__file__)],
            env=env, cwd=base, creationflags=flags, close_fds=True,
        )
    except Exception:
        pass
    sys.exit(0)


if __name__ == "__main__":
    _relaunch_detached()

import sqlite3
import traceback
from datetime import datetime, timedelta
import tkinter as tk
from tkinter import colorchooser, messagebox, filedialog
import json
import urllib.request
import urllib.error
import threading
import queue

APP_TITLE = "TaskFlow"
APP_SUBTITLE = "TaskFlow Notes"
VERSION = "18.0"
AUTHOR = "Information Security Specialist, Y. V. Kholostykh (GitHub: github.com/yvkholostykh)"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
if os.path.basename(APP_DIR) == "__pycache__":
    APP_DIR = os.path.dirname(APP_DIR)
DB_PATH = os.path.join(APP_DIR, "notes.db")
LOG_PATH = os.path.join(APP_DIR, "errors.log")
LIBS_DIR = os.path.join(APP_DIR, "libs")
LOG_MAX_SIZE = 1_000_000

OPTIONAL_LIBS = {
    "caldav": ("caldav", "CalDAV-синхронизация календаря"),
    "requests": ("requests", "WebDAV/JSON-синхронизация заметок"),
}

DEPENDENCIES = {
    "caldav": ["caldav", "icalendar", "lxml", "pytz", "tzlocal", "vobject",
               "urllib3", "recurring_ical_events"],
    "requests": ["requests", "urllib3", "certifi", "charset_normalizer", "idna"],
}


def _safe_print(*args, **kwargs):
    out = sys.stdout
    if out is not None:
        try:
            print(*args, **kwargs)
        except Exception:
            pass


def _rotate_log_if_needed():
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > LOG_MAX_SIZE:
            backup = LOG_PATH + ".1"
            if os.path.exists(backup):
                os.remove(backup)
            os.rename(LOG_PATH, backup)
    except Exception:
        pass


def log_error(where, exc):
    try:
        _rotate_log_if_needed()
        tb = traceback.extract_tb(exc.__traceback__) if getattr(exc, "__traceback__", None) else []
        line = tb[-1].lineno if tb else 0
        fname = tb[-1].filename if tb else ""
        with open(LOG_PATH, "a", encoding="utf-8", errors="replace") as f:
            f.write("[%s] [TaskFlow] %s: %s\n" % (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"), where, exc))
            f.write(" | файл %s, строка %s\n" % (fname, line))
            f.write(traceback.format_exc())
            f.write("-" * 60 + "\n")
    except Exception:
        pass


def read_errors():
    try:
        with open(LOG_PATH, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def _remove_pkg_dir(pkg):
    try:
        if not os.path.isdir(LIBS_DIR):
            return
        names = [pkg] + DEPENDENCIES.get(pkg, [])
        for name in names:
            name_low = name.replace("-", "_").lower()
            for entry in os.listdir(LIBS_DIR):
                e_low = entry.lower()
                if (e_low == name_low or e_low.startswith(name_low + ".")
                        or e_low == name_low + ".py"):
                    path = os.path.join(LIBS_DIR, entry)
                    if os.path.isdir(path):
                        shutil.rmtree(path, ignore_errors=True)
                    else:
                        try:
                            os.remove(path)
                        except Exception:
                            pass
    except Exception:
        pass


def ensure_libs_with_progress(root=None):
    import importlib
    missing = []
    for mod, (pkg, purpose) in OPTIONAL_LIBS.items():
        try:
            importlib.import_module(mod)
        except Exception:
            missing.append((mod, pkg, purpose))

    win = None
    lbl = None
    bar = None
    if root is not None:
        try:
            root.update_idletasks()
            root.update()
        except Exception:
            pass
        win = tk.Toplevel(root)
        win.title("TaskFlow — Проверка библиотек")
        win.geometry("480x200")
        win.configure(bg="#1e1e1e")
        win.transient(root)
        try:
            win.attributes("-topmost", True)
        except Exception:
            pass
        lbl = tk.Label(win, text="Проверка библиотек…", bg="#1e1e1e", fg="#ffffff",
                       font=("DejaVu Sans", 10), anchor="w", justify="left")
        lbl.pack(fill="x", padx=12, pady=(12, 6))
        bar = tk.Canvas(win, height=18, bg="#2a2a2a", highlightthickness=0)
        bar.pack(fill="x", padx=12, pady=6)
        try:
            win.update()
            root.update()
        except Exception:
            pass

    def _set_progress(text, frac):
        if win is None:
            return
        try:
            lbl.config(text=text)
            bar.delete("all")
            w = bar.winfo_width() or 440
            bar.create_rectangle(0, 0, int(w * frac), 18, fill="#367bf0", outline="")
            bar.create_rectangle(0, 0, w, 18, outline="#444444")
            win.update_idletasks()
            win.update()
            root.update_idletasks()
            root.update()
        except Exception:
            pass

    if not missing:
        _set_progress("Все библиотеки установлены.", 1.0)
        if win is not None:
            try:
                win.after(800, win.destroy)
            except Exception:
                pass
        return

    os.makedirs(LIBS_DIR, exist_ok=True)
    if LIBS_DIR not in sys.path:
        sys.path.insert(0, LIBS_DIR)
    for mod, pkg, purpose in missing:
        _remove_pkg_dir(pkg)
    total = len(missing)
    for i, (mod, pkg, purpose) in enumerate(missing, 1):
        frac = (i - 1) / total
        _set_progress("Скачивается: %s (%s)…" % (pkg, purpose), frac)
        try:
            _rotate_log_if_needed()
            with open(LOG_PATH, "a", encoding="utf-8", errors="replace") as f:
                f.write("[%s] [TaskFlow] [libs] install %s (%s)\n" % (
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S"), pkg, purpose))
        except Exception:
            pass
        rc = 1
        try:
            p = subprocess.Popen(
                [sys.executable, "-m", "pip", "install", "--target", LIBS_DIR,
                 "--upgrade", "--no-cache-dir", pkg],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1,
            )
            for line in p.stdout:
                line = line.strip()
                if not line:
                    continue
                if ("Downloading" in line or "Collecting" in line
                        or "Installing" in line or "Building" in line):
                    _set_progress("%s: %s" % (pkg, line[:70]), frac)
            p.wait()
            try:
                p.stdout.close()
            except Exception:
                pass
            rc = p.returncode
        except FileNotFoundError as e:
            log_error("ensure_libs", e)
            continue
        if rc != 0:
            log_error("ensure_libs", RuntimeError("pip failed for %s" % pkg))
            continue
        _set_progress("Установлена: %s" % pkg, i / total)
    try:
        importlib.invalidate_caches()
    except Exception:
        pass
    _set_progress("Готово.", 1.0)
    if win is not None:
        try:
            win.after(800, win.destroy)
        except Exception:
            pass


def ensure_libs():
    ensure_libs_with_progress(None)


# ---------------------------------------------------------------------------
# Цветовые утилиты
# ---------------------------------------------------------------------------
def _norm_hex(s):
    s = (s or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    return "#" + s


def _rgb(h):
    h = _norm_hex(h).lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v))) for v in rgb)


def _lum(rgb):
    r, g, b = rgb
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(bg, color):
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    la = lin(_lum(_rgb(bg)))
    lb = lin(_lum(_rgb(color)))
    hi = max(la, lb)
    lo = min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _readable(bg, color):
    target = 4.5
    if _contrast(bg, color) >= target:
        return color
    r, g, b = _rgb(color)
    dark = _lum(_rgb(bg)) > 128
    step = -6 if dark else 6
    for _ in range(40):
        r = max(0, min(255, r + step))
        g = max(0, min(255, g + step))
        b = max(0, min(255, b + step))
        c = _hex((r, g, b))
        if _contrast(bg, c) >= target:
            return c
    return "#ffffff" if dark else "#000000"


def _blend(c1, c2, t):
    r1, g1, b1 = _rgb(c1)
    r2, g2, b2 = _rgb(c2)
    return _hex((r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t))


# ---------------------------------------------------------------------------
# Палитры и стили ОС
# ---------------------------------------------------------------------------
THEMES = {
    "win11": {
        "panel": "#f3f3f3", "row_alt": "#ffffff", "row_hover": "#eaeaea",
        "fg": "#1a1a1a", "muted": "#605e5c", "accent": "#0067c0",
        "accent_fg": "#ffffff", "border": "#d6d5d3",
        "entry_bg": "#ffffff", "entry_fg": "#1a1a1a",
        "tab_bg": "#e8e8e8", "tab_active": "#0067c0", "tab_active_fg": "#ffffff",
        "title_bg": "#e6e6e6", "title_fg": "#1a1a1a",
        "status_bg": "#e6e6e6", "status_fg": "#605e5c",
        "checkbox_bg": "#ffffff", "checkbox_done": "#0067c0",
        "done_fg": "#999999",
    },
    "win11-dark": {
        "panel": "#202020", "row_alt": "#2b2b2b", "row_hover": "#353535",
        "fg": "#ffffff", "muted": "#a0a0a0", "accent": "#4cc2ff",
        "accent_fg": "#000000", "border": "#3c3c3c",
        "entry_bg": "#2d2d2d", "entry_fg": "#ffffff",
        "tab_bg": "#2a2a2a", "tab_active": "#4cc2ff", "tab_active_fg": "#000000",
        "title_bg": "#1c1c1c", "title_fg": "#ffffff",
        "status_bg": "#1c1c1c", "status_fg": "#a0a0a0",
        "checkbox_bg": "#2d2d2d", "checkbox_done": "#4cc2ff",
        "done_fg": "#707070",
    },
    "win11-notes": {
        "panel": "#faf9f8", "row_alt": "#ffffff", "row_hover": "#f0f0f0",
        "fg": "#000000", "muted": "#605e5c", "accent": "#7719aa",
        "accent_fg": "#ffffff", "border": "#d6d5d3",
        "entry_bg": "#ffffff", "entry_fg": "#000000",
        "tab_bg": "#e9e8e7", "tab_active": "#7719aa", "tab_active_fg": "#ffffff",
        "title_bg": "#f4ecfb", "title_fg": "#000000",
        "status_bg": "#f4ecfb", "status_fg": "#605e5c",
        "checkbox_bg": "#ffffff", "checkbox_done": "#7719aa",
        "done_fg": "#999999",
    },
    "win11-notes-dark": {
        "panel": "#1f1b24", "row_alt": "#28222e", "row_hover": "#322a3a",
        "fg": "#f0e8f8", "muted": "#a898b8", "accent": "#b98bd6",
        "accent_fg": "#ffffff", "border": "#3f3548",
        "entry_bg": "#2a2432", "entry_fg": "#f0e8f8",
        "tab_bg": "#241e2a", "tab_active": "#b98bd6", "tab_active_fg": "#ffffff",
        "title_bg": "#181420", "title_fg": "#f0e8f8",
        "status_bg": "#181420", "status_fg": "#a898b8",
        "checkbox_bg": "#2a2432", "checkbox_done": "#b98bd6",
        "done_fg": "#6a5a78",
    },
    "macos": {
        "panel": "#ececec", "row_alt": "#ffffff", "row_hover": "#e0e0e0",
        "fg": "#1d1d1f", "muted": "#6e6e73", "accent": "#007aff",
        "accent_fg": "#ffffff", "border": "#c8c8cc",
        "entry_bg": "#ffffff", "entry_fg": "#1d1d1f",
        "tab_bg": "#dcdcdc", "tab_active": "#007aff", "tab_active_fg": "#ffffff",
        "title_bg": "#d4d4d8", "title_fg": "#1d1d1f",
        "status_bg": "#d4d4d8", "status_fg": "#6e6e73",
        "checkbox_bg": "#ffffff", "checkbox_done": "#007aff",
        "done_fg": "#a0a0a5",
    },
    "macos-dark": {
        "panel": "#1e1e1e", "row_alt": "#2a2a2a", "row_hover": "#353535",
        "fg": "#f5f5f7", "muted": "#98989d", "accent": "#0a84ff",
        "accent_fg": "#ffffff", "border": "#3a3a3c",
        "entry_bg": "#2c2c2e", "entry_fg": "#f5f5f7",
        "tab_bg": "#252527", "tab_active": "#0a84ff", "tab_active_fg": "#ffffff",
        "title_bg": "#1a1a1c", "title_fg": "#f5f5f7",
        "status_bg": "#1a1a1c", "status_fg": "#98989d",
        "checkbox_bg": "#2c2c2e", "checkbox_done": "#0a84ff",
        "done_fg": "#6a6a6e",
    },
    "kali-dark": {
        "panel": "#1a1a1a", "row_alt": "#222222", "row_hover": "#2a2a2a",
        "fg": "#e0e0e0", "muted": "#8a8a8a", "accent": "#367bf0",
        "accent_fg": "#ffffff", "border": "#333333",
        "entry_bg": "#252525", "entry_fg": "#e0e0e0",
        "tab_bg": "#1f1f1f", "tab_active": "#367bf0", "tab_active_fg": "#ffffff",
        "title_bg": "#141414", "title_fg": "#e0e0e0",
        "status_bg": "#141414", "status_fg": "#8a8a8a",
        "checkbox_bg": "#252525", "checkbox_done": "#367bf0",
        "done_fg": "#6a6a6a",
    },
    "kali-light": {
        "panel": "#f5f5f5", "row_alt": "#ffffff", "row_hover": "#eaeaea",
        "fg": "#1a1a1a", "muted": "#666666", "accent": "#367bf0",
        "accent_fg": "#ffffff", "border": "#cccccc",
        "entry_bg": "#ffffff", "entry_fg": "#1a1a1a",
        "tab_bg": "#e8e8e8", "tab_active": "#367bf0", "tab_active_fg": "#ffffff",
        "title_bg": "#e0e0e0", "title_fg": "#1a1a1a",
        "status_bg": "#e0e0e0", "status_fg": "#666666",
        "checkbox_bg": "#ffffff", "checkbox_done": "#367bf0",
        "done_fg": "#999999",
    },
    "kali-purple": {
        "panel": "#1a1625", "row_alt": "#221d30", "row_hover": "#2a243a",
        "fg": "#e8e0f0", "muted": "#9b8fb0", "accent": "#9b59b6",
        "accent_fg": "#ffffff", "border": "#3a3050",
        "entry_bg": "#252038", "entry_fg": "#e8e0f0",
        "tab_bg": "#1f1a2e", "tab_active": "#9b59b6", "tab_active_fg": "#ffffff",
        "title_bg": "#141020", "title_fg": "#e8e0f0",
        "status_bg": "#141020", "status_fg": "#9b8fb0",
        "checkbox_bg": "#252038", "checkbox_done": "#9b59b6",
        "done_fg": "#6a5a80",
    },
    "ubuntu": {
        "panel": "#f7f7f7", "row_alt": "#ffffff", "row_hover": "#ebebeb",
        "fg": "#3d3d3d", "muted": "#8c8c8c", "accent": "#e95420",
        "accent_fg": "#ffffff", "border": "#cdcdcd",
        "entry_bg": "#ffffff", "entry_fg": "#3d3d3d",
        "tab_bg": "#e6e6e6", "tab_active": "#e95420", "tab_active_fg": "#ffffff",
        "title_bg": "#3d3d3d", "title_fg": "#ffffff",
        "status_bg": "#3d3d3d", "status_fg": "#d0d0d0",
        "checkbox_bg": "#ffffff", "checkbox_done": "#e95420",
        "done_fg": "#a0a0a0",
    },
    "ubuntu-dark": {
        "panel": "#2c2c2c", "row_alt": "#383838", "row_hover": "#454545",
        "fg": "#f0f0f0", "muted": "#a0a0a0", "accent": "#e95420",
        "accent_fg": "#ffffff", "border": "#4a4a4a",
        "entry_bg": "#3a3a3a", "entry_fg": "#f0f0f0",
        "tab_bg": "#303030", "tab_active": "#e95420", "tab_active_fg": "#ffffff",
        "title_bg": "#1e1e1e", "title_fg": "#f0f0f0",
        "status_bg": "#1e1e1e", "status_fg": "#a0a0a0",
        "checkbox_bg": "#3a3a3a", "checkbox_done": "#e95420",
        "done_fg": "#707070",
    },
    "gnome": {
        "panel": "#f6f5f4", "row_alt": "#ffffff", "row_hover": "#ebebeb",
        "fg": "#2e3436", "muted": "#77767b", "accent": "#3584e4",
        "accent_fg": "#ffffff", "border": "#cdc7c2",
        "entry_bg": "#ffffff", "entry_fg": "#2e3436",
        "tab_bg": "#e8e8e8", "tab_active": "#3584e4", "tab_active_fg": "#ffffff",
        "title_bg": "#e0e0e0", "title_fg": "#2e3436",
        "status_bg": "#e0e0e0", "status_fg": "#77767b",
        "checkbox_bg": "#ffffff", "checkbox_done": "#3584e4",
        "done_fg": "#999999",
    },
    "gnome-dark": {
        "panel": "#242424", "row_alt": "#303030", "row_hover": "#3a3a3a",
        "fg": "#ffffff", "muted": "#9a9a9a", "accent": "#3584e4",
        "accent_fg": "#ffffff", "border": "#404040",
        "entry_bg": "#303030", "entry_fg": "#ffffff",
        "tab_bg": "#2a2a2a", "tab_active": "#3584e4", "tab_active_fg": "#ffffff",
        "title_bg": "#1a1a1a", "title_fg": "#ffffff",
        "status_bg": "#1a1a1a", "status_fg": "#9a9a9a",
        "checkbox_bg": "#303030", "checkbox_done": "#3584e4",
        "done_fg": "#6a6a6a",
    },
    "kde": {
        "panel": "#eff0f1", "row_alt": "#ffffff", "row_hover": "#e3e5e7",
        "fg": "#232629", "muted": "#7a7c7e", "accent": "#3daee9",
        "accent_fg": "#ffffff", "border": "#bdc3c7",
        "entry_bg": "#ffffff", "entry_fg": "#232629",
        "tab_bg": "#e0e2e4", "tab_active": "#3daee9", "tab_active_fg": "#ffffff",
        "title_bg": "#d6d9dc", "title_fg": "#232629",
        "status_bg": "#d6d9dc", "status_fg": "#7a7c7e",
        "checkbox_bg": "#ffffff", "checkbox_done": "#3daee9",
        "done_fg": "#a0a0a0",
    },
    "kde-dark": {
        "panel": "#232629", "row_alt": "#2d3033", "row_hover": "#383c40",
        "fg": "#eff0f1", "muted": "#9a9c9e", "accent": "#3daee9",
        "accent_fg": "#ffffff", "border": "#3f4347",
        "entry_bg": "#2d3033", "entry_fg": "#eff0f1",
        "tab_bg": "#282b2e", "tab_active": "#3daee9", "tab_active_fg": "#ffffff",
        "title_bg": "#1a1c1e", "title_fg": "#eff0f1",
        "status_bg": "#1a1c1e", "status_fg": "#9a9c9e",
        "checkbox_bg": "#2d3033", "checkbox_done": "#3daee9",
        "done_fg": "#6a6c6e",
    },
    "win10": {
        "panel": "#f0f0f0", "row_alt": "#ffffff", "row_hover": "#e6e6e6",
        "fg": "#000000", "muted": "#666666", "accent": "#0078d7",
        "accent_fg": "#ffffff", "border": "#cccccc",
        "entry_bg": "#ffffff", "entry_fg": "#000000",
        "tab_bg": "#e0e0e0", "tab_active": "#0078d7", "tab_active_fg": "#ffffff",
        "title_bg": "#d0d0d0", "title_fg": "#000000",
        "status_bg": "#d0d0d0", "status_fg": "#666666",
        "checkbox_bg": "#ffffff", "checkbox_done": "#0078d7",
        "done_fg": "#999999",
    },
    "win10-dark": {
        "panel": "#1e1e1e", "row_alt": "#2a2a2a", "row_hover": "#343434",
        "fg": "#ffffff", "muted": "#a0a0a0", "accent": "#0078d7",
        "accent_fg": "#ffffff", "border": "#3a3a3a",
        "entry_bg": "#2d2d2d", "entry_fg": "#ffffff",
        "tab_bg": "#252525", "tab_active": "#0078d7", "tab_active_fg": "#ffffff",
        "title_bg": "#1a1a1a", "title_fg": "#ffffff",
        "status_bg": "#1a1a1a", "status_fg": "#a0a0a0",
        "checkbox_bg": "#2d2d2d", "checkbox_done": "#0078d7",
        "done_fg": "#707070",
    },
}

OS_STYLES = {
    "win11": {"radius": 8, "accent_line": True, "titlebar": "fluent"},
    "win11-dark": {"radius": 8, "accent_line": True, "titlebar": "fluent"},
    "win11-notes": {"radius": 8, "accent_line": True, "titlebar": "fluent"},
    "win11-notes-dark": {"radius": 8, "accent_line": True, "titlebar": "fluent"},
    "macos": {"radius": 12, "accent_line": False, "titlebar": "mac"},
    "macos-dark": {"radius": 12, "accent_line": False, "titlebar": "mac"},
    "kali-dark": {"radius": 4, "accent_line": True, "titlebar": "xfce"},
    "kali-light": {"radius": 4, "accent_line": True, "titlebar": "xfce"},
    "kali-purple": {"radius": 4, "accent_line": True, "titlebar": "xfce"},
    "ubuntu": {"radius": 6, "accent_line": False, "titlebar": "yaru"},
    "ubuntu-dark": {"radius": 6, "accent_line": False, "titlebar": "yaru"},
    "gnome": {"radius": 10, "accent_line": False, "titlebar": "adwaita"},
    "gnome-dark": {"radius": 10, "accent_line": False, "titlebar": "adwaita"},
    "kde": {"radius": 4, "accent_line": False, "titlebar": "breeze"},
    "kde-dark": {"radius": 4, "accent_line": False, "titlebar": "breeze"},
    "win10": {"radius": 0, "accent_line": False, "titlebar": "win10"},
    "win10-dark": {"radius": 0, "accent_line": False, "titlebar": "win10"},
}

THEME_LABELS = {
    "ru": {
        "win11": "Windows 11 (светлая)",
        "win11-dark": "Windows 11 (тёмная)",
        "win11-notes": "TaskFlow Notes (светлая)",
        "win11-notes-dark": "TaskFlow Notes (тёмная)",
        "macos": "macOS (светлая)",
        "macos-dark": "macOS (тёмная)",
        "kali-dark": "Kali Dark",
        "kali-light": "Kali Light",
        "kali-purple": "Kali Purple",
        "ubuntu": "Ubuntu (светлая)",
        "ubuntu-dark": "Ubuntu (тёмная)",
        "gnome": "GNOME (светлая)",
        "gnome-dark": "GNOME (тёмная)",
        "kde": "KDE (светлая)",
        "kde-dark": "KDE (тёмная)",
        "win10": "Windows 10 (светлая)",
        "win10-dark": "Windows 10 (тёмная)",
    },
    "en": {
        "win11": "Windows 11 (light)",
        "win11-dark": "Windows 11 (dark)",
        "win11-notes": "TaskFlow Notes (light)",
        "win11-notes-dark": "TaskFlow Notes (dark)",
        "macos": "macOS (light)",
        "macos-dark": "macOS (dark)",
        "kali-dark": "Kali Dark",
        "kali-light": "Kali Light",
        "kali-purple": "Kali Purple",
        "ubuntu": "Ubuntu (light)",
        "ubuntu-dark": "Ubuntu (dark)",
        "gnome": "GNOME (light)",
        "gnome-dark": "GNOME (dark)",
        "kde": "KDE (light)",
        "kde-dark": "KDE (dark)",
        "win10": "Windows 10 (light)",
        "win10-dark": "Windows 10 (dark)",
    },
}

FONT_FAMILIES = [
    "DejaVu Sans", "Liberation Sans", "Noto Sans", "Cantarell",
    "Segoe UI", "Arial", "Verdana", "Tahoma", "Consolas", "Courier New",
]

DEFAULTS = {
    "theme": "win11-notes",
    "font_family": "DejaVu Sans",
    "task_font_size": "11",
    "scale": "100",
    "lang": "ru",
    "numbering": "none",
    "cb_form": "round",
    "cb_mark": "check",
    "bg_color": "",
    "alpha": "1.0",
    "autorun": "0",
    "menu_fg": "",
    "task_fg": "",
    "task_done_fg": "",
}

TABS = ["active", "done", "arch", "all"]

# ---------------------------------------------------------------------------
# Локализация
# ---------------------------------------------------------------------------
I18N = {
    "ru": {
        "app_title": "TaskFlow", "active": "Активные", "tab_done": "Выполнено",
        "tab_arch": "В архиве", "tab_all": "Просмотр", "ph_new": "Новая задача…",
        "add": "Добавить", "font": "Шрифт", "size": "Размер текста задач",
        "scale": "Масштаб", "theme": "Тема", "lang": "Язык", "numbering": "Нумерация",
        "num_none": "Нет", "num_num": "1. 2. 3.", "num_alpha": "a) b) c)",
        "num_roman": "I. II. III.", "num_bullet": "Буллеты",
        "cb_form": "Форма чекбоксов", "cb_mark": "Значок чекбоксов",
        "form_square": "Квадрат", "form_round": "Скруглённый", "form_circle": "Круглый",
        "mark_check": "Галочка", "mark_heart": "Сердечко", "mark_star": "Звезда",
        "mark_cross": "Крестик", "bg_color": "Цвет фона…", "autorun": "Автозапуск",
        "on": "вкл", "off": "выкл", "sync": "Синхронизировать",
        "sync_status": "Синхронизация: локальная база актуальна.",
        "sync_info": "Автосинхронизация с облаками — см. файл Инструкция_синхронизации.md",
        "calendar": "Календарь", "copy_notes": "Копировать заметки",
        "copy_errors": "Копировать ошибки", "about": "О программе",
        "close_panel": "Закрыть панель", "empty_list": "Задач пока нет.",
        "edit": "Изменить", "subtask": "Подзадача", "to_archive": "В архив",
        "restore": "Вернуть", "delete": "Удалить", "select_all": "Выбрать все",
        "menu_rename": "Переименовать", "menu_add_sub": "Добавить подзадачу",
        "msg_ar_on": "Автозапуск включён (запись в реестре добавлена).",
        "msg_ar_off": "Автозапуск выключен.",
        "msg_ar_nonwin": "Автозапуск доступен только в Windows.",
        "msg_copied": "Скопировано в буфер обмена.",
        "msg_no_errors": "Журнал ошибок пуст — ошибок нет.",
        "msg_err_logged": "Ошибка записана в errors.log.",
        "msg_deleted": "Удалено.",
        "cal_title": "Добавить событие", "cal_add": "Событие на выбранный день…",
        "cal_ph": "Текст события…", "cal_no_items": "На этот день ничего нет.",
        "cal_tasks_hdr": "Задачи и события:",
        "about_text": (
            "TaskFlow — портативный блокнот-задачник.\n"
            "TaskFlow Notes\n\n"
            "Автор / Author: Information Security Specialist,\n"
            "Y. V. Kholostykh (GitHub: github.com/yvkholostykh)\n"
            "Версия / Version: %s" % VERSION
        ),
        "msg_fontok": "Шрифт изменён.",
        "cal_bad_date": "Неверный формат даты. Используйте YYYY-MM-DD.",
        "reset_ui": "Сбросить настройки интерфейса",
        "reset_ui_done": "Настройки интерфейса сброшены.",
        "menu_fg": "Цвет шрифта меню…",
        "task_fg": "Цвет шрифта задач…",
        "task_done_fg": "Цвет выполненных задач…",
        "sync_menu": "Синхронизация",
        "sync_yandex": "Яндекс",
        "sync_mail": "Mail.ru",
        "sync_google": "Google",
        "sync_outlook": "Outlook",
        "sync_exchange": "Exchange",
        "sync_api": "По API…",
        "sync_config_title": "Настройка синхронизации: %s",
        "sync_url": "URL",
        "sync_token": "Токен / пароль",
        "sync_login": "Логин",
        "sync_saved": "Параметры синхронизации сохранены.",
        "sync_not_impl": "Сетевая синхронизация не реализована; параметры сохранены.",
        "paste_tasks": "Вставить задачи",
        "paste_done": "Вставлено задач: %d",
        "paste_empty": "Буфер обмена пуст.",
        "task_font": "Шрифт задачи",
        "task_bold": "Жирный",
        "task_italic": "Курсив",
        "task_color": "Цвет текста задачи…",
        "task_reset_font": "Сбросить шрифт задачи",
        "sync_cal": "Синхронизировать календарь (CalDAV)",
        "sync_notes_webdav": "Синхронизировать заметки (WebDAV)",
        "sync_notes_json": "Загрузить заметки по URL (JSON)",
        "sync_configure": "Настроить…",
        "sync_fill_fields": "Заполните URL, логин и пароль приложения.",
        "sync_need_caldav": "Библиотека caldav не установлена.\nУстановите: pip install caldav",
        "sync_need_requests": "Библиотека requests не установлена.\nУстановите: pip install requests",
        "sync_cal_done": "Синхронизировано событий: %d",
        "sync_notes_done": "Заметки выгружены.",
        "sync_notes_loaded": "Загружено заметок: %d",
        "sync_error": "Ошибка синхронизации: %s",
        "sync_cal_no_calendars": "Календари не найдены.",
        "sync_webdav_error": "Ошибка WebDAV: HTTP %s",
        "sync_need_url": "Укажите URL.",
        "search": "Поиск…",
        "search_title": "Поиск задач",
        "search_prompt": "Введите текст для поиска:",
        "search_no_results": "Ничего не найдено.",
        "search_results": "Найдено задач: %d",
        "export_json": "Экспорт JSON…",
        "export_md": "Экспорт Markdown…",
        "import_json": "Импорт JSON…",
        "export_ics": "Экспорт событий (.ics)…",
        "import_ics": "Импорт событий (.ics)…",
        "export_done": "Экспортировано: %d",
        "import_done": "Импортировано: %d",
        "import_error": "Ошибка импорта: %s",
        "stats": "Статистика",
        "stats_title": "Статистика",
        "stats_total": "Всего задач: %d",
        "stats_active": "Активных: %d",
        "stats_done": "Выполнено: %d",
        "stats_arch": "В архиве: %d",
        "stats_7d": "Выполнено за 7 дней: %d",
        "stats_30d": "Выполнено за 30 дней: %d",
        "sync_bg_started": "Синхронизация запущена",
        "sync_bg_done": "Синхронизация завершена.",
        "sync_bg_error": "Ошибка синхронизации: %s",
        "sync_webdav_bidir_done": "Двусторонняя синхронизация: +%d / -%d",
        "sync_cal_write_done": "Записано событий в календарь: %d",
        "errors": "Ошибки…",
        "errors_title": "Журнал ошибок",
        "errors_clear": "Очистить",
        "errors_copy": "Копировать",
        "errors_cleared": "Журнал ошибок очищен.",
        "files_info_title": "Создаваемые файлы",
        "files_info": (
            "TaskFlow создаёт следующие файлы рядом с собой:\n\n"
            "• notes.db — база задач и событий (SQLite)\n"
            "• errors.log — журнал ошибок\n"
            "• errors.log.1 — резервная копия журнала (при ротации)\n"
            "• libs/ — папка для установленных библиотек\n\n"
            "Папка программы: %s" % APP_DIR
        ),
        "archive_all": "Архивировать все",
        "restore_all": "Вернуть все",
        "check_updates": "Проверить обновления",
        "update_found": "Доступна версия %s (у вас %s)",
        "update_latest": "У вас последняя версия.",
        "update_error": "Не удалось проверить: %s",
        "delete_forever": "Удалить навсегда",
        "delete_done_all": "Удалить все выполненные",
        "clear_archive": "Очистить архив",
        "confirm_delete_forever": "Удалить задачу и все подзадачи безвозвратно?",
        "confirm_delete_done": "Удалить все выполненные задачи?",
        "confirm_clear_archive": "Удалить все задачи из архива?",
        "help": "Справка",
        "help_title": "Справка — TaskFlow",
        "help_text": (
            "TASKFLOW — портативный блокнот-задачник\n"
            "TaskFlow Notes\n"
            "Версия %s\n\n"
            "ОСНОВНЫЕ ВОЗМОЖНОСТИ\n"
            "• Задачи с чекбоксами: квадратные, скруглённые, круглые.\n"
            "• Значки: галочка, сердечко, звезда, крестик.\n"
            "• Подзадачи с отступами; выполнение и архивация — каскадом.\n"
            "• Вкладки: Активные, Выполнено, В архиве, Просмотр — со счётчиками.\n"
            "• 17 тем оформления: Windows 11, Windows 10, macOS, Kali, Ubuntu, GNOME, KDE.\n"
            "• Нумерация: нет, 1. 2. 3., a) b) c), I. II. III., буллеты.\n"
            "• Безрамочное окно с перетаскиванием за заголовок и ресайзом за края.\n"
            "• Прозрачность: кнопка «◐» в заголовке (циклический перебор).\n"
            "• Календарь с сеткой месяца, точками у занятых дней и списком дня.\n"
            "• Поиск, статистика, экспорт/импорт JSON, Markdown, .ics.\n"
            "• Синхронизация: Яндекс, Mail.ru (CalDAV/WebDAV), Google, Outlook, Exchange, API.\n"
            "• Автозапуск с Windows 11 (реестр HKCU).\n\n"
            "ГОРЯЧИЕ КЛАВИШИ\n"
            "• Ctrl+N — фокус в поле ввода новой задачи\n"
            "• Ctrl+F — поиск задач\n"
            "• Ctrl+S — синхронизация\n"
            "• Ctrl+E — экспорт JSON\n"
            "• Ctrl+I — импорт JSON\n"
            "• Ctrl+Shift+S — статистика\n"
            "• Alt+1..4 — переключение вкладок\n"
            "• Space — переключить выполнение выделенной задачи\n"
            "• Delete — удалить выделенную задачу\n"
            "• F2 — переименовать выделенную задачу\n"
            "• Escape — закрыть окно\n\n"
            "ПРАВАЯ КНОПКА МЫШИ\n"
            "• По окну — панель со всеми кнопками и настройками.\n"
            "• По задаче — контекстное меню: переименовать, подзадача, шрифт,\n"
            "  жирный, курсив, цвет, сбросить шрифт, архив, вернуть, удалить.\n"
            "• По панели — закрыть панель.\n\n"
            "СИНХРОНИЗАЦИЯ\n"
            "• Яндекс.Календарь: URL https://caldav.yandex.ru, логин you@yandex.ru,\n"
            "  пароль приложения (не основной).\n"
            "• Mail.ru: URL https://caldav.mail.ru, логин you@mail.ru,\n"
            "  пароль приложения.\n"
            "• Яндекс.Диск (WebDAV): URL https://webdav.yandex.ru/notes.json,\n"
            "  логин you@yandex.ru, пароль приложения.\n"
            "• «По API»: URL JSON-эндпоинта, токен Bearer.\n"
            "• Для CalDAV/WebDAV нужны библиотеки caldav и requests —\n"
            "  они устанавливаются автоматически в папку libs/.\n\n"
            "ФАЙЛЫ РЯДОМ С ПРОГРАММОЙ\n"
            "• notes.db — база задач и событий (SQLite)\n"
            "• errors.log — журнал ошибок (ротация при >1 МБ)\n"
            "• errors.log.1 — резервная копия журнала\n"
            "• libs/ — установленные библиотеки\n\n"
            "ДИАГНОСТИКА\n"
            "• Пункт «Ошибки…» в панели — просмотр, копирование и очистка errors.log.\n"
            "• При критической ошибке показывается сообщение, подробности — в errors.log.\n\n"
            "АВТОР\n"
            "Information Security Specialist,\n"
            "Y. V. Kholostykh (GitHub: github.com/yvkholostykh)\n"
        ) % VERSION,
    },
    "en": {
        "app_title": "TaskFlow", "active": "Active", "tab_done": "Done",
        "tab_arch": "Archive", "tab_all": "All tasks", "ph_new": "New task…",
        "add": "Add", "font": "Font", "size": "Task text size",
        "scale": "Scale", "theme": "Theme", "lang": "Language", "numbering": "Numbering",
        "num_none": "None", "num_num": "1. 2. 3.", "num_alpha": "a) b) c)",
        "num_roman": "I. II. III.", "num_bullet": "Bullets",
        "cb_form": "Checkbox shape", "cb_mark": "Checkbox mark",
        "form_square": "Square", "form_round": "Rounded", "form_circle": "Circle",
        "mark_check": "Check", "mark_heart": "Heart", "mark_star": "Star",
        "mark_cross": "Cross", "bg_color": "Background color…",
        "autorun": "Autostart", "on": "on", "off": "off",
        "sync": "Synchronize", "sync_status": "Sync: local database is up to date.",
        "sync_info": "Cloud sync guide — see sync_instructions.md",
        "calendar": "Calendar", "copy_notes": "Copy notes",
        "copy_errors": "Copy errors", "about": "About", "close_panel": "Close panel",
        "empty_list": "No tasks yet.", "edit": "Edit", "subtask": "Subtask",
        "to_archive": "Archive", "restore": "Restore", "delete": "Delete",
        "select_all": "Select all", "menu_rename": "Rename",
        "menu_add_sub": "Add subtask",
        "msg_ar_on": "Autostart enabled (registry entry added).",
        "msg_ar_off": "Autostart disabled.",
        "msg_ar_nonwin": "Autostart is available on Windows only.",
        "msg_copied": "Copied to clipboard.",
        "msg_no_errors": "Error log is empty — no errors.",
        "msg_err_logged": "Error logged to errors.log.",
        "msg_deleted": "Deleted.",
        "cal_title": "Add event", "cal_add": "Event for the selected day…",
        "cal_ph": "Event text…", "cal_no_items": "Nothing on this day.",
        "cal_tasks_hdr": "Tasks and events:",
        "about_text": (
            "TaskFlow — portable task notepad.\n"
            "TaskFlow Notes\n\n"
            "Author: Information Security Specialist,\n"
            "Y. V. Kholostykh (GitHub: github.com/yvkholostykh)\n"
            "Version: %s" % VERSION
        ),
        "msg_fontok": "Font changed.",
        "cal_bad_date": "Invalid date format. Use YYYY-MM-DD.",
        "reset_ui": "Reset interface settings",
        "reset_ui_done": "Interface settings reset.",
        "menu_fg": "Menu text color…",
        "task_fg": "Task text color…",
        "task_done_fg": "Done task color…",
        "sync_menu": "Synchronization",
        "sync_yandex": "Yandex",
        "sync_mail": "Mail.ru",
        "sync_google": "Google",
        "sync_outlook": "Outlook",
        "sync_exchange": "Exchange",
        "sync_api": "Via API…",
        "sync_config_title": "Sync settings: %s",
        "sync_url": "URL",
        "sync_token": "Token / password",
        "sync_login": "Login",
        "sync_saved": "Sync parameters saved.",
        "sync_not_impl": "Network sync is not implemented; parameters saved.",
        "paste_tasks": "Paste tasks",
        "paste_done": "Tasks pasted: %d",
        "paste_empty": "Clipboard is empty.",
        "task_font": "Task font",
        "task_bold": "Bold",
        "task_italic": "Italic",
        "task_color": "Task text color…",
        "task_reset_font": "Reset task font",
        "sync_cal": "Sync calendar (CalDAV)",
        "sync_notes_webdav": "Sync notes (WebDAV)",
        "sync_notes_json": "Load notes by URL (JSON)",
        "sync_configure": "Configure…",
        "sync_fill_fields": "Fill URL, login and app password.",
        "sync_need_caldav": "caldav library is not installed.\nInstall: pip install caldav",
        "sync_need_requests": "requests library is not installed.\nInstall: pip install requests",
        "sync_cal_done": "Events synchronized: %d",
        "sync_notes_done": "Notes uploaded.",
        "sync_notes_loaded": "Notes loaded: %d",
        "sync_error": "Sync error: %s",
        "sync_cal_no_calendars": "No calendars found.",
        "sync_webdav_error": "WebDAV error: HTTP %s",
        "sync_need_url": "Specify URL.",
        "search": "Search…",
        "search_title": "Search tasks",
        "search_prompt": "Enter text to search:",
        "search_no_results": "Nothing found.",
        "search_results": "Tasks found: %d",
        "export_json": "Export JSON…",
        "export_md": "Export Markdown…",
        "import_json": "Import JSON…",
        "export_ics": "Export events (.ics)…",
        "import_ics": "Import events (.ics)…",
        "export_done": "Exported: %d",
        "import_done": "Imported: %d",
        "import_error": "Import error: %s",
        "stats": "Statistics",
        "stats_title": "Statistics",
        "stats_total": "Total tasks: %d",
        "stats_active": "Active: %d",
        "stats_done": "Done: %d",
        "stats_arch": "Archived: %d",
        "stats_7d": "Done in 7 days: %d",
        "stats_30d": "Done in 30 days: %d",
        "sync_bg_started": "Sync started",
        "sync_bg_done": "Sync finished.",
        "sync_bg_error": "Sync error: %s",
        "sync_webdav_bidir_done": "Bidirectional sync: +%d / -%d",
        "sync_cal_write_done": "Events written to calendar: %d",
        "errors": "Errors…",
        "errors_title": "Error log",
        "errors_clear": "Clear",
        "errors_copy": "Copy",
        "errors_cleared": "Error log cleared.",
        "files_info_title": "Created files",
        "files_info": (
            "TaskFlow creates the following files next to itself:\n\n"
            "• notes.db — task/event database (SQLite)\n"
            "• errors.log — error log\n"
            "• errors.log.1 — backup log (on rotation)\n"
            "• libs/ — folder for installed libraries\n\n"
            "Program folder: %s" % APP_DIR
        ),
        "archive_all": "Archive all",
        "restore_all": "Restore all",
        "check_updates": "Check for updates",
        "update_found": "Version %s available (you have %s)",
        "update_latest": "You have the latest version.",
        "update_error": "Failed to check: %s",
        "delete_forever": "Delete forever",
        "delete_done_all": "Delete all done",
        "clear_archive": "Clear archive",
        "confirm_delete_forever": "Delete task and all subtasks permanently?",
        "confirm_delete_done": "Delete all completed tasks?",
        "confirm_clear_archive": "Delete all tasks from archive?",
        "help": "Help",
        "help_title": "Help — TaskFlow",
        "help_text": (
            "TASKFLOW — portable task notepad\n"
            "TaskFlow Notes\n"
            "Version %s\n\n"
            "FEATURES\n"
            "• Tasks with checkboxes: square, rounded, circle.\n"
            "• Icons: check, heart, star, cross.\n"
            "• Subtasks with indentation; cascade done/archive.\n"
            "• Tabs: Active, Done, Archive, All — with counters.\n"
            "• 17 themes: Windows 11, Windows 10, macOS, Kali, Ubuntu, GNOME, KDE.\n"
            "• Numbering: none, 1. 2. 3., a) b) c), I. II. III., bullets.\n"
            "• Frameless window with drag by title and resize by edges.\n"
            "• Transparency: «◐» button in titlebar (cyclic).\n"
            "• Calendar with month grid, dots on busy days, day list.\n"
            "• Search, statistics, export/import JSON, Markdown, .ics.\n"
            "• Sync: Yandex, Mail.ru (CalDAV/WebDAV), Google, Outlook, Exchange, API.\n"
            "• Autostart on Windows 11 (HKCU registry).\n\n"
            "HOTKEYS\n"
            "• Ctrl+N — focus new task entry\n"
            "• Ctrl+F — search tasks\n"
            "• Ctrl+S — synchronize\n"
            "• Ctrl+E — export JSON\n"
            "• Ctrl+I — import JSON\n"
            "• Ctrl+Shift+S — statistics\n"
            "• Alt+1..4 — switch tabs\n"
            "• Space — toggle selected task\n"
            "• Delete — delete selected task\n"
            "• F2 — rename selected task\n"
            "• Escape — close window\n\n"
            "RIGHT MOUSE BUTTON\n"
            "• On window — panel with all buttons and settings.\n"
            "• On task — context menu: rename, subtask, font,\n"
            "  bold, italic, color, reset font, archive, restore, delete.\n"
            "• On panel — close panel.\n\n"
            "SYNCHRONIZATION\n"
            "• Yandex.Calendar: URL https://caldav.yandex.ru, login you@yandex.ru,\n"
            "  app password (not the main one).\n"
            "• Mail.ru: URL https://caldav.mail.ru, login you@mail.ru,\n"
            "  app password.\n"
            "• Yandex.Disk (WebDAV): URL https://webdav.yandex.ru/notes.json,\n"
            "  login you@yandex.ru, app password.\n"
            "• «Via API»: JSON endpoint URL, Bearer token.\n"
            "• CalDAV/WebDAV require caldav and requests — installed automatically\n"
            "  into libs/.\n\n"
            "FILES NEXT TO THE PROGRAM\n"
            "• notes.db — task/event database (SQLite)\n"
            "• errors.log — error log (rotation at >1 MB)\n"
            "• errors.log.1 — backup log\n"
            "• libs/ — installed libraries\n\n"
            "DIAGNOSTICS\n"
            "• «Errors…» item in panel — view, copy and clear errors.log.\n"
            "• On critical error a message is shown, details in errors.log.\n\n"
            "AUTHOR\n"
            "Information Security Specialist,\n"
            "Y. V. Kholostykh (GitHub: github.com/yvkholostykh)\n"
        ) % VERSION,
    },
}

# ---------------------------------------------------------------------------
# База данных
# ---------------------------------------------------------------------------
def db_connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute(
        """CREATE TABLE IF NOT EXISTS tasks(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        text TEXT NOT NULL,
        done INTEGER NOT NULL DEFAULT 0,
        done_at TEXT,
        archived INTEGER NOT NULL DEFAULT 0,
        parent_id INTEGER,
        cb_form TEXT NOT NULL DEFAULT 'round',
        cb_mark TEXT NOT NULL DEFAULT 'check',
        created_at TEXT,
        note TEXT,
        font_family TEXT,
        font_size INTEGER,
        font_bold INTEGER DEFAULT 0,
        font_italic INTEGER DEFAULT 0,
        font_color TEXT)"""
    )
    con.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)")
    con.execute(
        """CREATE TABLE IF NOT EXISTS events(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        text TEXT NOT NULL,
        created_at TEXT)"""
    )
    cols = {row[1] for row in con.execute("PRAGMA table_info(tasks)")}
    col_defs = {
        "done": "INTEGER NOT NULL DEFAULT 0",
        "archived": "INTEGER NOT NULL DEFAULT 0",
        "done_at": "TEXT",
        "parent_id": "INTEGER",
        "cb_form": "TEXT DEFAULT 'round'",
        "cb_mark": "TEXT DEFAULT 'check'",
        "created_at": "TEXT",
        "note": "TEXT",
        "font_family": "TEXT",
        "font_size": "INTEGER",
        "font_bold": "INTEGER DEFAULT 0",
        "font_italic": "INTEGER DEFAULT 0",
        "font_color": "TEXT",
    }
    for col, typ in col_defs.items():
        if col not in cols:
            con.execute("ALTER TABLE tasks ADD COLUMN %s %s" % (col, typ))
    if "created" in cols and "created_at" in cols:
        con.execute(
            "UPDATE tasks SET created_at = created WHERE created_at IS NULL AND created IS NOT NULL"
        )
    con.commit()
    return con


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_setting(con, key):
    row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    if row is not None:
        return row["value"]
    return DEFAULTS.get(key, "")


def set_setting(con, key, value):
    con.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    con.commit()


def delete_setting(con, key):
    con.execute("DELETE FROM settings WHERE key=?", (key,))
    con.commit()


def add_task(con, text, done=0, archived=0, parent_id=None, cb_form="round", cb_mark="check"):
    con.execute(
        "INSERT INTO tasks(text, done, done_at, archived, parent_id, cb_form, cb_mark, created_at) "
        "VALUES(?,?,?,?,?,?,?,?)",
        (text, done, None, archived, parent_id, cb_form, cb_mark, _now()),
    )
    con.commit()
    return con.execute("SELECT last_insert_rowid()").fetchone()[0]


def descendants(con, tid):
    out = []
    frontier = [tid]
    while frontier:
        q = "SELECT id FROM tasks WHERE parent_id IN (%s)" % ",".join("?" * len(frontier))
        rows = con.execute(q, frontier).fetchall()
        nxt = [row["id"] for row in rows]
        if not nxt:
            break
        out.extend(nxt)
        frontier = nxt
    return out


def set_done_cascade(con, tid, done):
    ids = [tid] + descendants(con, tid)
    con.execute(
        "UPDATE tasks SET done=?, done_at=? WHERE id IN (%s)" % ",".join("?" * len(ids)),
        [done, _now() if done else None] + ids,
    )
    con.commit()


def set_archived_cascade(con, tid, archived):
    ids = [tid] + descendants(con, tid)
    con.execute(
        "UPDATE tasks SET archived=? WHERE id IN (%s)" % ",".join("?" * len(ids)),
        [archived] + ids,
    )
    con.commit()


def delete_task_cascade(con, tid):
    ids = [tid] + descendants(con, tid)
    con.execute("DELETE FROM tasks WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)
    con.commit()


def rename_task(con, tid, text):
    con.execute("UPDATE tasks SET text=? WHERE id=?", (text, tid))
    con.commit()


def get_task(con, tid):
    return con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()


def all_tasks(con):
    return con.execute("SELECT * FROM tasks ORDER BY id").fetchall()


def set_task_style(con, tid, cb_form=None, cb_mark=None):
    if cb_form:
        con.execute("UPDATE tasks SET cb_form=? WHERE id=?", (cb_form, tid))
    if cb_mark:
        con.execute("UPDATE tasks SET cb_mark=? WHERE id=?", (cb_mark, tid))
    con.commit()


def set_all_style(con, cb_form=None, cb_mark=None):
    if cb_form:
        con.execute("UPDATE tasks SET cb_form=?", (cb_form,))
    if cb_mark:
        con.execute("UPDATE tasks SET cb_mark=?", (cb_mark,))
    con.commit()


def set_task_font(con, tid, family=None, size=None, bold=None, italic=None, color=None):
    sets = []
    args = []
    if family is not None:
        sets.append("font_family=?")
        args.append(family)
    if size is not None:
        sets.append("font_size=?")
        args.append(size)
    if bold is not None:
        sets.append("font_bold=?")
        args.append(1 if bold else 0)
    if italic is not None:
        sets.append("font_italic=?")
        args.append(1 if italic else 0)
    if color is not None:
        sets.append("font_color=?")
        args.append(color)
    if not sets:
        return
    args.append(tid)
    con.execute("UPDATE tasks SET %s WHERE id=?" % ", ".join(sets), args)
    con.commit()


def add_event(con, date, text):
    con.execute(
        "INSERT INTO events(date, text, created_at) VALUES(?,?,?)",
        (date, text, _now()),
    )
    con.commit()


def events_for(con, date):
    return con.execute("SELECT id, text FROM events WHERE date=? ORDER BY id", (date,)).fetchall()


def delete_event(con, eid):
    con.execute("DELETE FROM events WHERE id=?", (eid,))
    con.commit()


def busy_dates(con):
    days = set()
    for t in all_tasks(con):
        for d in ("created_at", "done_at"):
            if d in t.keys():
                val = t[d] or ""
                if val:
                    days.add(val[:10])
    for row in con.execute("SELECT date FROM events"):
        days.add(row["date"])
    return days


def items_for_day(con, day):
    out = []
    for t in all_tasks(con):
        for d in ("created_at", "done_at"):
            if d in t.keys():
                val = t[d] or ""
                if val and val[:10] == day:
                    out.append(("task", t["id"], t["done"]))
                    break
    for e in events_for(con, day):
        out.append(("event", e["id"], e["text"]))
    return out


# ---------------------------------------------------------------------------
# Нумерация
# ---------------------------------------------------------------------------
def _roman(n):
    if n <= 0:
        return ""
    vals = [
        (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
        (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
        (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
    ]
    out = []
    for v, s in vals:
        while n >= v:
            out.append(s)
            n -= v
    return "".join(out)


def num_prefix(style, n):
    if style == "none" or n <= 0:
        return ""
    if style == "num":
        return "%d. " % n
    if style == "alpha":
        return "%s) " % chr(ord("a") + (n - 1) % 26)
    if style == "roman":
        return "%s. " % _roman(n)
    if style == "bullet":
        return "• "
    return "%d. " % n


# ---------------------------------------------------------------------------
# Чекбоксы
# ---------------------------------------------------------------------------
def draw_checkbox(cv, form, state, mark, colors, x1, y1, x2, y2, hover=False, **kw):
    outline = colors["accent"] if state else colors["border"]
    if hover and state == 0:
        outline = _blend(colors["border"], colors["accent"], 0.5)
    width = 1.5
    if state == 2:
        fill = _blend(colors["checkbox_bg"], colors["accent"], 0.5)
    elif state == 1:
        fill = colors["checkbox_done"]
    else:
        fill = colors["checkbox_bg"]
    tags = kw.get("tags", ())
    if form == "circle":
        cv.create_oval(x1, y1, x2, y2, outline=outline, width=width, fill=fill, tags=tags)
    elif form == "round":
        r = max(2.0, (y2 - y1) / 4.0)
        pts = [
            x1 + r, y1, x2 - r, y1,
            x2 - r / 2, y1, x2, y1 + r / 2,
            x2, y1 + r, x2, y2 - r,
            x2, y2 - r / 2, x2 - r / 2, y2,
            x2 - r, y2, x1 + r, y2,
            x1 + r / 2, y2, x1, y2 - r / 2,
            x1, y2 - r, x1, y1 + r,
            x1, y1 + r / 2, x1 + r / 2, y1,
            x1 + r, y1,
        ]
        cv.create_polygon(pts, outline=outline, width=width, fill=fill, smooth=True, tags=tags)
    else:
        cv.create_rectangle(x1, y1, x2, y2, outline=outline, width=width, fill=fill, tags=tags)
    if state == 1 and mark:
        cx = (x1 + x2) / 2.0
        cy = (y1 + y2) / 2.0
        sym = {"check": "✓", "heart": "♥", "star": "★", "cross": "✕"}.get(mark, "✓")
        cv.create_text(cx, cy, text=sym, fill=colors["accent_fg"], font=("DejaVu Sans", 9), tags=tags)
    elif state == 2:
        cx = (x1 + x2) / 2.0
        cy = (y1 + y2) / 2.0
        cv.create_line(cx - 3, cy, cx + 3, cy, fill=colors["accent_fg"], width=2, tags=tags)
    if hover and state == 0:
        cv.create_oval(x1 - 2, y1 - 2, x2 + 2, y2 + 2,
                       outline=_blend(colors["accent"], colors["panel"], 0.6),
                       width=1, tags=tags)


# ---------------------------------------------------------------------------
# Приложение
# ---------------------------------------------------------------------------
class App:
    RESIZE_MARGIN = 6

    def __init__(self, root):
        self.root = root
        self.tab = "active"
        self.cal_win = None
        self._drag = None
        self._resize = None
        self._rebuilding = False
        self._wheel_accum = 0
        self._geometry_saved = "600x680+100+100"
        self._resize_job = None
        self._sync_queue = queue.Queue()
        self._sync_running = False
        self._sync_dots = 0
        self._sync_anim_job = None
        self._sync_started = None
        self._selected_id = None
        self.con = db_connect()
        self._load_settings()
        self._apply_palette()
        self._make_fonts()
        self._build_ui()
        self.root.bind("<Button-3>", self._show_panel)
        self.root.bind("<Map>", self._on_map)
        self.root.bind("<Escape>", lambda e: self._quit())
        self.root.bind("<Configure>", self._on_root_configure)
        self._bind_hotkeys()
        self._set_window_icon()
        self.refresh()
        self._show_files_info_once()

    def _set_window_icon(self):
        try:
            from PIL import Image, ImageTk
            p = os.path.join(APP_DIR, "icon.png")
            if os.path.exists(p):
                img = Image.open(p)
                self._icon_img = ImageTk.PhotoImage(img)
                self.root.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def _notify(self, title, text):
        try:
            from plyer import notification
            notification.notify(title=title, message=text, timeout=5)
        except Exception:
            pass

    def _show_files_info_once(self):
        if get_setting(self.con, "files_info_shown") == "1":
            return
        try:
            messagebox.showinfo(
                "%s — %s" % (APP_TITLE, self.t("files_info_title")),
                self.t("files_info"))
        except Exception:
            pass
        set_setting(self.con, "files_info_shown", "1")

    def _bind_hotkeys(self):
        self.root.bind("<Control-n>", lambda e: self._focus_entry())
        self.root.bind("<Control-f>", lambda e: self._search_tasks())
        self.root.bind("<Control-s>", lambda e: self._sync())
        self.root.bind("<Control-e>", lambda e: self._export_json())
        self.root.bind("<Control-i>", lambda e: self._import_json())
        self.root.bind("<Control-Shift-S>", lambda e: self._stats())
        self.root.bind("<Alt-1>", lambda e: self._switch_tab("active"))
        self.root.bind("<Alt-2>", lambda e: self._switch_tab("done"))
        self.root.bind("<Alt-3>", lambda e: self._switch_tab("arch"))
        self.root.bind("<Alt-4>", lambda e: self._switch_tab("all"))
        self.root.bind("<space>", self._on_space)
        self.root.bind("<Delete>", self._on_delete)
        self.root.bind("<F2>", self._on_f2)

    def _focus_entry(self):
        try:
            self.entry.focus_set()
        except Exception:
            pass

    def _on_space(self, event=None):
        w = self.root.focus_get()
        if isinstance(w, (tk.Entry, tk.Text)):
            return
        if self._selected_id is not None:
            t = get_task(self.con, self._selected_id)
            if t:
                self._toggle_done(self._selected_id, t["done"])

    def _on_delete(self, event=None):
        w = self.root.focus_get()
        if isinstance(w, (tk.Entry, tk.Text)):
            return
        if self._selected_id is not None:
            self._delete(self._selected_id)

    def _on_f2(self, event=None):
        w = self.root.focus_get()
        if isinstance(w, (tk.Entry, tk.Text)):
            return
        if self._selected_id is not None:
            self._edit_task(self._selected_id)

    def _load_settings(self):
        self.theme_name = get_setting(self.con, "theme")
        if self.theme_name not in THEMES:
            self.theme_name = "win11-notes"
        self.font_family = get_setting(self.con, "font_family")
        if self.font_family not in FONT_FAMILIES:
            self.font_family = "DejaVu Sans"
        try:
            self.task_font_size = int(get_setting(self.con, "task_font_size"))
        except ValueError:
            self.task_font_size = 11
        try:
            self.scale = int(get_setting(self.con, "scale"))
        except ValueError:
            self.scale = 100
        self.lang = get_setting(self.con, "lang")
        if self.lang not in I18N:
            self.lang = "ru"
        self.numbering = get_setting(self.con, "numbering")
        self.cb_form = get_setting(self.con, "cb_form")
        self.cb_mark = get_setting(self.con, "cb_mark")
        self.bg_color = get_setting(self.con, "bg_color")
        try:
            self.alpha = float(get_setting(self.con, "alpha"))
        except ValueError:
            self.alpha = 1.0
        self.autorun = get_setting(self.con, "autorun") == "1"
        self.menu_fg = get_setting(self.con, "menu_fg")
        self.task_fg = get_setting(self.con, "task_fg")
        self.task_done_fg = get_setting(self.con, "task_done_fg")

    def _apply_palette(self):
        self.pal = dict(THEMES[self.theme_name])
        self.os_style = OS_STYLES.get(self.theme_name, {"radius": 6, "accent_line": True, "titlebar": "fluent"})
        if self.bg_color:
            self.pal["panel"] = self.bg_color
            self.pal["tab_active"] = self.bg_color
            self.pal["title_bg"] = self.bg_color
            self.pal["status_bg"] = self.bg_color
        if self.menu_fg:
            self.pal["menu_fg"] = self.menu_fg
        else:
            self.pal["menu_fg"] = self.pal["fg"]
        if self.task_fg:
            self.pal["task_fg"] = self.task_fg
        else:
            self.pal["task_fg"] = self.pal["fg"]
        if self.task_done_fg:
            self.pal["task_done_fg"] = self.task_done_fg
        else:
            self.pal["task_done_fg"] = self.pal["done_fg"]

    def _make_fonts(self):
        try:
            dpi = self.root.winfo_fpixels("1i")
        except Exception:
            dpi = 96
        dpi_k = max(0.75, min(1.5, dpi / 96.0))
        k = dpi_k
        ui_base = max(8, int(10 * k))
        self.f_small = (self.font_family, max(7, ui_base - 2))
        self.f_title = (self.font_family, ui_base + 1, "bold")
        task_base = max(8, int(self.task_font_size * k))
        self.f_task = (self.font_family, task_base)
        self.f_task_done = (self.font_family, task_base, "overstrike")

    def t(self, key):
        return I18N[self.lang].get(key, key)

    # ------------------------------------------------------------------
    def _center_win(self, win):
        try:
            win.update_idletasks()
            x = self.root.winfo_x() + (self.root.winfo_width() - win.winfo_width()) // 2
            y = self.root.winfo_y() + (self.root.winfo_height() - win.winfo_height()) // 2
            win.geometry("+%d+%d" % (x, y))
        except Exception:
            pass

    def _ask_string(self, title, prompt, initial=""):
        win = tk.Toplevel(self.root)
        win.title(title)
        win.configure(bg=self.pal["panel"])
        win.transient(self.root)
        win.resizable(False, False)
        tk.Label(win, text=prompt, bg=self.pal["panel"], fg=self.pal["fg"],
                 font=self.f_small).pack(padx=12, pady=(12, 4))
        e = tk.Entry(win, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                     insertbackground=self.pal["accent"], font=self.f_task,
                     width=44, relief="flat", highlightthickness=1,
                     highlightbackground=self.pal["border"])
        e.insert(0, initial or "")
        e.pack(padx=12, pady=4)
        e.focus_set()
        result = {"value": None}

        def ok():
            result["value"] = e.get().strip()
            win.destroy()

        def cancel():
            result["value"] = None
            win.destroy()

        btns = tk.Frame(win, bg=self.pal["panel"])
        btns.pack(pady=8)
        tk.Button(btns, text="OK", bd=0, bg=self.pal["accent"], fg=self.pal["accent_fg"],
                  font=self.f_small, padx=12, pady=3, command=ok).pack(side="left", padx=4)
        tk.Button(btns, text="Cancel", bd=0, bg=self.pal["tab_bg"], fg=self.pal["fg"],
                  font=self.f_small, padx=12, pady=3, command=cancel).pack(side="left", padx=4)
        win.bind("<Return>", lambda ev: ok())
        win.bind("<Escape>", lambda ev: cancel())
        self._center_win(win)
        win.grab_set()
        self.root.wait_window(win)
        return result["value"]

    def _ask_integer(self, title, prompt, initial=0, minvalue=0, maxvalue=1000):
        win = tk.Toplevel(self.root)
        win.title(title)
        win.configure(bg=self.pal["panel"])
        win.transient(self.root)
        win.resizable(False, False)
        tk.Label(win, text=prompt, bg=self.pal["panel"], fg=self.pal["fg"],
                 font=self.f_small).pack(padx=12, pady=(12, 4))
        e = tk.Entry(win, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                     insertbackground=self.pal["accent"], font=self.f_task,
                     width=20, relief="flat", highlightthickness=1,
                     highlightbackground=self.pal["border"])
        e.insert(0, str(initial))
        e.pack(padx=12, pady=4)
        e.focus_set()
        result = {"value": None}

        def ok():
            try:
                v = int(e.get().strip())
            except ValueError:
                return
            if v < minvalue:
                v = minvalue
            if v > maxvalue:
                v = maxvalue
            result["value"] = v
            win.destroy()

        def cancel():
            result["value"] = None
            win.destroy()

        btns = tk.Frame(win, bg=self.pal["panel"])
        btns.pack(pady=8)
        tk.Button(btns, text="OK", bd=0, bg=self.pal["accent"], fg=self.pal["accent_fg"],
                  font=self.f_small, padx=12, pady=3, command=ok).pack(side="left", padx=4)
        tk.Button(btns, text="Cancel", bd=0, bg=self.pal["tab_bg"], fg=self.pal["fg"],
                  font=self.f_small, padx=12, pady=3, command=cancel).pack(side="left", padx=4)
        win.bind("<Return>", lambda ev: ok())
        win.bind("<Escape>", lambda ev: cancel())
        self._center_win(win)
        win.grab_set()
        self.root.wait_window(win)
        return result["value"]

    # ------------------------------------------------------------------
    def _build_ui(self):
        if self._rebuilding:
            return
        self._rebuilding = True
        try:
            try:
                self._geometry_saved = self.root.geometry()
            except Exception:
                pass
            for w in self.root.winfo_children():
                w.destroy()
            self.root.title(self.t("app_title"))
            self.root.geometry(self._geometry_saved)
            self.root.minsize(460, 460)
            self.root.overrideredirect(True)
            try:
                self.root.attributes("-alpha", self.alpha)
            except Exception:
                pass
            pal = self.pal
            self.root.configure(bg=pal["panel"])

            titlebar = tk.Frame(self.root, bg=pal["title_bg"], height=32)
            titlebar.pack(fill="x", side="top")
            titlebar.pack_propagate(False)
            tb_style = self.os_style.get("titlebar", "fluent")
            if tb_style == "mac":
                btn_close = tk.Button(titlebar, text="●", bd=0, bg=pal["title_bg"], fg="#ff5f57",
                                      activebackground="#ff5f57", activeforeground="#ffffff",
                                      font=self.f_small, padx=6, pady=0, command=self._quit)
                btn_close.pack(side="left", padx=(8, 2))
                btn_min = tk.Button(titlebar, text="●", bd=0, bg=pal["title_bg"], fg="#febc2e",
                                    activebackground="#febc2e", activeforeground="#000000",
                                    font=self.f_small, padx=6, pady=0, command=self._minimize)
                btn_min.pack(side="left", padx=2)
                btn_trans = tk.Button(titlebar, text="●", bd=0, bg=pal["title_bg"], fg="#28c840",
                                      activebackground="#28c840", activeforeground="#000000",
                                      font=self.f_small, padx=6, pady=0, command=self._cycle_alpha)
                btn_trans.pack(side="left", padx=2)
                lbl = tk.Label(titlebar, text=self.t("app_title"), bg=pal["title_bg"],
                               fg=pal["title_fg"], font=self.f_title)
                lbl.pack(side="left", padx=12)
            elif tb_style == "win10":
                lbl = tk.Label(titlebar, text=self.t("app_title"), bg=pal["title_bg"],
                               fg=pal["title_fg"], font=self.f_title)
                lbl.pack(side="left", padx=10)
                btn_close = tk.Button(titlebar, text="✕", bd=0, bg=pal["title_bg"], fg=pal["title_fg"],
                                      activebackground="#e81123", activeforeground="#ffffff",
                                      font=self.f_small, padx=10, pady=0, command=self._quit)
                btn_close.pack(side="right", padx=0)
                btn_min = tk.Button(titlebar, text="—", bd=0, bg=pal["title_bg"], fg=pal["title_fg"],
                                    activebackground=pal["row_hover"], activeforeground=pal["fg"],
                                    font=self.f_small, padx=10, pady=0, command=self._minimize)
                btn_min.pack(side="right", padx=0)
                btn_trans = tk.Button(titlebar, text="◐", bd=0, bg=pal["title_bg"], fg=pal["title_fg"],
                                      activebackground=pal["row_hover"], activeforeground=pal["fg"],
                                      font=self.f_small, padx=10, pady=0, command=self._cycle_alpha)
                btn_trans.pack(side="right", padx=0)
            else:
                lbl = tk.Label(titlebar, text=self.t("app_title"), bg=pal["title_bg"],
                               fg=pal["title_fg"], font=self.f_title)
                lbl.pack(side="left", padx=12)
                btn_close = tk.Button(titlebar, text="✕", bd=0, bg=pal["title_bg"], fg=pal["title_fg"],
                                      activebackground="#c0392b", activeforeground="#ffffff",
                                      font=self.f_small, padx=8, pady=0, command=self._quit)
                btn_close.pack(side="right", padx=(2, 8))
                btn_min = tk.Button(titlebar, text="—", bd=0, bg=pal["title_bg"], fg=pal["title_fg"],
                                    activebackground=pal["row_hover"], activeforeground=pal["fg"],
                                    font=self.f_small, padx=8, pady=0, command=self._minimize)
                btn_min.pack(side="right", padx=2)
                btn_trans = tk.Button(titlebar, text="◐", bd=0, bg=pal["title_bg"], fg=pal["title_fg"],
                                      activebackground=pal["row_hover"], activeforeground=pal["fg"],
                                      font=self.f_small, padx=8, pady=0, command=self._cycle_alpha)
                btn_trans.pack(side="right", padx=2)
            for w in (titlebar, lbl):
                w.bind("<Button-1>", self._drag_start)
                w.bind("<B1-Motion>", self._drag_move)
            lbl.bind("<Double-Button-1>", lambda e: self._switch_tab("active"))

            if self.os_style.get("accent_line"):
                accent_line = tk.Frame(self.root, bg=pal["accent"], height=2)
                accent_line.pack(fill="x", side="top")

            tabs_frame = tk.Frame(self.root, bg=pal["panel"])
            tabs_frame.pack(fill="x", side="top", padx=8, pady=(6, 0))
            self.tab_buttons = {}
            self.tab_underlines = {}
            for tab in TABS:
                container = tk.Frame(tabs_frame, bg=pal["panel"])
                container.pack(side="left", padx=2)
                b = tk.Button(container, text="", bd=0, bg=pal["tab_bg"], fg=pal["fg"],
                              font=self.f_small, padx=12, pady=5,
                              activebackground=pal["row_hover"], activeforeground=pal["fg"],
                              command=lambda t=tab: self._switch_tab(t))
                b.pack(fill="x")
                underline = tk.Frame(container, bg=pal["panel"], height=2)
                underline.pack(fill="x")
                self.tab_buttons[tab] = b
                self.tab_underlines[tab] = underline
            self._paint_tabs()

            head = tk.Frame(self.root, bg=pal["panel"])
            head.pack(fill="x", side="top", padx=8, pady=8)
            self.entry = tk.Entry(head, bg=pal["entry_bg"], fg=pal["entry_fg"],
                                  insertbackground=pal["accent"], relief="flat",
                                  font=self.f_task, highlightthickness=1,
                                  highlightbackground=pal["border"],
                                  highlightcolor=pal["accent"])
            self.entry.pack(side="left", fill="x", expand=True, ipady=5)
            self.entry.bind("<Return>", lambda e: self._add_task())
            self.entry.bind("<Control-v>", self._on_paste_entry)
            btn_add = tk.Button(head, text=self.t("add"), bd=0, bg=pal["accent"], fg=pal["accent_fg"],
                                font=self.f_small, padx=12, pady=3,
                                activebackground=pal["accent"], activeforeground=pal["accent_fg"],
                                command=self._add_task)
            btn_add.pack(side="left", padx=(6, 2))
            btn_all = tk.Button(head, text="☑", bd=0, bg=pal["tab_bg"], fg=pal["fg"],
                                font=self.f_small, padx=8, pady=3,
                                activebackground=pal["row_hover"], activeforeground=pal["fg"],
                                command=self._toggle_select_all)
            btn_all.pack(side="left", padx=2)
            btn_cal = tk.Button(head, text="📅", bd=0, bg=pal["tab_bg"], fg=pal["fg"],
                                font=self.f_small, padx=8, pady=3,
                                activebackground=pal["row_hover"], activeforeground=pal["fg"],
                                command=self._open_calendar)
            btn_cal.pack(side="left", padx=2)

            list_frame = tk.Frame(self.root, bg=pal["panel"])
            list_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))
            self.canvas = tk.Canvas(list_frame, bg=pal["panel"], highlightthickness=0)
            vbar = tk.Scrollbar(list_frame, orient="vertical", command=self.canvas.yview)
            self.canvas.configure(yscrollcommand=vbar.set)
            self.canvas.pack(side="left", fill="both", expand=True)
            vbar.pack(side="right", fill="y")
            self.inner = tk.Frame(self.canvas, bg=pal["panel"])
            self._inner_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
            self.inner.bind("<Configure>", self._on_inner_config)
            self.canvas.bind("<Configure>", self._on_canvas_config)
            self.canvas.bind("<MouseWheel>", self._on_wheel)
            self.canvas.bind("<Button-4>", self._on_wheel)
            self.canvas.bind("<Button-5>", self._on_wheel)
            self.inner.bind("<MouseWheel>", self._on_wheel)
            self.inner.bind("<Button-4>", self._on_wheel)
            self.inner.bind("<Button-5>", self._on_wheel)

            status_line = tk.Frame(self.root, bg=pal["border"], height=1)
            status_line.pack(fill="x", side="bottom")
            self.status = tk.Label(self.root, text="", bg=pal["status_bg"], fg=pal["status_fg"],
                                   font=self.f_small, anchor="w", padx=10)
            self.status.pack(fill="x", side="bottom")
            self.status.config(text=self.t("sync_status"))

            self._install_resize_handles()
            self.root.after(200, self.refresh)
        finally:
            self._rebuilding = False

    # ------------------------------------------------------------------
    def _install_resize_handles(self):
        m = self.RESIZE_MARGIN
        handles = [
            ("n", 0, 0, 1.0, 0, "sb_v_double_arrow"),
            ("s", 0, 1.0, 1.0, 0, "sb_v_double_arrow"),
            ("w", 0, 0, 0, 1.0, "sb_h_double_arrow"),
            ("e", 1.0, 0, 0, 1.0, "sb_h_double_arrow"),
            ("nw", 0, 0, 0, 0, "size_nw_se"),
            ("ne", 1.0, 0, 0, 0, "size_ne_sw"),
            ("sw", 0, 1.0, 0, 0, "size_ne_sw"),
            ("se", 1.0, 1.0, 0, 0, "size_nw_se"),
        ]
        for name, rx, ry, rw, rh, cursor in handles:
            f = tk.Frame(self.root, bg=self.pal["panel"], cursor=cursor)
            if name in ("n", "s"):
                f.place(relx=0, rely=ry, relwidth=1.0, height=m)
                f.lift()
            elif name in ("w", "e"):
                f.place(relx=rx, rely=0, relheight=1.0, width=m)
                f.lift()
            else:
                f.place(relx=rx, rely=ry, width=m * 2, height=m * 2)
                f.lift()
            f.bind("<Button-1>", lambda e, n=name: self._resize_start(e, n))
            f.bind("<B1-Motion>", self._resize_move)
            f.bind("<ButtonRelease-1>", self._resize_end)

    def _resize_start(self, event, edge):
        self._resize = {
            "edge": edge, "x": event.x_root, "y": event.y_root,
            "w": self.root.winfo_width(), "h": self.root.winfo_height(),
            "x0": self.root.winfo_x(), "y0": self.root.winfo_y(),
        }

    def _resize_move(self, event):
        if not self._resize:
            return
        r = self._resize
        dx = event.x_root - r["x"]
        dy = event.y_root - r["y"]
        x, y, w, h = r["x0"], r["y0"], r["w"], r["h"]
        edge = r["edge"]
        min_w, min_h = 460, 460
        if "e" in edge:
            w = max(min_w, r["w"] + dx)
        if "s" in edge:
            h = max(min_h, r["h"] + dy)
        if "w" in edge:
            new_w = max(min_w, r["w"] - dx)
            x = r["x0"] + (r["w"] - new_w)
            w = new_w
        if "n" in edge:
            new_h = max(min_h, r["h"] - dy)
            y = r["y0"] + (r["h"] - new_h)
            h = new_h
        self.root.geometry("%dx%d+%d+%d" % (w, h, x, y))

    def _resize_end(self, event):
        self._resize = None

    # ------------------------------------------------------------------
    def _on_root_configure(self, event=None):
        if event is not None and event.widget is not self.root:
            return
        if self._rebuilding:
            return
        if self._resize_job is not None:
            try:
                self.root.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.root.after(150, self._after_resize)

    def _after_resize(self):
        self._resize_job = None
        if not self.root.winfo_exists():
            return
        try:
            self._make_fonts()
        except Exception:
            pass
        try:
            self.refresh()
        except Exception:
            pass

    # ------------------------------------------------------------------
    def _paint_tabs(self):
        pal = self.pal
        counts = self._counts()
        for tab in TABS:
            key = {"active": "active", "done": "tab_done", "arch": "tab_arch", "all": "tab_all"}[tab]
            label = self.t(key)
            if tab in counts:
                label = "%s (%d)" % (label, counts[tab])
            b = self.tab_buttons[tab]
            ul = self.tab_underlines[tab]
            if tab == self.tab:
                b.config(text=label, bg=pal["tab_active"], fg=pal["tab_active_fg"])
                ul.config(bg=pal["tab_active"])
            else:
                b.config(text=label, bg=pal["tab_bg"], fg=pal["fg"])
                ul.config(bg=pal["tab_bg"])

    def _counts(self):
        tasks = all_tasks(self.con)
        active = sum(1 for t in tasks if not t["archived"] and not t["done"])
        done = sum(1 for t in tasks if not t["archived"] and t["done"])
        arch = sum(1 for t in tasks if t["archived"])
        return {"active": active, "done": done, "arch": arch, "all": len(tasks)}

    def _switch_tab(self, tab):
        self.tab = tab
        self._paint_tabs()
        self.refresh()

    def _on_inner_config(self, event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_config(self, event=None):
        self.canvas.itemconfig(self._inner_id, width=event.width)

    def _on_wheel(self, event):
        num = getattr(event, "num", None)
        if num == 4:
            self.canvas.yview_scroll(-1, "units")
            return
        if num == 5:
            self.canvas.yview_scroll(1, "units")
            return
        delta = getattr(event, "delta", 0)
        if not delta:
            return
        if abs(delta) < 120:
            step = -1 if delta > 0 else 1
            self.canvas.yview_scroll(step, "units")
            return
        self._wheel_accum += delta
        step = int(self._wheel_accum / 120)
        if step:
            self.canvas.yview_scroll(-step, "units")
            self._wheel_accum -= step * 120

    # ------------------------------------------------------------------
    def _add_task(self, parent_id=None):
        text = self.entry.get().strip()
        if not text:
            return
        add_task(self.con, text, parent_id=parent_id, cb_form=self.cb_form, cb_mark=self.cb_mark)
        self.entry.delete(0, "end")
        self.refresh()

    def refresh(self):
        for w in self.inner.winfo_children():
            w.destroy()
        tasks = all_tasks(self.con)
        by_parent = {}
        ids = set()
        open_children = set()
        for t in tasks:
            ids.add(t["id"])
            by_parent.setdefault(t["parent_id"], []).append(t)
            if not t["done"] and t["parent_id"] is not None:
                open_children.add(t["parent_id"])

        def visible(t):
            if self.tab == "active":
                return not t["archived"] and not t["done"]
            if self.tab == "done":
                return not t["archived"] and t["done"]
            if self.tab == "arch":
                return bool(t["archived"])
            return True

        roots = [t for t in tasks if t["parent_id"] is None or t["parent_id"] not in ids]
        shown_any = False
        n = 0
        for root_t in roots:
            if visible(root_t):
                n += 1
                self._row_tree(root_t, n, 0, by_parent, open_children)
                shown_any = True
            else:
                for ch in by_parent.get(root_t["id"], []):
                    if visible(ch):
                        n += 1
                        self._row_tree(ch, n, 0, by_parent, open_children)
                        shown_any = True
        if not shown_any:
            tk.Label(self.inner, text=self.t("empty_list"), bg=self.pal["panel"],
                     fg=self.pal["muted"], font=self.f_task).pack(pady=28)
        self._paint_tabs()

    def _row_tree(self, t, number, depth, by_parent, open_children):
        self._row(t, number, depth, open_children)
        for ch in by_parent.get(t["id"], []):
            self._row_tree(ch, 0, depth + 1, by_parent, open_children)

    def _row(self, t, number, depth, open_children):
        pal = self.pal
        bg = pal["row_alt"] if number % 2 == 0 else pal["panel"]
        row = tk.Frame(self.inner, bg=bg)
        row.pack(fill="x", pady=0, padx=(depth * 16, 0))

        def on_enter(e, r=row, b=bg):
            r.configure(bg=pal["row_hover"])
        def on_leave(e, r=row, b=bg):
            r.configure(bg=b)
        row.bind("<Enter>", on_enter)
        row.bind("<Leave>", on_leave)

        cv = tk.Canvas(row, width=24, height=24, bg=bg, highlightthickness=0)
        cv.pack(side="left", padx=(6, 4), pady=2)

        state = 2 if (t["done"] and t["id"] in open_children) else (1 if t["done"] else 0)
        draw_checkbox(cv, t["cb_form"] or "round", state, t["cb_mark"] or "check", pal,
                      2, 2, 22, 22)

        def redraw(hover):
            cv.delete("all")
            st = 2 if (t["done"] and t["id"] in open_children) else (1 if t["done"] else 0)
            draw_checkbox(cv, t["cb_form"] or "round", st, t["cb_mark"] or "check", pal,
                          2, 2, 22, 22, hover=hover)

        cv.bind("<Button-1>", lambda e, tid=t["id"], d=t["done"]: self._toggle_done(tid, d))
        cv.bind("<Enter>", lambda e: redraw(True))
        cv.bind("<Leave>", lambda e: redraw(False))

        prefix = num_prefix(self.numbering, number)
        fam = t["font_family"] if "font_family" in t.keys() and t["font_family"] else self.font_family
        sz = t["font_size"] if "font_size" in t.keys() and t["font_size"] else self.task_font_size
        bold = bool(t["font_bold"]) if "font_bold" in t.keys() else False
        italic = bool(t["font_italic"]) if "font_italic" in t.keys() else False
        style = ""
        if bold:
            style += "bold "
        if italic:
            style += "italic "
        if t["done"]:
            style += "overstrike "
        style = style.strip() or "normal"
        font = (fam, max(7, int(sz)), style)
        if "font_color" in t.keys() and t["font_color"]:
            fg = t["font_color"]
        else:
            fg = pal["task_done_fg"] if t["done"] else pal["task_fg"]
        lbl = tk.Label(row, text=prefix + t["text"], bg=bg, fg=fg,
                       font=font, anchor="w", justify="left")
        lbl.pack(side="left", fill="x", expand=True, pady=3)
        lbl.bind("<Button-1>", lambda e, tid=t["id"]: setattr(self, "_selected_id", tid), add="+")
        lbl.bind("<Double-Button-1>", lambda e, tid=t["id"]: self._edit_task(tid))
        lbl.bind("<Button-3>", lambda e, tid=t["id"]: self._task_menu(e, tid))
        lbl.bind("<Enter>", on_enter)
        lbl.bind("<Leave>", on_leave)

    def _has_open_children(self, tid):
        for t in all_tasks(self.con):
            if t["parent_id"] == tid and not t["done"]:
                return True
        return False

    def _toggle_done(self, tid, current):
        set_done_cascade(self.con, tid, 0 if current else 1)
        self.refresh()

    def _edit_task(self, tid):
        t = get_task(self.con, tid)
        if not t:
            return
        new = self._ask_string(self.t("edit"), self.t("edit"), initial=t["text"])
        if new:
            rename_task(self.con, tid, new)
            self.refresh()

    def _task_menu(self, event, tid):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg=self.pal["menu_fg"],
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=0)
        m.add_command(label=self.t("menu_rename"), command=lambda: self._edit_task(tid))
        m.add_command(label=self.t("menu_add_sub"), command=lambda: self._add_sub(tid))
        fm = tk.Menu(m, tearoff=0, bg=self.pal["row_alt"], fg=self.pal["menu_fg"],
                     activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                     font=self.f_small, bd=0)
        for f in FONT_FAMILIES:
            fm.add_command(label=f, command=lambda ff=f, tt=tid: self._set_task_font(tt, family=ff))
        m.add_cascade(label=self.t("task_font"), menu=fm)
        m.add_command(label=self.t("task_bold"), command=lambda: self._toggle_task_font(tid, "bold"))
        m.add_command(label=self.t("task_italic"), command=lambda: self._toggle_task_font(tid, "italic"))
        m.add_command(label=self.t("task_color"), command=lambda: self._set_task_color(tid))
        m.add_command(label=self.t("task_reset_font"), command=lambda: self._reset_task_font(tid))
        m.add_separator()
        m.add_command(label=self.t("to_archive"), command=lambda: self._archive(tid, 1))
        m.add_command(label=self.t("restore"), command=lambda: self._archive(tid, 0))
        m.add_command(label=self.t("delete"), command=lambda: self._delete(tid))
        m.add_command(label=self.t("delete_forever"),
                      command=lambda: self._delete_forever(tid))
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    def _set_task_font(self, tid, family=None, size=None, bold=None, italic=None, color=None):
        set_task_font(self.con, tid, family=family, size=size, bold=bold, italic=italic, color=color)
        self.refresh()

    def _toggle_task_font(self, tid, what):
        t = get_task(self.con, tid)
        if not t:
            return
        if what == "bold":
            cur = bool(t["font_bold"]) if "font_bold" in t.keys() else False
            set_task_font(self.con, tid, bold=not cur)
        elif what == "italic":
            cur = bool(t["font_italic"]) if "font_italic" in t.keys() else False
            set_task_font(self.con, tid, italic=not cur)
        self.refresh()

    def _set_task_color(self, tid):
        c = colorchooser.askcolor(parent=self.root)
        if c and c[1]:
            set_task_font(self.con, tid, color=c[1])
            self.refresh()

    def _reset_task_font(self, tid):
        con = self.con
        con.execute(
            "UPDATE tasks SET font_family=NULL, font_size=NULL, font_bold=0, font_italic=0, font_color=NULL WHERE id=?",
            (tid,),
        )
        con.commit()
        self.refresh()

    def _add_sub(self, tid):
        text = self._ask_string(self.t("subtask"), self.t("subtask"))
        if text:
            add_task(self.con, text, parent_id=tid, cb_form=self.cb_form, cb_mark=self.cb_mark)
            self.refresh()

    def _archive(self, tid, val):
        set_archived_cascade(self.con, tid, val)
        self.refresh()

    def _archive_all(self, val):
        tasks = all_tasks(self.con)
        for t in tasks:
            if t["parent_id"] is None:
                set_archived_cascade(self.con, t["id"], val)
        self.refresh()

    def _delete(self, tid):
        delete_task_cascade(self.con, tid)
        self.status.config(text=self.t("msg_deleted"))
        self.refresh()

    def _delete_forever(self, tid):
        try:
            self.root.tk.call("tk::MenuUnpost", ".")
        except Exception:
            pass
        if messagebox.askyesno(self.t("delete_forever"), self.t("confirm_delete_forever")):
            delete_task_cascade(self.con, tid)
            self.status.config(text=self.t("msg_deleted"))
            self.refresh()

    def _delete_done_all(self):
        if not messagebox.askyesno(self.t("delete_done_all"), self.t("confirm_delete_done")):
            return
        tasks = all_tasks(self.con)
        for t in tasks:
            if t["done"] and not t["archived"]:
                delete_task_cascade(self.con, t["id"])
        self.refresh()

    def _clear_archive(self):
        if not messagebox.askyesno(self.t("clear_archive"), self.t("confirm_clear_archive")):
            return
        tasks = all_tasks(self.con)
        for t in tasks:
            if t["archived"]:
                delete_task_cascade(self.con, t["id"])
        self.refresh()

    def _toggle_select_all(self):
        tasks = all_tasks(self.con)
        if self.tab == "active":
            show = [t for t in tasks if not t["archived"] and not t["done"]]
        elif self.tab == "done":
            show = [t for t in tasks if not t["archived"] and t["done"]]
        elif self.tab == "arch":
            show = [t for t in tasks if t["archived"]]
        else:
            show = list(tasks)
        all_done = all(t["done"] for t in show) if show else False
        for t in show:
            set_done_cascade(self.con, t["id"], 0 if all_done else 1)
        self.refresh()

    # ------------------------------------------------------------------
    def _on_paste_entry(self, event=None):
        try:
            text = self.root.clipboard_get()
        except Exception:
            return "break"
        if not text:
            return "break"
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if len(lines) <= 1:
            self.entry.insert("insert", text)
            return "break"
        for ln in lines:
            add_task(self.con, ln, cb_form=self.cb_form, cb_mark=self.cb_mark)
        self.status.config(text=self.t("paste_done") % len(lines))
        self.refresh()
        return "break"

    def _paste_tasks(self):
        try:
            text = self.root.clipboard_get()
        except Exception:
            messagebox.showinfo(self.t("paste_tasks"), self.t("paste_empty"))
            return
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            messagebox.showinfo(self.t("paste_tasks"), self.t("paste_empty"))
            return
        for ln in lines:
            add_task(self.con, ln, cb_form=self.cb_form, cb_mark=self.cb_mark)
        self.status.config(text=self.t("paste_done") % len(lines))
        self.refresh()

    # ------------------------------------------------------------------
    def _search_tasks(self):
        q = self._ask_string(self.t("search_title"), self.t("search_prompt"))
        if not q:
            return
        q = q.strip().lower()
        if not q:
            return
        tasks = all_tasks(self.con)
        found = [t for t in tasks if q in (t["text"] or "").lower()]
        win = tk.Toplevel(self.root)
        win.title(self.t("search_title"))
        win.geometry("420x420")
        win.configure(bg=self.pal["panel"])
        win.transient(self.root)
        tk.Label(win, text=self.t("search_results") % len(found), bg=self.pal["panel"],
                 fg=self.pal["fg"], font=self.f_small).pack(pady=6)
        frame = tk.Frame(win, bg=self.pal["panel"])
        frame.pack(fill="both", expand=True, padx=8, pady=8)
        lb = tk.Listbox(frame, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                        font=self.f_task, relief="flat", highlightthickness=1,
                        highlightbackground=self.pal["border"])
        vbar = tk.Scrollbar(frame, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=vbar.set)
        lb.pack(side="left", fill="both", expand=True)
        vbar.pack(side="right", fill="y")
        if not found:
            lb.insert("end", self.t("search_no_results"))
        else:
            for t in found:
                mark = "x" if t["done"] else " "
                lb.insert("end", "[%s] %s" % (mark, t["text"]))
        tk.Button(win, text="OK", bd=0, bg=self.pal["accent"], fg=self.pal["accent_fg"],
                  font=self.f_small, padx=12, pady=3, command=win.destroy).pack(pady=6)

    # ------------------------------------------------------------------
    def _export_json(self):
        path = filedialog.asksaveasfilename(defaultextension=".json",
                                            filetypes=[("JSON", "*.json")],
                                            parent=self.root)
        if not path:
            return
        try:
            tasks = all_tasks(self.con)
            data = [dict(t) for t in tasks]
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            self.status.config(text=self.t("export_done") % len(data))
        except Exception as e:
            log_error("export_json", e)
            messagebox.showerror(self.t("export_json"), str(e))

    def _export_md(self):
        path = filedialog.asksaveasfilename(defaultextension=".md",
                                            filetypes=[("Markdown", "*.md")],
                                            parent=self.root)
        if not path:
            return
        try:
            tasks = all_tasks(self.con)
            lines = []
            for t in tasks:
                mark = "x" if t["done"] else " "
                lines.append("- [%s] %s" % (mark, t["text"]))
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            self.status.config(text=self.t("export_done") % len(tasks))
        except Exception as e:
            log_error("export_md", e)
            messagebox.showerror(self.t("export_md"), str(e))

    def _import_json(self):
        path = filedialog.askopenfilename(filetypes=[("JSON", "*.json")], parent=self.root)
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            count = 0
            for item in data:
                if isinstance(item, dict) and item.get("text"):
                    add_task(self.con, item["text"],
                             done=1 if item.get("done") else 0,
                             archived=1 if item.get("archived") else 0)
                    count += 1
            self.status.config(text=self.t("import_done") % count)
            self.refresh()
        except Exception as e:
            log_error("import_json", e)
            messagebox.showerror(self.t("import_json"), self.t("import_error") % e)

    def _export_ics(self):
        path = filedialog.asksaveasfilename(defaultextension=".ics",
                                            filetypes=[("iCalendar", "*.ics")],
                                            parent=self.root)
        if not path:
            return
        try:
            rows = self.con.execute("SELECT date, text FROM events").fetchall()
            lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TaskFlow//RU"]
            for r in rows:
                d = r["date"].replace("-", "")
                lines += [
                    "BEGIN:VEVENT",
                    "UID:%s@taskflow" % d,
                    "DTSTAMP:%s" % _now().replace("-", "").replace(" ", "T").replace(":", ""),
                    "DTSTART;VALUE=DATE:%s" % d,
                    "SUMMARY:%s" % r["text"].replace("\n", " "),
                    "END:VEVENT",
                ]
            lines.append("END:VCALENDAR")
            with open(path, "w", encoding="utf-8") as f:
                f.write("\r\n".join(lines))
            self.status.config(text=self.t("export_done") % len(rows))
        except Exception as e:
            log_error("export_ics", e)
            messagebox.showerror(self.t("export_ics"), str(e))

    def _import_ics(self):
        path = filedialog.askopenfilename(filetypes=[("iCalendar", "*.ics")], parent=self.root)
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
            count = 0
            summary = None
            date_str = None
            for line in lines:
                if line.startswith("SUMMARY:"):
                    summary = line[len("SUMMARY:"):].strip()
                elif line.startswith("DTSTART"):
                    date_str = line.split(":")[-1].strip()[:8]
                    if len(date_str) == 8:
                        date_str = "%s-%s-%s" % (date_str[:4], date_str[4:6], date_str[6:8])
                elif line.startswith("END:VEVENT"):
                    if summary and date_str:
                        exists = self.con.execute(
                            "SELECT 1 FROM events WHERE date=? AND text=?",
                            (date_str, summary)).fetchone()
                        if not exists:
                            add_event(self.con, date_str, summary)
                            count += 1
                    summary = None
                    date_str = None
            self.status.config(text=self.t("import_done") % count)
            self.refresh()
        except Exception as e:
            log_error("import_ics", e)
            messagebox.showerror(self.t("import_ics"), str(e))

    # ------------------------------------------------------------------
    def _stats(self):
        tasks = all_tasks(self.con)
        total = len(tasks)
        active = sum(1 for t in tasks if not t["archived"] and not t["done"])
        done = sum(1 for t in tasks if not t["archived"] and t["done"])
        arch = sum(1 for t in tasks if t["archived"])
        now = datetime.now()
        d7 = now - timedelta(days=7)
        d30 = now - timedelta(days=30)
        c7 = 0
        c30 = 0
        for t in tasks:
            if t["done"] and t["done_at"]:
                try:
                    dt = datetime.strptime(t["done_at"][:19], "%Y-%m-%d %H:%M:%S")
                except Exception:
                    continue
                if dt >= d7:
                    c7 += 1
                if dt >= d30:
                    c30 += 1
        lines = [
            self.t("stats_total") % total,
            self.t("stats_active") % active,
            self.t("stats_done") % done,
            self.t("stats_arch") % arch,
            self.t("stats_7d") % c7,
            self.t("stats_30d") % c30,
        ]
        win = tk.Toplevel(self.root)
        win.title(self.t("stats_title"))
        win.geometry("320x260")
        win.configure(bg=self.pal["panel"])
        win.transient(self.root)
        for ln in lines:
            tk.Label(win, text=ln, bg=self.pal["panel"], fg=self.pal["fg"],
                     font=self.f_task, anchor="w").pack(fill="x", padx=12, pady=4)
        tk.Button(win, text="OK", bd=0, bg=self.pal["accent"], fg=self.pal["accent_fg"],
                  font=self.f_small, padx=12, pady=3, command=win.destroy).pack(pady=8)

    # ------------------------------------------------------------------
    def _show_errors(self):
        win = tk.Toplevel(self.root)
        win.title(self.t("errors_title"))
        win.geometry("640x480")
        win.configure(bg=self.pal["panel"])
        win.transient(self.root)
        frame = tk.Frame(win, bg=self.pal["panel"])
        frame.pack(fill="both", expand=True, padx=8, pady=8)
        text = tk.Text(frame, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                       font=self.f_small, relief="flat", wrap="word",
                       highlightthickness=1, highlightbackground=self.pal["border"])
        vbar = tk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=vbar.set)
        text.pack(side="left", fill="both", expand=True)
        vbar.pack(side="right", fill="y")
        content = read_errors()
        if not content:
            content = self.t("msg_no_errors")
        text.insert("end", content)
        text.config(state="disabled")

        def copy_errors():
            self.root.clipboard_clear()
            self.root.clipboard_append(content)
            self.status.config(text=self.t("msg_copied"))

        def clear_errors():
            try:
                open(LOG_PATH, "w", encoding="utf-8").close()
                text.config(state="normal")
                text.delete("1.0", "end")
                text.insert("end", self.t("msg_no_errors"))
                text.config(state="disabled")
                self.status.config(text=self.t("errors_cleared"))
            except Exception as e:
                log_error("clear_errors", e)

        btns = tk.Frame(win, bg=self.pal["panel"])
        btns.pack(pady=6)
        tk.Button(btns, text=self.t("errors_copy"), bd=0, bg=self.pal["accent"],
                  fg=self.pal["accent_fg"], font=self.f_small, padx=12, pady=3,
                  command=copy_errors).pack(side="left", padx=4)
        tk.Button(btns, text=self.t("errors_clear"), bd=0, bg=self.pal["tab_bg"],
                  fg=self.pal["fg"], font=self.f_small, padx=12, pady=3,
                  command=clear_errors).pack(side="left", padx=4)
        tk.Button(btns, text="OK", bd=0, bg=self.pal["accent"], fg=self.pal["accent_fg"],
                  font=self.f_small, padx=12, pady=3, command=win.destroy).pack(side="left", padx=4)

    # ------------------------------------------------------------------
    def _show_help(self):
        win = tk.Toplevel(self.root)
        win.title(self.t("help_title"))
        win.geometry("640x560")
        win.configure(bg=self.pal["panel"])
        win.transient(self.root)
        frame = tk.Frame(win, bg=self.pal["panel"])
        frame.pack(fill="both", expand=True, padx=8, pady=8)
        text = tk.Text(frame, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                       font=self.f_small, relief="flat", wrap="word",
                       highlightthickness=1, highlightbackground=self.pal["border"])
        vbar = tk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=vbar.set)
        text.pack(side="left", fill="both", expand=True)
        vbar.pack(side="right", fill="y")
        text.insert("end", self.t("help_text"))
        text.config(state="disabled")
        tk.Button(win, text="OK", bd=0, bg=self.pal["accent"], fg=self.pal["accent_fg"],
                  font=self.f_small, padx=12, pady=3, command=win.destroy).pack(pady=6)

    # ------------------------------------------------------------------
    def _sync_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg=self.pal["menu_fg"],
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=0)
        services = [
            ("yandex", self.t("sync_yandex")),
            ("mail", self.t("sync_mail")),
            ("google", self.t("sync_google")),
            ("outlook", self.t("sync_outlook")),
            ("exchange", self.t("sync_exchange")),
            ("api", self.t("sync_api")),
        ]
        for key, label in services:
            sub = tk.Menu(m, tearoff=0, bg=self.pal["row_alt"], fg=self.pal["menu_fg"],
                          activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                          font=self.f_small, bd=0)
            sub.add_command(label=self.t("sync_configure"),
                            command=lambda k=key, l=label: self._configure_sync(k, l))
            if key in ("yandex", "mail"):
                sub.add_command(label=self.t("sync_cal"),
                                command=lambda k=key: self._sync_calendar_caldav_bg(k))
                sub.add_command(label=self.t("sync_notes_webdav"),
                                command=lambda k=key: self._sync_notes_webdav_bg(k))
                sub.add_command(label="Записать события в календарь",
                                command=lambda k=key: self._sync_calendar_write_bg(k))
            if key == "api":
                sub.add_command(label=self.t("sync_notes_json"),
                                command=lambda k=key: self._sync_notes_json_bg(k))
            m.add_cascade(label=label, menu=sub)
        return m

    def _configure_sync(self, key, label):
        title = self.t("sync_config_title") % label
        fields = []
        if key in ("yandex", "mail"):
            fields = [
                ("url", "sync_url", get_setting(self.con, "sync_%s_url" % key)),
                ("login", "sync_login", get_setting(self.con, "sync_%s_login" % key)),
                ("token", "sync_token", get_setting(self.con, "sync_%s_token" % key)),
            ]
        elif key in ("google", "outlook", "exchange"):
            fields = [
                ("url", "sync_url", get_setting(self.con, "sync_%s_url" % key)),
                ("token", "sync_token", get_setting(self.con, "sync_%s_token" % key)),
            ]
        else:
            fields = [
                ("url", "sync_url", get_setting(self.con, "sync_%s_url" % key)),
                ("login", "sync_login", get_setting(self.con, "sync_%s_login" % key)),
                ("token", "sync_token", get_setting(self.con, "sync_%s_token" % key)),
            ]
        result = self._sync_dialog(title, fields)
        if result is None:
            return
        for name, _, _ in fields:
            set_setting(self.con, "sync_%s_%s" % (key, name), result.get(name, ""))
        messagebox.showinfo(title, self.t("sync_saved"))
        self.status.config(text=self.t("sync_saved"))

    def _sync_dialog(self, title, fields):
        win = tk.Toplevel(self.root)
        win.title(title)
        win.configure(bg=self.pal["panel"])
        win.transient(self.root)
        win.resizable(False, False)
        entries = {}
        for i, (name, label_key, default) in enumerate(fields):
            tk.Label(win, text=self.t(label_key), bg=self.pal["panel"],
                     fg=self.pal["fg"], font=self.f_small).grid(
                row=i, column=0, sticky="w", padx=10, pady=4)
            e = tk.Entry(win, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                         insertbackground=self.pal["accent"], font=self.f_small,
                         width=44, relief="flat", highlightthickness=1,
                         highlightbackground=self.pal["border"])
            e.insert(0, default or "")
            if name == "token":
                e.config(show="*")
            e.grid(row=i, column=1, sticky="we", padx=10, pady=4)
            entries[name] = e
        result = {"value": None}

        def ok():
            result["value"] = {k: v.get().strip() for k, v in entries.items()}
            win.destroy()

        def cancel():
            result["value"] = None
            win.destroy()

        btns = tk.Frame(win, bg=self.pal["panel"])
        btns.grid(row=len(fields), column=0, columnspan=2, pady=8)
        tk.Button(btns, text="OK", bd=0, bg=self.pal["accent"], fg=self.pal["accent_fg"],
                  font=self.f_small, padx=12, pady=3, command=ok).pack(side="left", padx=4)
        tk.Button(btns, text="Cancel", bd=0, bg=self.pal["tab_bg"], fg=self.pal["fg"],
                  font=self.f_small, padx=12, pady=3, command=cancel).pack(side="left", padx=4)
        win.bind("<Return>", lambda e: ok())
        win.bind("<Escape>", lambda e: cancel())
        self._center_win(win)
        win.grab_set()
        self.root.wait_window(win)
        return result["value"]

    # ------------------------------------------------------------------
    def _run_sync_bg(self, fn, *args):
        if self._sync_running:
            self.status.config(text="Синхронизация уже выполняется…")
            return
        self._sync_running = True
        self._sync_dots = 0
        self._sync_started = datetime.now()

        def _animate():
            if not self._sync_running:
                return
            if (datetime.now() - self._sync_started).total_seconds() > 120:
                self._sync_running = False
                self.status.config(text=self.t("sync_bg_error") % "timeout")
                return
            self._sync_dots = (self._sync_dots + 1) % 4
            self.status.config(text=self.t("sync_bg_started") + "." * self._sync_dots)
            self._sync_anim_job = self.root.after(300, _animate)

        _animate()

        def worker():
            try:
                result = fn(*args)
                self._sync_queue.put(("ok", result))
            except Exception as e:
                self._sync_queue.put(("err", e))

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(100, self._poll_sync)

    def _poll_sync(self):
        try:
            kind, payload = self._sync_queue.get_nowait()
            self._sync_running = False
            if self._sync_anim_job is not None:
                try:
                    self.root.after_cancel(self._sync_anim_job)
                except Exception:
                    pass
                self._sync_anim_job = None
            if kind == "ok":
                self.status.config(text=str(payload) if payload else self.t("sync_bg_done"))
                self._notify(self.t("sync_menu"), str(payload) if payload else self.t("sync_bg_done"))
            else:
                log_error("sync_bg", payload)
                messagebox.showerror(self.t("sync_menu"), self.t("sync_bg_error") % payload)
                self._notify(self.t("sync_menu"), self.t("sync_bg_error") % payload)
            self.refresh()
        except queue.Empty:
            self.root.after(100, self._poll_sync)

    def _sync_calendar_caldav_bg(self, key):
        self._run_sync_bg(self._sync_calendar_caldav_worker, key)

    def _sync_calendar_caldav_worker(self, key):
        url = get_setting(self.con, "sync_%s_url" % key)
        login = get_setting(self.con, "sync_%s_login" % key)
        password = get_setting(self.con, "sync_%s_token" % key)
        if not url or not login or not password:
            raise RuntimeError(self.t("sync_fill_fields"))
        try:
            import caldav
        except ImportError:
            raise RuntimeError(self.t("sync_need_caldav"))
        client = caldav.DAVClient(url=url, username=login, password=password)
        principal = client.principal()
        calendars = principal.calendars()
        if not calendars:
            raise RuntimeError(self.t("sync_cal_no_calendars"))
        cal = calendars[0]
        start = datetime.now() - timedelta(days=30)
        end = datetime.now() + timedelta(days=30)
        events = cal.search(start=start, end=end, event=True, expand=True)
        count = 0
        for ev in events:
            try:
                ical = ev.data
                summary = ""
                date_str = ""
                for line in ical.splitlines():
                    if line.startswith("SUMMARY:"):
                        summary = line[len("SUMMARY:"):].strip()
                    elif line.startswith("DTSTART"):
                        date_str = line.split(":")[-1].strip()[:10]
                if summary and date_str:
                    exists = self.con.execute(
                        "SELECT 1 FROM events WHERE date=? AND text=?",
                        (date_str, summary),
                    ).fetchone()
                    if not exists:
                        add_event(self.con, date_str, summary)
                        count += 1
            except Exception:
                continue
        return self.t("sync_cal_done") % count

    def _sync_calendar_write_bg(self, key):
        self._run_sync_bg(self._sync_calendar_write_worker, key)

    def _sync_calendar_write_worker(self, key):
        url = get_setting(self.con, "sync_%s_url" % key)
        login = get_setting(self.con, "sync_%s_login" % key)
        password = get_setting(self.con, "sync_%s_token" % key)
        if not url or not login or not password:
            raise RuntimeError(self.t("sync_fill_fields"))
        try:
            import caldav
        except ImportError:
            raise RuntimeError(self.t("sync_need_caldav"))
        client = caldav.DAVClient(url=url, username=login, password=password)
        principal = client.principal()
        calendars = principal.calendars()
        if not calendars:
            raise RuntimeError(self.t("sync_cal_no_calendars"))
        cal = calendars[0]
        rows = self.con.execute("SELECT date, text FROM events").fetchall()
        count = 0
        for r in rows:
            try:
                ical = (
                    "BEGIN:VCALENDAR\r\n"
                    "VERSION:2.0\r\n"
                    "PRODID:-//TaskFlow//RU\r\n"
                    "BEGIN:VEVENT\r\n"
                    "UID:%s@taskflow\r\n"
                    "DTSTAMP:%s\r\n"
                    "DTSTART;VALUE=DATE:%s\r\n"
                    "SUMMARY:%s\r\n"
                    "END:VEVENT\r\n"
                    "END:VCALENDAR\r\n"
                ) % (r["date"].replace("-", ""), _now().replace("-", "").replace(" ", "T").replace(":", ""),
                     r["date"].replace("-", ""), r["text"].replace("\n", " "))
                cal.save_event(ical)
                count += 1
            except Exception:
                continue
        return self.t("sync_cal_write_done") % count

    def _sync_notes_webdav_bg(self, key):
        self._run_sync_bg(self._sync_notes_webdav_worker, key)

    def _sync_notes_webdav_worker(self, key):
        url = get_setting(self.con, "sync_%s_url" % key)
        login = get_setting(self.con, "sync_%s_login" % key)
        password = get_setting(self.con, "sync_%s_token" % key)
        if not url or not login or not password:
            raise RuntimeError(self.t("sync_fill_fields"))
        try:
            import requests
        except ImportError:
            raise RuntimeError(self.t("sync_need_requests"))
        remote = []
        try:
            r = requests.get(url, auth=(login, password), timeout=15)
            if r.status_code == 200:
                remote = r.json()
                if not isinstance(remote, list):
                    remote = []
        except Exception:
            remote = []
        local = []
        for t in all_tasks(self.con):
            local.append({
                "text": t["text"],
                "done": bool(t["done"]),
                "archived": bool(t["archived"]),
                "parent_id": t["parent_id"],
                "created_at": t["created_at"],
            })
        local_texts = {x["text"] for x in local}
        remote_texts = {x.get("text") for x in remote if isinstance(x, dict)}
        added = 0
        for item in remote:
            if isinstance(item, dict) and item.get("text") and item["text"] not in local_texts:
                add_task(self.con, item["text"],
                         done=1 if item.get("done") else 0,
                         archived=1 if item.get("archived") else 0)
                added += 1
        for item in local:
            if item["text"] not in remote_texts:
                remote.append(item)
        payload = json.dumps(remote, ensure_ascii=False, indent=2)
        r = requests.put(url, data=payload.encode("utf-8"),
                         auth=(login, password), timeout=15)
        if r.status_code not in (200, 201, 204):
            raise RuntimeError(self.t("sync_webdav_error") % r.status_code)
        return self.t("sync_webdav_bidir_done") % (added, 0)

    def _sync_notes_json_bg(self, key):
        self._run_sync_bg(self._sync_notes_json_worker, key)

    def _sync_notes_json_worker(self, key):
        url = get_setting(self.con, "sync_%s_url" % key)
        token = get_setting(self.con, "sync_%s_token" % key)
        if not url:
            raise RuntimeError(self.t("sync_need_url"))
        req = urllib.request.Request(url)
        if token:
            req.add_header("Authorization", "Bearer %s" % token)
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        count = 0
        for item in data:
            if isinstance(item, dict) and item.get("text"):
                exists = self.con.execute(
                    "SELECT 1 FROM tasks WHERE text=?", (item["text"],)
                ).fetchone()
                if not exists:
                    add_task(self.con, item["text"],
                             done=1 if item.get("done") else 0,
                             archived=1 if item.get("archived") else 0)
                    count += 1
        return self.t("sync_notes_loaded") % count

    # ------------------------------------------------------------------
    # Календарь
    # ------------------------------------------------------------------
    def _open_calendar(self):
        if self.cal_win is not None and self.cal_win.winfo_exists():
            self.cal_win.lift()
            return
        win = tk.Toplevel(self.root)
        self.cal_win = win
        win.title(self.t("calendar"))
        win.geometry("460x520")
        win.configure(bg=self.pal["panel"])
        win.transient(self.root)
        win.protocol("WM_DELETE_WINDOW", lambda: self._close_calendar(win))

        now = datetime.now()
        self._cal_year = now.year
        self._cal_month = now.month

        header = tk.Frame(win, bg=self.pal["panel"])
        header.pack(fill="x", padx=8, pady=6)
        tk.Button(header, text="◀", bd=0, bg=self.pal["tab_bg"], fg=self.pal["fg"],
                  font=self.f_small, padx=8, pady=2,
                  command=lambda: self._cal_nav(-1, win)).pack(side="left")
        self._cal_label = tk.Label(header, text="", bg=self.pal["panel"],
                                   fg=self.pal["fg"], font=self.f_title)
        self._cal_label.pack(side="left", expand=True)
        tk.Button(header, text="▶", bd=0, bg=self.pal["tab_bg"], fg=self.pal["fg"],
                  font=self.f_small, padx=8, pady=2,
                  command=lambda: self._cal_nav(1, win)).pack(side="right")

        self._cal_grid = tk.Frame(win, bg=self.pal["panel"])
        self._cal_grid.pack(fill="x", padx=8, pady=4)
        self._cal_text = tk.Text(win, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                                 font=self.f_small, relief="flat", height=10,
                                 highlightthickness=1, highlightbackground=self.pal["border"])
        self._cal_text.pack(fill="both", expand=True, padx=8, pady=4)

        btn = tk.Button(win, text=self.t("cal_add"), bd=0, bg=self.pal["accent"],
                        fg=self.pal["accent_fg"], font=self.f_small, padx=12, pady=4,
                        command=lambda: self._add_event_dialog())
        btn.pack(pady=6)

        self._cal_render(win)

    def _cal_nav(self, delta, win):
        m = self._cal_month + delta
        y = self._cal_year
        if m < 1:
            m = 12
            y -= 1
        elif m > 12:
            m = 1
            y += 1
        self._cal_month = m
        self._cal_year = y
        self._cal_render(win)

    def _cal_render(self, win):
        for w in self._cal_grid.winfo_children():
            w.destroy()
        y = self._cal_year
        m = self._cal_month
        self._cal_label.config(text="%04d-%02d" % (y, m))
        days_busy = busy_dates(self.con)
        today = datetime.now().strftime("%Y-%m-%d")
        import calendar
        first_weekday, num_days = calendar.monthrange(y, m)
        headers = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
        for i, h in enumerate(headers):
            tk.Label(self._cal_grid, text=h, bg=self.pal["panel"], fg=self.pal["muted"],
                     font=self.f_small).grid(row=0, column=i, padx=2, pady=2)
        row = 1
        col = first_weekday
        for day in range(1, num_days + 1):
            date_str = "%04d-%02d-%02d" % (y, m, day)
            busy = date_str in days_busy
            txt = str(day) + ("•" if busy else "")
            bg_cell = self.pal["tab_bg"]
            fg_cell = self.pal["fg"]
            if date_str == today:
                bg_cell = self.pal["accent"]
                fg_cell = self.pal["accent_fg"]
            elif busy and date_str < today:
                fg_cell = self.pal["muted"]
            cell = tk.Label(self._cal_grid, text=txt, bg=bg_cell,
                            fg=fg_cell, font=self.f_small,
                            width=4, height=2, cursor="hand2")
            cell.grid(row=row, column=col, padx=1, pady=1)
            cell.bind("<Button-1>", lambda e, d=date_str: self._cal_select_day(d))
            col += 1
            if col > 6:
                col = 0
                row += 1
        self._cal_text.config(state="normal")
        self._cal_text.delete("1.0", "end")
        self._cal_text.insert("end", self.t("cal_tasks_hdr") + "\n")
        days = sorted(busy_dates(self.con))
        if not days:
            self._cal_text.insert("end", self.t("cal_no_items") + "\n")
        else:
            for day in days:
                self._cal_text.insert("end", day + "\n")
                for kind, ident, val in items_for_day(self.con, day):
                    if kind == "task":
                        t = get_task(self.con, ident)
                        self._cal_text.insert("end", "  • " + (t["text"] if t else "") + "\n")
                    else:
                        self._cal_text.insert("end", "  • " + str(val) + "\n")
        self._cal_text.config(state="disabled")

    def _cal_select_day(self, date_str):
        rows = items_for_day(self.con, date_str)
        self._cal_text.config(state="normal")
        self._cal_text.delete("1.0", "end")
        if not rows:
            self._cal_text.insert("end", self.t("cal_no_items") + "\n")
        else:
            self._cal_text.insert("end", date_str + "\n")
            for kind, ident, val in rows:
                if kind == "task":
                    t = get_task(self.con, ident)
                    self._cal_text.insert("end", "  • " + (t["text"] if t else "") + "\n")
                else:
                    self._cal_text.insert("end", "  • " + str(val) + "\n")
        self._cal_text.config(state="disabled")

    def _close_calendar(self, win):
        try:
            win.destroy()
        except Exception:
            pass
        self.cal_win = None

    def _add_event_dialog(self):
        day = self._ask_string(self.t("cal_title"), "YYYY-MM-DD")
        if not day:
            return
        try:
            datetime.strptime(day.strip(), "%Y-%m-%d")
        except ValueError:
            messagebox.showerror(self.t("cal_title"), self.t("cal_bad_date"))
            return
        txt = self._ask_string(self.t("cal_title"), self.t("cal_ph"))
        if txt:
            add_event(self.con, day.strip(), txt)
            if self.cal_win and self.cal_win.winfo_exists():
                self._cal_render(self.cal_win)

    # ------------------------------------------------------------------
    def _show_panel(self, event=None):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg=self.pal["menu_fg"],
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=0)
        m.add_command(label=self.t("font"), command=self._choose_font)
        m.add_command(label=self.t("size"), command=self._choose_size)
        m.add_command(label=self.t("scale"), command=self._choose_scale)
        m.add_cascade(label=self.t("theme"), menu=self._theme_menu())
        m.add_cascade(label=self.t("lang"), menu=self._lang_menu())
        m.add_cascade(label=self.t("numbering"), menu=self._num_menu())
        m.add_cascade(label=self.t("cb_form"), menu=self._form_menu())
        m.add_cascade(label=self.t("cb_mark"), menu=self._mark_menu())
        m.add_command(label=self.t("menu_fg"), command=self._choose_menu_fg)
        m.add_command(label=self.t("task_fg"), command=self._choose_task_fg)
        m.add_command(label=self.t("task_done_fg"), command=self._choose_task_done_fg)
        m.add_command(label=self.t("bg_color"), command=self._choose_bg)
        m.add_command(label=self.t("autorun") + ": " + (self.t("on") if self.autorun else self.t("off")),
                      command=self._toggle_autorun)
        m.add_separator()
        m.add_cascade(label=self.t("sync_menu"), menu=self._sync_menu())
        m.add_command(label=self.t("calendar"), command=self._open_calendar)
        m.add_command(label=self.t("paste_tasks"), command=self._paste_tasks)
        m.add_command(label=self.t("search"), command=self._search_tasks)
        m.add_command(label=self.t("export_json"), command=self._export_json)
        m.add_command(label=self.t("export_md"), command=self._export_md)
        m.add_command(label=self.t("import_json"), command=self._import_json)
        m.add_command(label=self.t("export_ics"), command=self._export_ics)
        m.add_command(label=self.t("import_ics"), command=self._import_ics)
        m.add_command(label=self.t("stats"), command=self._stats)
        m.add_command(label=self.t("errors"), command=self._show_errors)
        m.add_command(label=self.t("help"), command=self._show_help)
        m.add_command(label=self.t("copy_notes"), command=self._copy_notes)
        m.add_command(label=self.t("copy_errors"), command=self._copy_errors)
        m.add_command(label=self.t("reset_ui"), command=self._reset_ui)
        m.add_command(label=self.t("check_updates"), command=self._check_updates)
        m.add_command(label=self.t("about"),
                      command=lambda: messagebox.showinfo(
                          "%s — %s" % (self.t("about"), APP_TITLE),
                          self.t("about_text")))
        m.add_separator()
        m.add_command(label=self.t("archive_all"), command=lambda: self._archive_all(1))
        m.add_command(label=self.t("restore_all"), command=lambda: self._archive_all(0))
        m.add_command(label=self.t("delete_done_all"), command=self._delete_done_all)
        m.add_command(label=self.t("clear_archive"), command=self._clear_archive)
        m.add_separator()
        m.add_command(label=self.t("close_panel"), command=m.unpost)
        try:
            if event is not None:
                m.tk_popup(event.x_root, event.y_root)
            else:
                m.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())
        finally:
            m.grab_release()

    def _theme_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg=self.pal["menu_fg"],
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=0)
        groups = {
            "Windows 11": ["win11", "win11-dark", "win11-notes", "win11-notes-dark"],
            "Windows 10": ["win10", "win10-dark"],
            "macOS": ["macos", "macos-dark"],
            "Kali Linux": ["kali-dark", "kali-light", "kali-purple"],
            "Ubuntu": ["ubuntu", "ubuntu-dark"],
            "GNOME": ["gnome", "gnome-dark"],
            "KDE": ["kde", "kde-dark"],
        }
        labels = THEME_LABELS.get(self.lang, {})
        for group, keys in groups.items():
            sub = tk.Menu(m, tearoff=0, bg=self.pal["row_alt"], fg=self.pal["menu_fg"],
                          activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                          font=self.f_small, bd=0)
            for k in keys:
                sub.add_command(label=labels.get(k, k), command=lambda kk=k: self._set_theme(kk))
            m.add_cascade(label=group, menu=sub)
        return m

    def _lang_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg=self.pal["menu_fg"],
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=0)
        m.add_command(label="Русский", command=lambda: self._set_lang("ru"))
        m.add_command(label="English", command=lambda: self._set_lang("en"))
        return m

    def _num_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg=self.pal["menu_fg"],
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=0)
        for key, lbl in (("none", "num_none"), ("num", "num_num"), ("alpha", "num_alpha"),
                         ("roman", "num_roman"), ("bullet", "num_bullet")):
            m.add_command(label=self.t(lbl), command=lambda k=key: self._set_num(k))
        return m

    def _form_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg=self.pal["menu_fg"],
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=0)
        for key, lbl in (("square", "form_square"), ("round", "form_round"), ("circle", "form_circle")):
            m.add_command(label=self.t(lbl), command=lambda k=key: self._set_form(k))
        return m

    def _mark_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg=self.pal["menu_fg"],
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=0)
        for key, lbl in (("check", "mark_check"), ("heart", "mark_heart"),
                         ("star", "mark_star"), ("cross", "mark_cross")):
            m.add_command(label=self.t(lbl), command=lambda k=key: self._set_mark(k))
        return m

    def _set_theme(self, key):
        if key not in THEMES:
            return
        self.theme_name = key
        set_setting(self.con, "theme", key)
        self._apply_palette()
        self._build_ui()
        self.refresh()

    def _set_lang(self, lang):
        self.lang = lang
        set_setting(self.con, "lang", lang)
        self._build_ui()
        self.refresh()

    def _set_num(self, key):
        self.numbering = key
        set_setting(self.con, "numbering", key)
        self.refresh()

    def _set_form(self, key):
        self.cb_form = key
        set_setting(self.con, "cb_form", key)
        set_all_style(self.con, cb_form=key)
        self.refresh()

    def _set_mark(self, key):
        self.cb_mark = key
        set_setting(self.con, "cb_mark", key)
        set_all_style(self.con, cb_mark=key)
        self.refresh()

    def _choose_font(self):
        win = tk.Toplevel(self.root)
        win.title(self.t("font"))
        win.configure(bg=self.pal["panel"])
        frame = tk.Frame(win, bg=self.pal["panel"])
        frame.pack(fill="both", expand=True, padx=8, pady=8)
        lb = tk.Listbox(frame, height=10, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                        font=self.f_small, relief="flat", highlightthickness=1,
                        highlightbackground=self.pal["border"])
        vbar = tk.Scrollbar(frame, orient="vertical", command=lb.yview)
        lb.configure(yscrollcommand=vbar.set)
        lb.pack(side="left", fill="both", expand=True)
        vbar.pack(side="right", fill="y")
        for f in FONT_FAMILIES:
            lb.insert("end", f)
        def ok():
            sel = lb.curselection()
            if sel:
                self.font_family = FONT_FAMILIES[sel[0]]
                set_setting(self.con, "font_family", self.font_family)
                self._make_fonts()
                self._build_ui()
                self.refresh()
                messagebox.showinfo(self.t("font"), self.t("msg_fontok"))
            win.destroy()
        tk.Button(win, text="OK", bd=0, bg=self.pal["accent"], fg=self.pal["accent_fg"],
                  font=self.f_small, padx=12, pady=4, command=ok).pack(pady=6)

    def _choose_size(self):
        val = self._ask_integer(self.t("size"), self.t("size"),
                                initial=self.task_font_size, minvalue=7, maxvalue=40)
        if val:
            self.task_font_size = val
            set_setting(self.con, "task_font_size", str(val))
            self._make_fonts()
            self.refresh()

    def _choose_scale(self):
        val = self._ask_integer(self.t("scale"), self.t("scale"),
                                initial=self.scale, minvalue=50, maxvalue=250)
        if val:
            self.scale = val
            set_setting(self.con, "scale", str(val))
            self._make_fonts()
            self._build_ui()
            self.refresh()

    def _choose_bg(self):
        color = colorchooser.askcolor(parent=self.root)
        if color and color[1]:
            self.bg_color = color[1]
            set_setting(self.con, "bg_color", self.bg_color)
            self._apply_palette()
            self._build_ui()
            self.refresh()

    def _choose_menu_fg(self):
        color = colorchooser.askcolor(parent=self.root)
        if color and color[1]:
            self.menu_fg = color[1]
            set_setting(self.con, "menu_fg", self.menu_fg)
            self._apply_palette()
            self._build_ui()
            self.refresh()

    def _choose_task_fg(self):
        color = colorchooser.askcolor(parent=self.root)
        if color and color[1]:
            self.task_fg = color[1]
            set_setting(self.con, "task_fg", self.task_fg)
            self._apply_palette()
            self.refresh()

    def _choose_task_done_fg(self):
        color = colorchooser.askcolor(parent=self.root)
        if color and color[1]:
            self.task_done_fg = color[1]
            set_setting(self.con, "task_done_fg", self.task_done_fg)
            self._apply_palette()
            self.refresh()

    def _reset_ui(self):
        for k in ("theme", "font_family", "task_font_size", "scale", "lang",
                  "numbering", "cb_form", "cb_mark", "bg_color", "alpha",
                  "menu_fg", "task_fg", "task_done_fg"):
            delete_setting(self.con, k)
        self._load_settings()
        self._apply_palette()
        self._make_fonts()
        self._build_ui()
        self.refresh()
        messagebox.showinfo(self.t("reset_ui"), self.t("reset_ui_done"))

    def _check_updates(self):
        try:
            url = "https://api.github.com/repos/yvkholostykh/taskflow/releases/latest"
            req = urllib.request.Request(url, headers={"User-Agent": "TaskFlow"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read().decode("utf-8"))
            latest = str(data.get("tag_name", "")).lstrip("v")
            if latest and latest != VERSION:
                messagebox.showinfo(self.t("check_updates"), self.t("update_found") % (latest, VERSION))
            else:
                messagebox.showinfo(self.t("check_updates"), self.t("update_latest"))
        except Exception as e:
            messagebox.showinfo(self.t("check_updates"), self.t("update_error") % e)

    def _toggle_autorun(self):
        if os.name != "nt":
            messagebox.showinfo(self.t("autorun"), self.t("msg_ar_nonwin"))
            return
        self.autorun = not self.autorun
        set_setting(self.con, "autorun", "1" if self.autorun else "0")
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r"Software\Microsoft\Windows\CurrentVersion\Run",
                                 0, winreg.KEY_SET_VALUE)
            if self.autorun:
                winreg.SetValueEx(key, "TaskFlow", 0, winreg.REG_SZ,
                                  '"%s" "%s"' % (sys.executable, os.path.abspath(__file__)))
                messagebox.showinfo(self.t("autorun"), self.t("msg_ar_on"))
            else:
                try:
                    winreg.DeleteValue(key, "TaskFlow")
                except FileNotFoundError:
                    pass
                messagebox.showinfo(self.t("autorun"), self.t("msg_ar_off"))
            winreg.CloseKey(key)
        except Exception as e:
            log_error("autorun", e)
            messagebox.showinfo(self.t("autorun"), self.t("msg_err_logged"))

    def _copy_notes(self):
        tasks = all_tasks(self.con)
        lines = []
        for t in tasks:
            mark = "x" if t["done"] else " "
            lines.append("[%s] %s" % (mark, t["text"]))
        text = "\n".join(lines)
        self.root.clipboard_clear()
        if text:
            self.root.clipboard_append(text)
        self.status.config(text=self.t("msg_copied"))

    def _copy_errors(self):
        text = read_errors()
        if not text:
            messagebox.showinfo(self.t("about"), self.t("msg_no_errors"))
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.status.config(text=self.t("msg_copied"))

    # ------------------------------------------------------------------
    def _drag_start(self, event):
        self._drag = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _drag_move(self, event):
        if self._drag:
            x = event.x_root - self._drag[0]
            y = event.y_root - self._drag[1]
            self.root.geometry("+%d+%d" % (x, y))

    def _minimize(self):
        self.root.iconify()

    def _cycle_alpha(self):
        vals = [1.0, 0.9, 0.8, 0.7, 0.6]
        try:
            cur = float(self.root.attributes("-alpha"))
        except Exception:
            cur = 1.0
        r = round(cur, 1)
        if r in vals:
            nxt = vals[(vals.index(r) + 1) % len(vals)]
        else:
            nxt = 1.0
        self.alpha = nxt
        set_setting(self.con, "alpha", str(nxt))
        try:
            self.root.attributes("-alpha", nxt)
        except Exception:
            pass

    def _on_map(self, event=None):
        def _later():
            if self.root.winfo_exists():
                self.refresh()
        self.root.after(50, _later)

    def _quit(self):
        try:
            self.con.close()
        except Exception:
            pass
        self.root.destroy()


# ---------------------------------------------------------------------------
def main():
    root = tk.Tk()
    root.withdraw()
    try:
        root.update_idletasks()
        root.update()
    except Exception:
        pass
    try:
        ensure_libs_with_progress(root)
    except Exception as e:
        log_error("ensure_libs", e)
    root.deiconify()
    try:
        app = App(root)
        root.mainloop()
    except (KeyboardInterrupt, SystemExit):
        pass
    except Exception as e:
        log_error("main", e)
        try:
            messagebox.showerror(APP_TITLE, "Критическая ошибка: %s\nПодробности в errors.log" % e)
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()