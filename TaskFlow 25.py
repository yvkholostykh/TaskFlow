# -*- coding: utf-8 -*-
"""
TaskFlow Notes — портативный блокнот-задачник.
Версия 22.2: фикс мерцания задач, объединённое меню правой кнопки,
потокобезопасная синхронизация (локальное соединение SQLite в воркерах).
"""

import os
import sys
import subprocess
import shutil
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
import calendar

APP_TITLE = "TaskFlow"
APP_SUBTITLE = "TaskFlow Notes"
VERSION = "22.2"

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

FONT_FAMILIES = [
    "DejaVu Sans", "Liberation Sans", "Noto Sans", "Cantarell",
    "Segoe UI", "Arial", "Verdana", "Tahoma", "Consolas", "Courier New",
]

TABS = ["active", "done", "arch", "all"]


def _relaunch_detached():
    if os.environ.get("TASKFLOW_PY") == "1":
        return
    if getattr(sys, "frozen", False):
        return
    if sys.executable.lower().endswith("pythonw.exe"):
        return
    env = dict(os.environ)
    env["TASKFLOW_PY"] = "1"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        subprocess.Popen(
            [sys.executable, os.path.abspath(__file__)],
            env=env, cwd=APP_DIR, creationflags=flags, close_fds=True,
        )
    except Exception:
        pass
    sys.exit(0)


if __name__ == "__main__":
    _relaunch_detached()


# ---------------------------------------------------------------------------
# Логи
# ---------------------------------------------------------------------------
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


def log_info(msg):
    try:
        _rotate_log_if_needed()
        with open(LOG_PATH, "a", encoding="utf-8", errors="replace") as f:
            f.write("[%s] [TaskFlow] %s\n" % (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def read_errors():
    try:
        with open(LOG_PATH, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def _cprint(msg):
    out = sys.stdout
    if out is not None:
        try:
            print(msg, flush=True)
        except Exception:
            pass
    log_info(msg)


# ---------------------------------------------------------------------------
# Библиотеки
# ---------------------------------------------------------------------------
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
    os.makedirs(LIBS_DIR, exist_ok=True)
    if LIBS_DIR not in sys.path:
        sys.path.insert(0, LIBS_DIR)

    _cprint("[libs] проверка библиотек…")
    installed, missing = [], []
    for mod, (pkg, purpose) in OPTIONAL_LIBS.items():
        try:
            importlib.import_module(mod)
            installed.append((mod, pkg, purpose))
        except Exception:
            missing.append((mod, pkg, purpose))

    _cprint("[libs] найдено установленных: %d%s" % (
        len(installed), (" (" + ", ".join(p for _, p, _ in installed) + ")") if installed else ""))
    _cprint("[libs] найдено отсутствующих: %d%s" % (
        len(missing), (" (" + ", ".join(p for _, p, _ in missing) + ")") if missing else ""))

    win = lbl = bar = None
    if root is not None:
        try:
            root.update_idletasks(); root.update()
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

    def set_progress(text, frac):
        if win is None:
            return
        try:
            lbl.config(text=text)
            bar.delete("all")
            w = bar.winfo_width() or 440
            bar.create_rectangle(0, 0, int(w * frac), 18, fill="#367bf0", outline="")
            bar.create_rectangle(0, 0, w, 18, outline="#444444")
            win.update_idletasks(); win.update()
            root.update_idletasks(); root.update()
        except Exception:
            pass

    if not missing:
        set_progress("Все библиотеки установлены.", 1.0)
        _cprint("[libs] все библиотеки установлены.")
        if win is not None:
            win.after(800, win.destroy)
        return

    for _, pkg, _ in missing:
        _remove_pkg_dir(pkg)

    total = len(missing)
    for i, (mod, pkg, purpose) in enumerate(missing, 1):
        frac = (i - 1) / total
        _cprint("[libs] скачивание: %s (%s)" % (pkg, purpose))
        set_progress("Скачивается: %s (%s)…" % (pkg, purpose), frac)
        rc = 1
        try:
            p = subprocess.Popen(
                [sys.executable, "-m", "pip", "install", "--target", LIBS_DIR,
                 "--upgrade", "--no-cache-dir", "--progress-bar", "off", pkg],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
            )
            for line in p.stdout or []:
                line = line.strip()
                if not line:
                    continue
                if "Downloading" in line:
                    _cprint("[libs] скачивание: %s" % line[:80])
                elif "Collecting" in line:
                    _cprint("[libs] зависимость: %s" % line[:80])
                elif "Installing" in line or "Building" in line:
                    _cprint("[libs] распаковка: %s" % line[:80])
                if any(k in line for k in ("Downloading", "Collecting", "Installing", "Building")):
                    set_progress("%s: %s" % (pkg, line[:70]), frac)
            p.wait()
            if p.stdout:
                p.stdout.close()
            rc = p.returncode
        except FileNotFoundError as e:
            _cprint("[libs] ошибка: pip не найден — %s" % e)
            log_error("ensure_libs", e)
            continue
        if rc != 0:
            _cprint("[libs] ошибка: не удалось установить %s (код %d)" % (pkg, rc))
            log_error("ensure_libs", RuntimeError("pip failed for %s" % pkg))
            continue
        _cprint("[libs] распаковка: %s завершена" % pkg)
        set_progress("Установлена: %s" % pkg, i / total)

    try:
        importlib.invalidate_caches()
    except Exception:
        pass

    _cprint("[libs] подключение библиотек…")
    still_missing = []
    for mod, (pkg, purpose) in OPTIONAL_LIBS.items():
        try:
            importlib.import_module(mod)
            _cprint("[libs] подключено: %s" % pkg)
        except Exception as e:
            still_missing.append(pkg)
            _cprint("[libs] ошибка подключения: %s — %s" % (pkg, e))

    if still_missing:
        _cprint("[libs] не удалось подключить: %s" % ", ".join(still_missing))
        set_progress("Не удалось: " + ", ".join(still_missing), 1.0)
    else:
        _cprint("[libs] готово")
        set_progress("Готово.", 1.0)
    if win is not None:
        win.after(800, win.destroy)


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
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _blend(c1, c2, t):
    r1, g1, b1 = _rgb(c1)
    r2, g2, b2 = _rgb(c2)
    return _hex((r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t))


# ---------------------------------------------------------------------------
# Нумерация
# ---------------------------------------------------------------------------
def _roman(n):
    if n <= 0:
        return ""
    vals = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
            (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
            (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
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
# База данных
# ---------------------------------------------------------------------------
def db_connect():
    con = sqlite3.connect(DB_PATH, timeout=10.0)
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
        font_color TEXT,
        due_at TEXT,
        remind_at TEXT,
        reminded INTEGER DEFAULT 0)"""
    )
    con.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)")
    con.execute(
        """CREATE TABLE IF NOT EXISTS events(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,
        text TEXT NOT NULL,
        created_at TEXT,
        time TEXT,
        task_id INTEGER)"""
    )
    cols = {row[1] for row in con.execute("PRAGMA table_info(tasks)")}
    for col, typ in {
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
        "due_at": "TEXT",
        "remind_at": "TEXT",
        "reminded": "INTEGER DEFAULT 0",
    }.items():
        if col not in cols:
            con.execute("ALTER TABLE tasks ADD COLUMN %s %s" % (col, typ))
    ecols = {row[1] for row in con.execute("PRAGMA table_info(events)")}
    if "time" not in ecols:
        con.execute("ALTER TABLE events ADD COLUMN time TEXT")
    if "task_id" not in ecols:
        con.execute("ALTER TABLE events ADD COLUMN task_id INTEGER")
    con.commit()
    return con


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_setting(con, key):
    row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row is not None else ""


def set_setting(con, key, value):
    con.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    con.commit()


def delete_setting(con, key):
    con.execute("DELETE FROM settings WHERE key=?", (key,))
    con.commit()


def add_task(con, text, done=0, archived=0, parent_id=None,
             cb_form="round", cb_mark="check", due_at=None, remind_at=None):
    con.execute(
        "INSERT INTO tasks(text, done, done_at, archived, parent_id, cb_form, cb_mark, "
        "created_at, due_at, remind_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (text, done, None, archived, parent_id, cb_form, cb_mark, _now(), due_at, remind_at))
    con.commit()
    tid = con.execute("SELECT last_insert_rowid()").fetchone()[0]
    if due_at:
        date_part = due_at[:10]
        time_part = due_at[11:16] if len(due_at) >= 16 else ""
    else:
        date_part = _now()[:10]
        time_part = _now()[11:16]
    con.execute(
        "INSERT INTO events(date, text, created_at, time, task_id) VALUES(?,?,?,?,?)",
        (date_part, text, _now(), time_part, tid))
    con.commit()
    return tid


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
    con.execute("UPDATE tasks SET done=?, done_at=? WHERE id IN (%s)" % ",".join("?" * len(ids)),
                [done, _now() if done else None] + ids)
    con.commit()


def set_archived_cascade(con, tid, archived):
    ids = [tid] + descendants(con, tid)
    con.execute("UPDATE tasks SET archived=? WHERE id IN (%s)" % ",".join("?" * len(ids)),
                [archived] + ids)
    con.commit()


def delete_task_cascade(con, tid):
    ids = [tid] + descendants(con, tid)
    con.execute("DELETE FROM tasks WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)
    con.execute("DELETE FROM events WHERE task_id IN (%s)" % ",".join("?" * len(ids)), ids)
    con.commit()


def rename_task(con, tid, text):
    con.execute("UPDATE tasks SET text=? WHERE id=?", (text, tid))
    con.execute("UPDATE events SET text=? WHERE task_id=?", (text, tid))
    con.commit()


def get_task(con, tid):
    return con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()


def all_tasks(con):
    return con.execute("SELECT * FROM tasks ORDER BY id").fetchall()


def set_task_font(con, tid, family=None, size=None, bold=None, italic=None, color=None):
    sets, args = [], []
    if family is not None:
        sets.append("font_family=?"); args.append(family)
    if size is not None:
        sets.append("font_size=?"); args.append(size)
    if bold is not None:
        sets.append("font_bold=?"); args.append(1 if bold else 0)
    if italic is not None:
        sets.append("font_italic=?"); args.append(1 if italic else 0)
    if color is not None:
        sets.append("font_color=?"); args.append(color)
    if not sets:
        return
    args.append(tid)
    con.execute("UPDATE tasks SET %s WHERE id=?" % ", ".join(sets), args)
    con.commit()


def set_all_style(con, cb_form=None, cb_mark=None):
    if cb_form:
        con.execute("UPDATE tasks SET cb_form=?", (cb_form,))
    if cb_mark:
        con.execute("UPDATE tasks SET cb_mark=?", (cb_mark,))
    con.commit()


def add_event(con, date, text, time="", task_id=None):
    con.execute(
        "INSERT INTO events(date, text, created_at, time, task_id) VALUES(?,?,?,?,?)",
        (date, text, _now(), time, task_id))
    con.commit()


def events_for(con, date):
    return con.execute(
        "SELECT id, text, time, task_id FROM events WHERE date=? ORDER BY time, id", (date,)
    ).fetchall()


def busy_dates(con):
    return {row["date"] for row in con.execute("SELECT date FROM events")}


def items_for_day(con, day):
    return [("event", e["id"], e["text"]) for e in events_for(con, day)]


# ---------------------------------------------------------------------------
# Чекбоксы
# ---------------------------------------------------------------------------
def draw_checkbox(cv, form, state, mark, colors, x1, y1, x2, y2, **kw):
    outline = colors["accent"] if state else colors["border"]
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
        pts = [x1 + r, y1, x2 - r, y1, x2 - r / 2, y1, x2, y1 + r / 2,
               x2, y1 + r, x2, y2 - r, x2, y2 - r / 2, x2 - r / 2, y2,
               x2 - r, y2, x1 + r, y2, x1 + r / 2, y2, x1, y2 - r / 2,
               x1, y2 - r, x1, y1 + r, x1, y1 + r / 2, x1 + r / 2, y1,
               x1 + r, y1]
        cv.create_polygon(pts, outline=outline, width=width, fill=fill, smooth=True, tags=tags)
    else:
        cv.create_rectangle(x1, y1, x2, y2, outline=outline, width=width, fill=fill, tags=tags)
    if state == 1 and mark:
        cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        sym = {"check": "✓", "heart": "♥", "star": "★", "cross": "✕"}.get(mark, "✓")
        cv.create_text(cx, cy, text=sym, fill=colors["accent_fg"],
                       font=("DejaVu Sans", 9), tags=tags)
    elif state == 2:
        cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        cv.create_line(cx - 3, cy, cx + 3, cy, fill=colors["accent_fg"], width=2, tags=tags)


# ---------------------------------------------------------------------------
# Темы
# ---------------------------------------------------------------------------
THEMES = {
    "win11-notes": {
        "panel": "#faf9f8", "row_alt": "#ffffff", "row_hover": "#f0f0f0",
        "fg": "#000000", "muted": "#605e5c", "accent": "#7719aa",
        "accent_fg": "#ffffff", "border": "#d6d5d3",
        "entry_bg": "#ffffff", "entry_fg": "#000000",
        "tab_bg": "#e9e8e7", "tab_active": "#7719aa", "tab_active_fg": "#ffffff",
        "title_bg": "#f4ecfb", "title_fg": "#000000",
        "status_bg": "#f4ecfb", "status_fg": "#605e5c",
        "checkbox_bg": "#ffffff", "checkbox_done": "#7719aa",
        "done_fg": "#999999", "sel_bg": "#e8dcf5", "sel_border": "#7719aa",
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
        "done_fg": "#6a5a78", "sel_bg": "#3a2f4a", "sel_border": "#b98bd6",
    },
    "win11": {
        "panel": "#f3f3f3", "row_alt": "#ffffff", "row_hover": "#eaeaea",
        "fg": "#1a1a1a", "muted": "#605e5c", "accent": "#0067c0",
        "accent_fg": "#ffffff", "border": "#d6d5d3",
        "entry_bg": "#ffffff", "entry_fg": "#1a1a1a",
        "tab_bg": "#e8e8e8", "tab_active": "#0067c0", "tab_active_fg": "#ffffff",
        "title_bg": "#e6e6e6", "title_fg": "#1a1a1a",
        "status_bg": "#e6e6e6", "status_fg": "#605e5c",
        "checkbox_bg": "#ffffff", "checkbox_done": "#0067c0",
        "done_fg": "#999999", "sel_bg": "#d6e6f7", "sel_border": "#0067c0",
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
        "done_fg": "#707070", "sel_bg": "#2a3a4a", "sel_border": "#4cc2ff",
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
        "done_fg": "#a0a0a5", "sel_bg": "#d6e6fb", "sel_border": "#007aff",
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
        "done_fg": "#6a6a6e", "sel_bg": "#1e2e4a", "sel_border": "#0a84ff",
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
        "done_fg": "#6a6a6a", "sel_bg": "#24344f", "sel_border": "#367bf0",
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
        "done_fg": "#999999", "sel_bg": "#d6e6fb", "sel_border": "#367bf0",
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
        "done_fg": "#6a5a80", "sel_bg": "#3a2a4a", "sel_border": "#9b59b6",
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
        "done_fg": "#a0a0a0", "sel_bg": "#fbe0d4", "sel_border": "#e95420",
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
        "done_fg": "#707070", "sel_bg": "#4a2e1a", "sel_border": "#e95420",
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
        "done_fg": "#999999", "sel_bg": "#d6e6fb", "sel_border": "#3584e4",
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
        "done_fg": "#6a6a6a", "sel_bg": "#22354f", "sel_border": "#3584e4",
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
        "done_fg": "#a0a0a0", "sel_bg": "#d6effa", "sel_border": "#3daee9",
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
        "done_fg": "#6a6c6e", "sel_bg": "#1e3644", "sel_border": "#3daee9",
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
        "done_fg": "#999999", "sel_bg": "#d6e6f7", "sel_border": "#0078d7",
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
        "done_fg": "#707070", "sel_bg": "#1e344a", "sel_border": "#0078d7",
    },
}

OS_STYLES = {k: {"radius": 6, "accent_line": True, "titlebar": "fluent"} for k in THEMES}
OS_STYLES.update({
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
})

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
    "en": {k: k for k in THEMES},
}

DEFAULTS = {
    "theme": "win11-notes", "font_family": "DejaVu Sans", "task_font_size": "11",
    "scale": "100", "lang": "ru", "numbering": "none", "cb_form": "round",
    "cb_mark": "check", "bg_color": "", "alpha": "1.0", "autorun": "0",
    "menu_fg": "", "task_fg": "", "task_done_fg": "",
}


# ---------------------------------------------------------------------------
# Приложение
# ---------------------------------------------------------------------------
class App:
    RESIZE_MARGIN = 6

    def __init__(self, root):
        self.root = root
        self.tab = "active"
        self._drag = None
        self._resize = None
        self._rebuilding = False
        self._wheel_accum = 0
        self._geometry_saved = "720x760+100+100"
        self._resize_job = None
        self._sync_queue = queue.Queue()
        self._sync_running = False
        self._selected_id = None
        self._active_menu = None
        self._menu_open = False
        self._row_frames = {}
        self._row_labels = {}
        self._last_sig = None
        self._cal_year = datetime.now().year
        self._cal_month = datetime.now().month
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
        self._schedule_reminder_check()
        self.refresh()
        self._show_files_info_once()

    # ------------------------------------------------------------------
    # Настройки
    # ------------------------------------------------------------------
    def _load_settings(self):
        self.theme_name = get_setting(self.con, "theme") or "win11-notes"
        if self.theme_name not in THEMES:
            self.theme_name = "win11-notes"
        self.font_family = get_setting(self.con, "font_family") or "DejaVu Sans"
        if self.font_family not in FONT_FAMILIES:
            self.font_family = "DejaVu Sans"
        try:
            self.task_font_size = int(get_setting(self.con, "task_font_size") or 11)
        except ValueError:
            self.task_font_size = 11
        try:
            self.scale = int(get_setting(self.con, "scale") or 100)
        except ValueError:
            self.scale = 100
        self.lang = get_setting(self.con, "lang") or "ru"
        if self.lang not in ("ru", "en"):
            self.lang = "ru"
        self.numbering = get_setting(self.con, "numbering") or "none"
        self.cb_form = get_setting(self.con, "cb_form") or "round"
        self.cb_mark = get_setting(self.con, "cb_mark") or "check"
        self.bg_color = get_setting(self.con, "bg_color") or ""
        try:
            self.alpha = float(get_setting(self.con, "alpha") or 1.0)
        except ValueError:
            self.alpha = 1.0
        self.autorun = get_setting(self.con, "autorun") == "1"
        self.menu_fg = "#000000"
        self.task_fg = get_setting(self.con, "task_fg") or ""
        self.task_done_fg = get_setting(self.con, "task_done_fg") or ""

    def _apply_palette(self):
        self.pal = dict(THEMES[self.theme_name])
        self.os_style = OS_STYLES.get(self.theme_name,
                                      {"radius": 6, "accent_line": True, "titlebar": "fluent"})
        if self.bg_color:
            self.pal["panel"] = self.bg_color
            self.pal["tab_active"] = self.bg_color
            self.pal["title_bg"] = self.bg_color
            self.pal["status_bg"] = self.bg_color
        self.pal["menu_fg"] = "#000000"
        self.pal["task_fg"] = self.task_fg or self.pal["fg"]
        self.pal["task_done_fg"] = self.task_done_fg or self.pal["done_fg"]

    def _make_fonts(self):
        try:
            dpi = self.root.winfo_fpixels("1i")
        except Exception:
            dpi = 96
        k = max(0.75, min(1.5, dpi / 96.0))
        ui = max(8, int(10 * k))
        self.f_small = (self.font_family, max(7, ui - 2))
        self.f_title = (self.font_family, ui + 1, "bold")
        task = max(8, int(self.task_font_size * k))
        self.f_task = (self.font_family, task)
        self.f_task_done = (self.font_family, task, "overstrike")

    def _btn(self, parent, text, command, bg_key="tab_bg", fg_key="fg", **kw):
        return tk.Button(
            parent, text=text, command=command, bd=1, relief="solid",
            highlightthickness=0, bg=self.pal[bg_key], fg=self.pal[fg_key],
            activebackground=self.pal["row_hover"], activeforeground=self.pal[fg_key],
            font=self.f_small, padx=10, pady=3, **kw)

    # ------------------------------------------------------------------
    # Сборка UI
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
            self.root.minsize(520, 520)
            self.root.overrideredirect(True)
            try:
                self.root.attributes("-alpha", self.alpha)
            except Exception:
                pass
            pal = self.pal
            self.root.configure(bg=pal["panel"])

            tb = tk.Frame(self.root, bg=pal["title_bg"], height=32,
                          highlightthickness=1, highlightbackground="#000000")
            tb.pack(fill="x", side="top")
            tb.pack_propagate(False)
            lbl = tk.Label(tb, text=self.t("app_title"), bg=pal["title_bg"],
                           fg=pal["title_fg"], font=self.f_title)
            lbl.pack(side="left", padx=12)
            self._btn(tb, "✕", self._quit, bg_key="title_bg", fg_key="title_fg").pack(side="right", padx=4)
            self._btn(tb, "—", self._minimize, bg_key="title_bg", fg_key="title_fg").pack(side="right", padx=2)
            for w in (tb, lbl):
                w.bind("<Button-1>", self._drag_start)
                w.bind("<B1-Motion>", self._drag_move)
                w.bind("<Double-Button-1>", lambda e: self._switch_tab("active"))

            if self.os_style.get("accent_line"):
                tk.Frame(self.root, bg=pal["accent"], height=2).pack(fill="x", side="top")

            tabs = tk.Frame(self.root, bg=pal["panel"])
            tabs.pack(fill="x", side="top", padx=8, pady=(6, 0))
            self.tab_buttons = {}
            self.tab_underlines = {}
            for tab in TABS:
                c = tk.Frame(tabs, bg=pal["panel"])
                c.pack(side="left", padx=2)
                b = self._btn(c, "", lambda t=tab: self._switch_tab(t),
                              bg_key="tab_bg", fg_key="fg")
                b.pack(fill="x")
                ul = tk.Frame(c, bg=pal["panel"], height=2)
                ul.pack(fill="x")
                self.tab_buttons[tab] = b
                self.tab_underlines[tab] = ul
            self._paint_tabs()

            head = tk.Frame(self.root, bg=pal["panel"])
            head.pack(fill="x", side="top", padx=8, pady=8)
            self.entry = tk.Entry(head, bg=pal["entry_bg"], fg=pal["entry_fg"],
                                  insertbackground=pal["accent"], relief="solid",
                                  bd=1, font=self.f_task)
            self.entry.pack(side="left", fill="x", expand=True, ipady=5)
            self.entry.bind("<Return>", lambda e: self._add_task())
            self.entry.bind("<Control-v>", self._on_paste_entry)
            self._btn(head, self.t("add"), self._add_task,
                      bg_key="accent", fg_key="accent_fg").pack(side="left", padx=(6, 2))
            self._btn(head, "☑", self._toggle_select_all).pack(side="left", padx=2)
            self._btn(head, "📅", self._open_calendar).pack(side="left", padx=2)

            alpha_frame = tk.Frame(head, bg=pal["panel"])
            alpha_frame.pack(side="left", padx=(6, 2))
            tk.Label(alpha_frame, text="α", bg=pal["panel"], fg=pal["muted"],
                     font=self.f_small).pack(side="left")
            self.alpha_scale = tk.Scale(
                alpha_frame, from_=0.4, to=1.0, resolution=0.05,
                orient="horizontal", length=90, showvalue=False,
                bg=pal["panel"], fg=pal["fg"], highlightthickness=0, bd=0,
                command=self._on_alpha_change)
            self.alpha_scale.set(self.alpha)
            self.alpha_scale.pack(side="left")

            list_frame = tk.Frame(self.root, bg=pal["panel"])
            list_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))
            self.canvas = tk.Canvas(list_frame, bg=pal["panel"], highlightthickness=0)
            vbar = tk.Scrollbar(list_frame, orient="vertical", command=self.canvas.yview)
            self.canvas.configure(yscrollcommand=vbar.set)
            self.canvas.pack(side="left", fill="both", expand=True)
            vbar.pack(side="right", fill="y")
            self.inner = tk.Frame(self.canvas, bg=pal["panel"])
            self._inner_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
            self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
            self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(self._inner_id, width=e.width))
            for w in (self.canvas, self.inner):
                w.bind("<MouseWheel>", self._on_wheel)
                w.bind("<Button-4>", self._on_wheel)
                w.bind("<Button-5>", self._on_wheel)

            tk.Frame(self.root, bg=pal["border"], height=1).pack(fill="x", side="bottom")
            self.status = tk.Label(self.root, text=self.t("sync_status"),
                                   bg=pal["status_bg"], fg=pal["status_fg"],
                                   font=self.f_small, anchor="w", padx=10)
            self.status.pack(fill="x", side="bottom")

            self._install_resize_handles()
            self.root.after(200, self.refresh)
        finally:
            self._rebuilding = False

    # ------------------------------------------------------------------
    # Перемещение окна
    # ------------------------------------------------------------------
    def _drag_start(self, event):
        self._drag = (event.x_root - self.root.winfo_x(),
                      event.y_root - self.root.winfo_y())

    def _drag_move(self, event):
        if self._drag:
            x = event.x_root - self._drag[0]
            y = event.y_root - self._drag[1]
            self.root.geometry("+%d+%d" % (x, y))

    # ------------------------------------------------------------------
    # Resize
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
            elif name in ("w", "e"):
                f.place(relx=rx, rely=0, relheight=1.0, width=m)
            else:
                f.place(relx=rx, rely=ry, width=m * 2, height=m * 2)
            f.lift()
            f.bind("<Button-1>", lambda e, n=name: self._resize_start(e, n))
            f.bind("<B1-Motion>", self._resize_move)
            f.bind("<ButtonRelease-1>", lambda e: setattr(self, "_resize", None))

    def _resize_start(self, event, edge):
        self._resize = {"edge": edge, "x": event.x_root, "y": event.y_root,
                        "w": self.root.winfo_width(), "h": self.root.winfo_height(),
                        "x0": self.root.winfo_x(), "y0": self.root.winfo_y()}

    def _resize_move(self, event):
        if not self._resize:
            return
        r = self._resize
        dx, dy = event.x_root - r["x"], event.y_root - r["y"]
        x, y, w, h = r["x0"], r["y0"], r["w"], r["h"]
        if "e" in r["edge"]:
            w = max(520, r["w"] + dx)
        if "s" in r["edge"]:
            h = max(520, r["h"] + dy)
        if "w" in r["edge"]:
            nw = max(520, r["w"] - dx)
            x = r["x0"] + (r["w"] - nw); w = nw
        if "n" in r["edge"]:
            nh = max(520, r["h"] - dy)
            y = r["y0"] + (r["h"] - nh); h = nh
        self.root.geometry("%dx%d+%d+%d" % (w, h, x, y))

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
            self.refresh()
        except Exception:
            pass

    def _on_wheel(self, event):
        num = getattr(event, "num", None)
        if num == 4:
            self.canvas.yview_scroll(-1, "units"); return
        if num == 5:
            self.canvas.yview_scroll(1, "units"); return
        delta = getattr(event, "delta", 0)
        if not delta:
            return
        if abs(delta) < 120:
            self.canvas.yview_scroll(-1 if delta > 0 else 1, "units"); return
        self._wheel_accum += delta
        step = int(self._wheel_accum / 120)
        if step:
            self.canvas.yview_scroll(-step, "units")
            self._wheel_accum -= step * 120

    def _on_alpha_change(self, val):
        try:
            a = float(val)
            self.alpha = a
            self.root.attributes("-alpha", a)
            set_setting(self.con, "alpha", str(a))
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Вкладки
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
        self._last_sig = None
        self._paint_tabs()
        self.refresh()

    # ------------------------------------------------------------------
    # Локализация
    # ------------------------------------------------------------------
    def t(self, key):
        return {
            "app_title": "TaskFlow",
            "active": "Активные", "tab_done": "Выполнено", "tab_arch": "В архиве",
            "tab_all": "Просмотр", "add": "Добавить",
            "sync_status": "Синхронизация: локальная база актуальна.",
            "empty_list": "Задач пока нет.",
            "edit": "Изменить", "subtask": "Подзадача", "to_archive": "В архив",
            "restore": "Вернуть", "delete": "Удалить", "delete_forever": "Удалить навсегда",
            "menu_rename": "Переименовать", "menu_add_sub": "Добавить подзадачу",
            "task_font": "Шрифт задачи", "task_bold": "Жирный", "task_italic": "Курсив",
            "task_color": "Цвет текста задачи…", "task_reset_font": "Сбросить шрифт",
            "msg_deleted": "Удалено.", "msg_copied": "Скопировано.",
            "calendar": "Календарь", "cal_add": "Событие на выбранный день…",
            "cal_ph": "Текст события…", "cal_no_items": "На этот день ничего нет.",
            "cal_bad_date": "Неверный формат даты. Используйте YYYY-MM-DD.",
            "search_title": "Поиск задач", "search_prompt": "Введите текст:",
            "search_results": "Найдено: %d", "search_no_results": "Ничего не найдено.",
            "stats": "Статистика", "errors": "Ошибки…", "help": "Справка",
            "close_panel": "Закрыть панель", "about": "О программе",
            "due": "Срок", "remind": "Напоминание",
        }.get(key, key)

    # ------------------------------------------------------------------
    # Диалоги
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
                     width=44, relief="solid", bd=1)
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
        self._btn(btns, "OK", ok, bg_key="accent", fg_key="accent_fg").pack(side="left", padx=4)
        self._btn(btns, "Отмена", cancel).pack(side="left", padx=4)
        win.bind("<Return>", lambda ev: ok())
        win.bind("<Escape>", lambda ev: cancel())
        self._center_win(win)
        win.wait_window(win)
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
                     width=20, relief="solid", bd=1)
        e.insert(0, str(initial))
        e.pack(padx=12, pady=4)
        e.focus_set()
        result = {"value": None}

        def ok():
            try:
                v = int(e.get().strip())
            except ValueError:
                return
            result["value"] = max(minvalue, min(maxvalue, v))
            win.destroy()

        def cancel():
            result["value"] = None
            win.destroy()

        btns = tk.Frame(win, bg=self.pal["panel"])
        btns.pack(pady=8)
        self._btn(btns, "OK", ok, bg_key="accent", fg_key="accent_fg").pack(side="left", padx=4)
        self._btn(btns, "Отмена", cancel).pack(side="left", padx=4)
        win.bind("<Return>", lambda ev: ok())
        win.bind("<Escape>", lambda ev: cancel())
        self._center_win(win)
        win.wait_window(win)
        return result["value"]

    def _ask_datetime(self, title, initial=""):
        win = tk.Toplevel(self.root)
        win.title(title)
        win.configure(bg=self.pal["panel"])
        win.transient(self.root)
        win.resizable(False, False)

        if initial and len(initial) >= 16:
            try:
                dt = datetime.strptime(initial[:16], "%Y-%m-%d %H:%M")
            except Exception:
                dt = datetime.now()
        else:
            dt = datetime.now()
        year, month = dt.year, dt.month
        selected = {"date": dt.strftime("%Y-%m-%d")}

        header = tk.Frame(win, bg=self.pal["panel"])
        header.pack(fill="x", padx=8, pady=6)
        self._btn(header, "◀", lambda: nav(-1)).pack(side="left")
        cal_label = tk.Label(header, text="", bg=self.pal["panel"],
                             fg=self.pal["fg"], font=self.f_title)
        cal_label.pack(side="left", expand=True)
        self._btn(header, "▶", lambda: nav(1)).pack(side="right")

        grid = tk.Frame(win, bg=self.pal["panel"])
        grid.pack(fill="x", padx=8, pady=4)

        fields = tk.Frame(win, bg=self.pal["panel"])
        fields.pack(fill="x", padx=8, pady=4)
        tk.Label(fields, text="Дата (ГГГГ-ММ-ДД):", bg=self.pal["panel"],
                 fg=self.pal["fg"], font=self.f_small).grid(row=0, column=0, sticky="w")
        date_e = tk.Entry(fields, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                          font=self.f_task, relief="solid", bd=1, width=14)
        date_e.insert(0, selected["date"])
        date_e.grid(row=0, column=1, padx=4)
        tk.Label(fields, text="Время (ЧЧ:ММ):", bg=self.pal["panel"],
                 fg=self.pal["fg"], font=self.f_small).grid(row=1, column=0, sticky="w")
        time_e = tk.Entry(fields, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                          font=self.f_task, relief="solid", bd=1, width=14)
        time_e.insert(0, dt.strftime("%H:%M"))
        time_e.grid(row=1, column=1, padx=4)

        result = {"value": None}

        def render():
            for w in grid.winfo_children():
                w.destroy()
            cal_label.config(text="%04d-%02d" % (year, month))
            for i, h in enumerate(["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]):
                tk.Label(grid, text=h, bg=self.pal["panel"], fg=self.pal["muted"],
                         font=self.f_small).grid(row=0, column=i, padx=2, pady=2)
            first, ndays = calendar.monthrange(year, month)
            row, col = 1, first
            for day in range(1, ndays + 1):
                ds = "%04d-%02d-%02d" % (year, month, day)
                bgc = self.pal["accent"] if ds == selected["date"] else self.pal["tab_bg"]
                fgc = self.pal["accent_fg"] if ds == selected["date"] else self.pal["fg"]
                c = tk.Label(grid, text=str(day), bg=bgc, fg=fgc,
                             font=self.f_small, width=4, height=2, cursor="hand2",
                             highlightthickness=1, highlightbackground="#000000")
                c.grid(row=row, column=col, padx=1, pady=1)
                c.bind("<Button-1>", lambda e, d=ds: pick(d))
                col += 1
                if col > 6:
                    col, row = 0, row + 1

        def pick(ds):
            selected["date"] = ds
            date_e.delete(0, "end")
            date_e.insert(0, ds)
            render()

        def nav(delta):
            nonlocal year, month
            m = month + delta
            y = year
            if m < 1: m, y = 12, y - 1
            elif m > 12: m, y = 1, y + 1
            month, year = m, y
            render()

        def ok():
            ds = date_e.get().strip()
            ts = time_e.get().strip()
            try:
                datetime.strptime(ds + " " + ts, "%Y-%m-%d %H:%M")
            except ValueError:
                messagebox.showerror(title, "Неверный формат. Используйте ГГГГ-ММ-ДД и ЧЧ:ММ.")
                return
            result["value"] = ds + " " + ts
            win.destroy()

        def cancel():
            result["value"] = None
            win.destroy()

        btns = tk.Frame(win, bg=self.pal["panel"])
        btns.pack(pady=8)
        self._btn(btns, "OK", ok, bg_key="accent", fg_key="accent_fg").pack(side="left", padx=4)
        self._btn(btns, "Очистить", lambda: (date_e.delete(0, "end"), time_e.delete(0, "end"))).pack(side="left", padx=4)
        self._btn(btns, "Отмена", cancel).pack(side="left", padx=4)
        render()
        self._center_win(win)
        win.wait_window(win)
        return result["value"]

    # ------------------------------------------------------------------
    # Задачи
    # ------------------------------------------------------------------
    def _add_task(self, parent_id=None):
        text = self.entry.get().strip()
        if not text:
            return
        add_task(self.con, text, parent_id=parent_id,
                 cb_form=self.cb_form, cb_mark=self.cb_mark)
        self.entry.delete(0, "end")
        self.refresh()

    def refresh(self):
        tasks = all_tasks(self.con)
        sig = tuple((t["id"], t["text"], t["done"], t["archived"], t["due_at"],
                     t["font_family"], t["font_size"], t["font_bold"], t["font_italic"],
                     t["font_color"], t["cb_form"], t["cb_mark"])
                    for t in tasks)
        if sig == self._last_sig and self._selected_id is not None:
            self._paint_tabs()
            return
        self._last_sig = sig
        self._row_frames.clear()
        self._row_labels.clear()
        for w in self.inner.winfo_children():
            w.destroy()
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
        shown = False
        n = 0
        for root_t in roots:
            if visible(root_t):
                n += 1
                self._row_tree(root_t, n, 0, by_parent, open_children)
                shown = True
            else:
                for ch in by_parent.get(root_t["id"], []):
                    if visible(ch):
                        n += 1
                        self._row_tree(ch, n, 0, by_parent, open_children)
                        shown = True
        if not shown:
            tk.Label(self.inner, text=self.t("empty_list"), bg=self.pal["panel"],
                     fg=self.pal["muted"], font=self.f_task).pack(pady=28)
        self._paint_tabs()

    def _row_tree(self, t, number, depth, by_parent, open_children):
        self._row(t, number, depth, open_children)
        for ch in by_parent.get(t["id"], []):
            self._row_tree(ch, 0, depth + 1, by_parent, open_children)

    def _row(self, t, number, depth, open_children):
        pal = self.pal
        selected = (self._selected_id == t["id"])
        bg = pal["sel_bg"] if selected else (pal["row_alt"] if number % 2 == 0 else pal["panel"])

        due = t["due_at"] if "due_at" in t.keys() else None
        near = False
        if due and not t["done"]:
            try:
                if datetime.strptime(due[:16], "%Y-%m-%d %H:%M") <= datetime.now() + timedelta(hours=24):
                    near = True
            except Exception:
                pass
        if near and not selected:
            bg = "#fff4e5" if pal["panel"].startswith("#f") else "#3a2f1a"

        row = tk.Frame(self.inner, bg=bg,
                       highlightthickness=2 if selected else 0,
                       highlightbackground=pal.get("sel_border", pal["accent"]),
                       highlightcolor=pal.get("sel_border", pal["accent"]))
        row.pack(fill="x", padx=(depth * 16, 0), pady=1 if selected else 0)
        self._row_frames[t["id"]] = row

        cv = tk.Canvas(row, width=24, height=24, bg=bg, highlightthickness=0)
        cv.pack(side="left", padx=(6, 4), pady=2)
        state = 2 if (t["done"] and t["id"] in open_children) else (1 if t["done"] else 0)
        draw_checkbox(cv, t["cb_form"] or "round", state, t["cb_mark"] or "check", pal, 2, 2, 22, 22)
        cv.bind("<Button-1>", lambda e, tid=t["id"], d=t["done"]: self._toggle_done(tid, d))

        prefix = num_prefix(self.numbering, number)
        fam = t["font_family"] if "font_family" in t.keys() and t["font_family"] else self.font_family
        sz = t["font_size"] if "font_size" in t.keys() and t["font_size"] else self.task_font_size
        bold = bool(t["font_bold"]) if "font_bold" in t.keys() else False
        italic = bool(t["font_italic"]) if "font_italic" in t.keys() else False
        style = ""
        if bold: style += "bold "
        if italic: style += "italic "
        if t["done"]: style += "overstrike "
        style = style.strip() or "normal"
        font = (fam, max(7, int(sz)), style)
        fg = t["font_color"] if "font_color" in t.keys() and t["font_color"] else (
            pal["task_done_fg"] if t["done"] else pal["task_fg"])

        text = prefix + t["text"]
        created = t["created_at"] or ""
        due_s = t["due_at"] or ""
        info = []
        if created:
            info.append("созд: " + created[:16])
        if due_s:
            info.append("срок: " + due_s[:16])
        full = text + ("   [" + " | ".join(info) + "]" if info else "")

        lbl = tk.Label(row, text=full, bg=bg, fg=fg, font=font, anchor="w", justify="left")
        lbl.pack(side="left", fill="x", expand=True, pady=3)
        self._row_labels[t["id"]] = lbl

        def select_task(tid=t["id"]):
            old = self._selected_id
            self._selected_id = tid
            self._update_selection(old)

        lbl.bind("<Button-1>", lambda e, tid=t["id"]: select_task(tid))
        lbl.bind("<Double-Button-1>", lambda e, tid=t["id"]: self._edit_task(tid))
        lbl.bind("<Button-3>", lambda e, tid=t["id"]: self._task_menu(e, tid))

    def _update_selection(self, old_id=None):
        pal = self.pal
        for tid in {old_id, self._selected_id}:
            if tid is None:
                continue
            row = self._row_frames.get(tid)
            lbl = self._row_labels.get(tid)
            if row is None:
                continue
            selected = (tid == self._selected_id)
            bg = pal["sel_bg"] if selected else pal["panel"]
            row.configure(bg=bg,
                          highlightthickness=2 if selected else 0,
                          highlightbackground=pal.get("sel_border", pal["accent"]))
            if lbl is not None:
                lbl.configure(bg=bg)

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

    # ------------------------------------------------------------------
    # Меню (единое для окна и задачи)
    # ------------------------------------------------------------------
    def _close_active_menu(self):
        m = self._active_menu
        if m is not None:
            try:
                m.unpost()
            except Exception:
                pass
        self._active_menu = None
        self._menu_open = False

    def _popup_menu(self, menu, x, y):
        if self._menu_open:
            self._close_active_menu()
        self._active_menu = menu
        self._menu_open = True
        try:
            menu.tk_popup(x, y)
        finally:
            self.root.after_idle(self._close_active_menu)

    def _build_context_menu(self, tid=None):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg="#000000",
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=1, relief="solid")
        if tid is not None:
            m.add_command(label="Переименовать", command=lambda: self._edit_task(tid))
            m.add_command(label="Добавить подзадачу", command=lambda: self._add_sub(tid))
            fm = tk.Menu(m, tearoff=0, bg=self.pal["row_alt"], fg="#000000",
                         activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                         font=self.f_small, bd=1, relief="solid")
            for f in FONT_FAMILIES:
                fm.add_command(label=f,
                               command=lambda ff=f, tt=tid: self._set_task_font(tt, family=ff))
            m.add_cascade(label="Шрифт задачи", menu=fm)
            m.add_command(label="Жирный", command=lambda: self._toggle_task_font(tid, "bold"))
            m.add_command(label="Курсив", command=lambda: self._toggle_task_font(tid, "italic"))
            m.add_command(label="Цвет текста задачи…", command=lambda: self._set_task_color(tid))
            m.add_command(label="Сбросить шрифт", command=lambda: self._reset_task_font(tid))
            m.add_separator()
            m.add_command(label="Срок…", command=lambda: self._set_due(tid))
            m.add_command(label="Напоминание…", command=lambda: self._set_remind(tid))
            m.add_separator()
            m.add_command(label="В архив", command=lambda: self._archive(tid, 1))
            m.add_command(label="Вернуть", command=lambda: self._archive(tid, 0))
            m.add_command(label="Удалить", command=lambda: self._delete(tid))
            m.add_command(label="Удалить навсегда", command=lambda: self._delete_forever(tid))
            m.add_separator()
        m.add_command(label="Шрифт", command=self._choose_font)
        m.add_command(label="Размер текста задач", command=self._choose_size)
        m.add_command(label="Масштаб", command=self._choose_scale)
        m.add_cascade(label="Тема", menu=self._theme_menu())
        m.add_cascade(label="Язык", menu=self._lang_menu())
        m.add_cascade(label="Нумерация", menu=self._num_menu())
        m.add_cascade(label="Форма чекбоксов", menu=self._form_menu())
        m.add_cascade(label="Значок чекбоксов", menu=self._mark_menu())
        m.add_command(label="Цвет шрифта меню…", command=self._choose_menu_fg)
        m.add_command(label="Цвет шрифта задач…", command=self._choose_task_fg)
        m.add_command(label="Цвет выполненных задач…", command=self._choose_task_done_fg)
        m.add_command(label="Цвет фона…", command=self._choose_bg)
        m.add_command(label="Автозапуск: " + ("вкл" if self.autorun else "выкл"),
                      command=self._toggle_autorun)
        m.add_separator()
        m.add_cascade(label="Синхронизация", menu=self._sync_menu())
        m.add_command(label="Календарь", command=self._open_calendar)
        m.add_command(label="Вставить задачи", command=self._paste_tasks)
        m.add_command(label="Поиск…", command=self._search_tasks)
        m.add_command(label="Экспорт JSON…", command=self._export_json)
        m.add_command(label="Экспорт Markdown…", command=self._export_md)
        m.add_command(label="Импорт JSON…", command=self._import_json)
        m.add_command(label="Экспорт событий (.ics)…", command=self._export_ics)
        m.add_command(label="Импорт событий (.ics)…", command=self._import_ics)
        m.add_command(label="Статистика", command=self._stats)
        m.add_command(label="Ошибки…", command=self._show_errors)
        m.add_command(label="Справка", command=self._show_help)
        m.add_command(label="Копировать заметки", command=self._copy_notes)
        m.add_command(label="Копировать ошибки", command=self._copy_errors)
        m.add_command(label="Сбросить настройки интерфейса", command=self._reset_ui)
        m.add_command(label="Проверить обновления", command=self._check_updates)
        m.add_command(label="О программе", command=self._about)
        m.add_separator()
        m.add_command(label="Архивировать все", command=lambda: self._archive_all(1))
        m.add_command(label="Вернуть все", command=lambda: self._archive_all(0))
        m.add_command(label="Удалить все выполненные", command=self._delete_done_all)
        m.add_command(label="Очистить архив", command=self._clear_archive)
        m.add_separator()
        m.add_command(label="Закрыть панель", command=m.unpost)
        return m

    def _task_menu(self, event, tid):
        self._close_active_menu()
        m = self._build_context_menu(tid)
        self._popup_menu(m, event.x_root, event.y_root)

    def _show_panel(self, event=None):
        self._close_active_menu()
        m = self._build_context_menu(None)
        x, y = (event.x_root, event.y_root) if event is not None else (
            self.root.winfo_pointerx(), self.root.winfo_pointery())
        self._popup_menu(m, x, y)

    def _set_due(self, tid):
        t = get_task(self.con, tid)
        initial = (t["due_at"] or "")[:16] if t else ""
        val = self._ask_datetime("Срок", initial)
        if val is None:
            return
        self.con.execute("UPDATE tasks SET due_at=? WHERE id=?", (val or None, tid))
        self.con.commit()
        self.refresh()

    def _set_remind(self, tid):
        t = get_task(self.con, tid)
        initial = (t["remind_at"] or "")[:16] if t else ""
        val = self._ask_datetime("Напоминание", initial)
        if val is None:
            return
        self.con.execute("UPDATE tasks SET remind_at=?, reminded=0 WHERE id=?", (val or None, tid))
        self.con.commit()
        self.refresh()

    def _set_task_font(self, tid, family=None, size=None, bold=None, italic=None, color=None):
        set_task_font(self.con, tid, family=family, size=size, bold=bold, italic=italic, color=color)
        self.refresh()

    def _toggle_task_font(self, tid, what):
        t = get_task(self.con, tid)
        if not t:
            return
        if what == "bold":
            set_task_font(self.con, tid, bold=not bool(t["font_bold"]))
        elif what == "italic":
            set_task_font(self.con, tid, italic=not bool(t["font_italic"]))
        self.refresh()

    def _set_task_color(self, tid):
        c = colorchooser.askcolor(parent=self.root)
        if c and c[1]:
            set_task_font(self.con, tid, color=c[1])
            self.refresh()

    def _reset_task_font(self, tid):
        self.con.execute(
            "UPDATE tasks SET font_family=NULL, font_size=NULL, font_bold=0, "
            "font_italic=0, font_color=NULL WHERE id=?", (tid,))
        self.con.commit()
        self.refresh()

    def _add_sub(self, tid):
        text = self._ask_string(self.t("subtask"), self.t("subtask"))
        if text:
            add_task(self.con, text, parent_id=tid,
                     cb_form=self.cb_form, cb_mark=self.cb_mark)
            self.refresh()

    def _archive(self, tid, val):
        set_archived_cascade(self.con, tid, val)
        self.refresh()

    def _delete(self, tid):
        delete_task_cascade(self.con, tid)
        self.status.config(text=self.t("msg_deleted"))
        self.refresh()

    def _delete_forever(self, tid):
        if messagebox.askyesno("Удалить навсегда", "Удалить безвозвратно?", parent=self.root):
            delete_task_cascade(self.con, tid)
            self.refresh()

    def _toggle_select_all(self):
        tasks = all_tasks(self.con)
        show = [t for t in tasks if not t["archived"] and not t["done"]] if self.tab == "active" else tasks
        all_done = all(t["done"] for t in show) if show else False
        for t in show:
            set_done_cascade(self.con, t["id"], 0 if all_done else 1)
        self.refresh()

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
        self.refresh()
        return "break"

    # ------------------------------------------------------------------
    # Календарь
    # ------------------------------------------------------------------
    def _open_calendar(self):
        win = tk.Toplevel(self.root)
        win.title("Календарь")
        win.geometry("560x560")
        win.configure(bg=self.pal["panel"])
        win.transient(self.root)

        header = tk.Frame(win, bg=self.pal["panel"])
        header.pack(fill="x", padx=8, pady=6)
        self._btn(header, "◀", lambda: self._cal_nav(-1, win)).pack(side="left")
        self._cal_label = tk.Label(header, text="", bg=self.pal["panel"],
                                   fg=self.pal["fg"], font=self.f_title)
        self._cal_label.pack(side="left", expand=True)
        self._btn(header, "▶", lambda: self._cal_nav(1, win)).pack(side="right")

        self._cal_grid = tk.Frame(win, bg=self.pal["panel"])
        self._cal_grid.pack(fill="x", padx=8, pady=4)

        self._cal_text = tk.Text(win, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                                 font=self.f_small, relief="solid", bd=1, height=12)
        self._cal_text.pack(fill="both", expand=True, padx=8, pady=4)
        self._cal_render(win)

    def _cal_nav(self, delta, win):
        m = self._cal_month + delta
        y = self._cal_year
        if m < 1: m, y = 12, y - 1
        elif m > 12: m, y = 1, y + 1
        self._cal_month, self._cal_year = m, y
        self._cal_render(win)

    def _cal_render(self, win):
        for w in self._cal_grid.winfo_children():
            w.destroy()
        y, m = self._cal_year, self._cal_month
        self._cal_label.config(text="%04d-%02d" % (y, m))
        busy = busy_dates(self.con)
        today = datetime.now().strftime("%Y-%m-%d")
        first, ndays = calendar.monthrange(y, m)
        for i, h in enumerate(["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]):
            tk.Label(self._cal_grid, text=h, bg=self.pal["panel"], fg=self.pal["muted"],
                     font=self.f_small).grid(row=0, column=i, padx=2, pady=2)
        row, col = 1, first
        for day in range(1, ndays + 1):
            date_str = "%04d-%02d-%02d" % (y, m, day)
            txt = str(day) + ("•" if date_str in busy else "")
            bgc = self.pal["accent"] if date_str == today else self.pal["tab_bg"]
            fgc = self.pal["accent_fg"] if date_str == today else self.pal["fg"]
            cell = tk.Label(self._cal_grid, text=txt, bg=bgc, fg=fgc,
                            font=self.f_small, width=4, height=2, cursor="hand2",
                            highlightthickness=1, highlightbackground="#000000")
            cell.grid(row=row, column=col, padx=1, pady=1)
            cell.bind("<Button-1>", lambda e, d=date_str: self._cal_select_day(d))
            col += 1
            if col > 6:
                col, row = 0, row + 1
        self._cal_text.config(state="normal")
        self._cal_text.delete("1.0", "end")
        if not busy:
            self._cal_text.insert("end", "На этот день ничего нет.\n")
        else:
            for d in sorted(busy):
                self._cal_text.insert("end", d + "\n")
                for _, _, text in items_for_day(self.con, d):
                    self._cal_text.insert("end", "  • " + str(text) + "\n")
        self._cal_text.config(state="disabled")

    def _cal_select_day(self, date_str):
        rows = items_for_day(self.con, date_str)
        self._cal_text.config(state="normal")
        self._cal_text.delete("1.0", "end")
        if not rows:
            self._cal_text.insert("end", "На этот день ничего нет.\n")
        else:
            for _, _, text in rows:
                self._cal_text.insert("end", "• " + str(text) + "\n")
        self._cal_text.config(state="disabled")

    # ------------------------------------------------------------------
    # Будильник и напоминания
    # ------------------------------------------------------------------
    def _schedule_reminder_check(self):
        self.root.after(10_000, self._check_reminders)

    def _check_reminders(self):
        try:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
            rows = self.con.execute(
                """SELECT id, text, remind_at, due_at
                   FROM tasks
                   WHERE reminded=0
                     AND (remind_at IS NOT NULL OR due_at IS NOT NULL)
                     AND done=0
                     AND archived=0"""
            ).fetchall()
            for r in rows:
                target = (r["remind_at"] or r["due_at"] or "").strip()
                if not target:
                    continue
                if len(target) > 16:
                    target = target[:16]
                if target <= now_str:
                    self._fire_reminder(r["id"], r["text"])
                    self.con.execute("UPDATE tasks SET reminded=1 WHERE id=?", (r["id"],))
            self.con.commit()
        except Exception as e:
            log_error("check_reminders", e)
        finally:
            self._schedule_reminder_check()

    def _fire_reminder(self, tid, text):
        title = "Напоминание"
        msg = text
        self.root.after(0, lambda: self._notify(title, msg))
        try:
            self.status.config(text="Напоминание: " + msg)
        except Exception:
            pass

    def _notify(self, title, text):
        try:
            from plyer import notification
            notification.notify(title=title, message=text, timeout=8)
        except Exception:
            try:
                messagebox.showinfo(title, text, parent=self.root)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Меню-настройки
    # ------------------------------------------------------------------
    def _theme_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg="#000000",
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=1, relief="solid")
        groups = {
            "Windows 11": ["win11", "win11-dark", "win11-notes", "win11-notes-dark"],
            "Windows 10": ["win10", "win10-dark"],
            "macOS": ["macos", "macos-dark"],
            "Kali Linux": ["kali-dark", "kali-light", "kali-purple"],
            "Ubuntu": ["ubuntu", "ubuntu-dark"],
            "GNOME": ["gnome", "gnome-dark"],
            "KDE": ["kde", "kde-dark"],
        }
        labels = THEME_LABELS.get("ru", {})
        for group, keys in groups.items():
            sub = tk.Menu(m, tearoff=0, bg=self.pal["row_alt"], fg="#000000",
                          activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                          font=self.f_small, bd=1, relief="solid")
            for k in keys:
                sub.add_command(label=labels.get(k, k), command=lambda kk=k: self._set_theme(kk))
            m.add_cascade(label=group, menu=sub)
        return m

    def _lang_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg="#000000",
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=1, relief="solid")
        m.add_command(label="Русский", command=lambda: self._set_lang("ru"))
        m.add_command(label="English", command=lambda: self._set_lang("en"))
        return m

    def _num_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg="#000000",
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=1, relief="solid")
        for key, lbl in (("none", "Нет"), ("num", "1. 2. 3."), ("alpha", "a) b) c)"),
                         ("roman", "I. II. III."), ("bullet", "Буллеты")):
            m.add_command(label=lbl, command=lambda k=key: self._set_num(k))
        return m

    def _form_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg="#000000",
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=1, relief="solid")
        for key, lbl in (("square", "Квадрат"), ("round", "Скруглённый"), ("circle", "Круглый")):
            m.add_command(label=lbl, command=lambda k=key: self._set_form(k))
        return m

    def _mark_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg="#000000",
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=1, relief="solid")
        for key, lbl in (("check", "Галочка"), ("heart", "Сердечко"),
                         ("star", "Звезда"), ("cross", "Крестик")):
            m.add_command(label=lbl, command=lambda k=key: self._set_mark(k))
        return m

    def _sync_menu(self):
        m = tk.Menu(self.root, tearoff=0, bg=self.pal["row_alt"], fg="#000000",
                    activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                    font=self.f_small, bd=1, relief="solid")
        for key, label in (("yandex", "Яндекс"), ("mail", "Mail.ru"), ("google", "Google"),
                           ("outlook", "Outlook"), ("exchange", "Exchange"), ("api", "По API")):
            sub = tk.Menu(m, tearoff=0, bg=self.pal["row_alt"], fg="#000000",
                          activebackground=self.pal["accent"], activeforeground=self.pal["accent_fg"],
                          font=self.f_small, bd=1, relief="solid")
            sub.add_command(label="Настроить…",
                            command=lambda k=key, l=label: self._configure_sync(k, l))
            if key in ("yandex", "mail"):
                sub.add_command(label="Синхронизировать календарь (CalDAV)",
                                command=lambda k=key: self._sync_calendar_caldav_bg(k))
                sub.add_command(label="Синхронизировать заметки (WebDAV)",
                                command=lambda k=key: self._sync_notes_webdav_bg(k))
                sub.add_command(label="Записать события в календарь",
                                command=lambda k=key: self._sync_calendar_write_bg(k))
            if key == "api":
                sub.add_command(label="Загрузить заметки по URL (JSON)",
                                command=lambda k=key: self._sync_notes_json_bg(k))
            m.add_cascade(label=label, menu=sub)
        return m

    def _configure_sync(self, key, label):
        fields = [("url", "URL", get_setting(self.con, "sync_%s_url" % key)),
                  ("login", "Логин", get_setting(self.con, "sync_%s_login" % key)),
                  ("token", "Токен/пароль", get_setting(self.con, "sync_%s_token" % key))]
        win = tk.Toplevel(self.root)
        win.title("Настройка: " + label)
        win.configure(bg=self.pal["panel"])
        win.transient(self.root)
        entries = {}
        for i, (name, lbl, default) in enumerate(fields):
            tk.Label(win, text=lbl, bg=self.pal["panel"], fg=self.pal["fg"],
                     font=self.f_small).grid(row=i, column=0, sticky="w", padx=10, pady=4)
            e = tk.Entry(win, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                         font=self.f_small, relief="solid", bd=1, width=44)
            e.insert(0, default or "")
            if name == "token":
                e.config(show="*")
            e.grid(row=i, column=1, padx=10, pady=4)
            entries[name] = e
        result = {"value": None}

        def ok():
            result["value"] = {k: v.get().strip() for k, v in entries.items()}
            win.destroy()

        btns = tk.Frame(win, bg=self.pal["panel"])
        btns.grid(row=len(fields), column=0, columnspan=2, pady=8)
        self._btn(btns, "OK", ok, bg_key="accent", fg_key="accent_fg").pack(side="left", padx=4)
        self._btn(btns, "Отмена", win.destroy).pack(side="left", padx=4)
        self._center_win(win)
        win.wait_window(win)
        if result["value"]:
            for name, _, _ in fields:
                set_setting(self.con, "sync_%s_%s" % (key, name), result["value"].get(name, ""))
            self.status.config(text="Параметры сохранены.")

    def _run_sync_bg(self, fn, *args):
        if self._sync_running:
            self.status.config(text="Синхронизация уже выполняется…")
            return
        self._sync_running = True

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
            if kind == "ok":
                self.status.config(text=str(payload))
            else:
                log_error("sync", payload)
                messagebox.showerror("Синхронизация", str(payload), parent=self.root)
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
            raise RuntimeError("Заполните URL, логин и пароль.")
        try:
            import caldav
        except ImportError:
            raise RuntimeError("Библиотека caldav не установлена.")
        client = caldav.DAVClient(url=url, username=login, password=password)
        principal = client.principal()
        calendars = principal.calendars()
        if not calendars:
            raise RuntimeError("Календари не найдены.")
        cal = calendars[0]
        start = datetime.now() - timedelta(days=30)
        end = datetime.now() + timedelta(days=30)
        events = cal.search(start=start, end=end, event=True, expand=True)
        con = sqlite3.connect(DB_PATH, timeout=10.0)
        con.row_factory = sqlite3.Row
        count = 0
        try:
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
                        exists = con.execute(
                            "SELECT 1 FROM events WHERE date=? AND text=?",
                            (date_str, summary)).fetchone()
                        if not exists:
                            con.execute(
                                "INSERT INTO events(date, text, created_at, time, task_id) "
                                "VALUES(?,?,?,?,?)",
                                (date_str, summary, _now(), "", None))
                            count += 1
                except Exception:
                    continue
            con.commit()
        finally:
            try:
                con.close()
            except Exception:
                pass
        return "Синхронизировано событий: %d" % count

    def _sync_calendar_write_bg(self, key):
        self._run_sync_bg(self._sync_calendar_write_worker, key)

    def _sync_calendar_write_worker(self, key):
        url = get_setting(self.con, "sync_%s_url" % key)
        login = get_setting(self.con, "sync_%s_login" % key)
        password = get_setting(self.con, "sync_%s_token" % key)
        if not url or not login or not password:
            raise RuntimeError("Заполните URL, логин и пароль.")
        try:
            import caldav
        except ImportError:
            raise RuntimeError("Библиотека caldav не установлена.")
        client = caldav.DAVClient(url=url, username=login, password=password)
        principal = client.principal()
        calendars = principal.calendars()
        if not calendars:
            raise RuntimeError("Календари не найдены.")
        cal = calendars[0]
        con = sqlite3.connect(DB_PATH, timeout=10.0)
        con.row_factory = sqlite3.Row
        count = 0
        try:
            rows = con.execute("SELECT date, text FROM events").fetchall()
            for r in rows:
                try:
                    d = r["date"].replace("-", "")
                    ical = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//TaskFlow//RU\r\n"
                            "BEGIN:VEVENT\r\nUID:%s@taskflow\r\nDTSTAMP:%s\r\n"
                            "DTSTART;VALUE=DATE:%s\r\nSUMMARY:%s\r\nEND:VEVENT\r\n"
                            "END:VCALENDAR\r\n") % (
                        d, datetime.now().strftime("%Y%m%dT%H%M%S"),
                        d, r["text"].replace("\n", " "))
                    cal.save_event(ical)
                    count += 1
                except Exception:
                    continue
        finally:
            try:
                con.close()
            except Exception:
                pass
        return "Записано событий в календарь: %d" % count

    def _sync_notes_webdav_bg(self, key):
        self._run_sync_bg(self._sync_notes_webdav_worker, key)

    def _sync_notes_webdav_worker(self, key):
        url = get_setting(self.con, "sync_%s_url" % key)
        login = get_setting(self.con, "sync_%s_login" % key)
        password = get_setting(self.con, "sync_%s_token" % key)
        if not url or not login or not password:
            raise RuntimeError("Заполните URL, логин и пароль.")
        try:
            import requests
        except ImportError:
            raise RuntimeError("Библиотека requests не установлена.")
        remote = []
        try:
            r = requests.get(url, auth=(login, password), timeout=15)
            if r.status_code == 200:
                remote = r.json()
                if not isinstance(remote, list):
                    remote = []
        except Exception:
            remote = []
        con = sqlite3.connect(DB_PATH, timeout=10.0)
        con.row_factory = sqlite3.Row
        added = 0
        try:
            local = [{"text": t["text"], "done": bool(t["done"]),
                      "archived": bool(t["archived"])}
                     for t in con.execute("SELECT * FROM tasks ORDER BY id").fetchall()]
            local_texts = {x["text"] for x in local}
            remote_texts = {x.get("text") for x in remote if isinstance(x, dict)}
            for item in remote:
                if (isinstance(item, dict) and item.get("text")
                        and item["text"] not in local_texts):
                    con.execute(
                        "INSERT INTO tasks(text, done, done_at, archived, parent_id, "
                        "cb_form, cb_mark, created_at, due_at, remind_at) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (item["text"], 1 if item.get("done") else 0, None,
                         1 if item.get("archived") else 0, None, "round", "check",
                         _now(), None, None))
                    con.commit()
                    added += 1
            for item in local:
                if item["text"] not in remote_texts:
                    remote.append(item)
            r = requests.put(url, data=json.dumps(remote, ensure_ascii=False).encode("utf-8"),
                             auth=(login, password), timeout=15)
            if r.status_code not in (200, 201, 204):
                raise RuntimeError("WebDAV HTTP %s" % r.status_code)
        finally:
            try:
                con.close()
            except Exception:
                pass
        return "Двусторонняя синхронизация: +%d" % added

    def _sync_notes_json_bg(self, key):
        self._run_sync_bg(self._sync_notes_json_worker, key)

    def _sync_notes_json_worker(self, key):
        url = get_setting(self.con, "sync_%s_url" % key)
        token = get_setting(self.con, "sync_%s_token" % key)
        if not url:
            raise RuntimeError("Укажите URL.")
        req = urllib.request.Request(url)
        if token:
            req.add_header("Authorization", "Bearer %s" % token)
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        con = sqlite3.connect(DB_PATH, timeout=10.0)
        con.row_factory = sqlite3.Row
        count = 0
        try:
            for item in data:
                if isinstance(item, dict) and item.get("text"):
                    exists = con.execute(
                        "SELECT 1 FROM tasks WHERE text=?", (item["text"],)
                    ).fetchone()
                    if not exists:
                        con.execute(
                            "INSERT INTO tasks(text, done, done_at, archived, parent_id, "
                            "cb_form, cb_mark, created_at, due_at, remind_at) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (item["text"], 1 if item.get("done") else 0, None,
                             1 if item.get("archived") else 0, None, "round", "check",
                             _now(), None, None))
                        con.commit()
                        count += 1
        finally:
            try:
                con.close()
            except Exception:
                pass
        return "Загружено заметок: %d" % count

    # ------------------------------------------------------------------
    # Прочие действия
    # ------------------------------------------------------------------
    def _archive_all(self, val):
        for t in all_tasks(self.con):
            if t["parent_id"] is None:
                set_archived_cascade(self.con, t["id"], val)
        self.refresh()

    def _delete_done_all(self):
        if not messagebox.askyesno("Удалить", "Удалить все выполненные задачи?", parent=self.root):
            return
        for t in all_tasks(self.con):
            if t["done"] and not t["archived"]:
                delete_task_cascade(self.con, t["id"])
        self.refresh()

    def _clear_archive(self):
        if not messagebox.askyesno("Очистить архив", "Удалить все задачи из архива?", parent=self.root):
            return
        for t in all_tasks(self.con):
            if t["archived"]:
                delete_task_cascade(self.con, t["id"])
        self.refresh()

    def _paste_tasks(self):
        try:
            text = self.root.clipboard_get()
        except Exception:
            messagebox.showinfo("Вставить", "Буфер обмена пуст.", parent=self.root)
            return
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            messagebox.showinfo("Вставить", "Буфер обмена пуст.", parent=self.root)
            return
        for ln in lines:
            add_task(self.con, ln, cb_form=self.cb_form, cb_mark=self.cb_mark)
        self.status.config(text="Вставлено задач: %d" % len(lines))
        self.refresh()

    def _search_tasks(self):
        q = self._ask_string("Поиск задач", "Введите текст:")
        if not q:
            return
        q = q.lower()
        found = [t for t in all_tasks(self.con) if q in (t["text"] or "").lower()]
        win = tk.Toplevel(self.root)
        win.title("Поиск")
        win.geometry("420x420")
        win.configure(bg=self.pal["panel"])
        lb = tk.Listbox(win, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                        font=self.f_task, relief="solid", bd=1)
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        if not found:
            lb.insert("end", "Ничего не найдено.")
        else:
            for t in found:
                lb.insert("end", "[%s] %s" % ("x" if t["done"] else " ", t["text"]))

    def _export_json(self):
        p = filedialog.asksaveasfilename(defaultextension=".json",
                                         filetypes=[("JSON", "*.json")], parent=self.root)
        if not p:
            return
        try:
            with open(p, "w", encoding="utf-8") as f:
                json.dump([dict(t) for t in all_tasks(self.con)], f,
                          ensure_ascii=False, indent=2)
            self.status.config(text="Экспортировано: %d" % len(all_tasks(self.con)))
        except Exception as e:
            log_error("export_json", e)

    def _export_md(self):
        p = filedialog.asksaveasfilename(defaultextension=".md",
                                         filetypes=[("Markdown", "*.md")], parent=self.root)
        if not p:
            return
        try:
            with open(p, "w", encoding="utf-8") as f:
                for t in all_tasks(self.con):
                    f.write("- [%s] %s\n" % ("x" if t["done"] else " ", t["text"]))
            self.status.config(text="Экспортировано: %d" % len(all_tasks(self.con)))
        except Exception as e:
            log_error("export_md", e)

    def _import_json(self):
        p = filedialog.askopenfilename(filetypes=[("JSON", "*.json")], parent=self.root)
        if not p:
            return
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            count = 0
            for item in data:
                if isinstance(item, dict) and item.get("text"):
                    add_task(self.con, item["text"],
                             done=1 if item.get("done") else 0,
                             archived=1 if item.get("archived") else 0)
                    count += 1
            self.status.config(text="Импортировано: %d" % count)
            self.refresh()
        except Exception as e:
            log_error("import_json", e)

    def _export_ics(self):
        p = filedialog.asksaveasfilename(defaultextension=".ics",
                                         filetypes=[("iCalendar", "*.ics")], parent=self.root)
        if not p:
            return
        try:
            rows = self.con.execute("SELECT date, text FROM events").fetchall()
            lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TaskFlow//RU"]
            for r in rows:
                d = r["date"].replace("-", "")
                lines += ["BEGIN:VEVENT", "UID:%s@taskflow" % d,
                          "DTSTAMP:%s" % datetime.now().strftime("%Y%m%dT%H%M%S"),
                          "DTSTART;VALUE=DATE:%s" % d,
                          "SUMMARY:%s" % r["text"].replace("\n", " "),
                          "END:VEVENT"]
            lines.append("END:VCALENDAR")
            with open(p, "w", encoding="utf-8") as f:
                f.write("\r\n".join(lines))
            self.status.config(text="Экспортировано: %d" % len(rows))
        except Exception as e:
            log_error("export_ics", e)

    def _import_ics(self):
        p = filedialog.askopenfilename(filetypes=[("iCalendar", "*.ics")], parent=self.root)
        if not p:
            return
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                lines = f.read().splitlines()
            count = 0
            summary = None
            date_str = None
            for line in lines:
                if line.startswith("SUMMARY:"):
                    summary = line[len("SUMMARY:"):].strip()
                elif line.startswith("DTSTART"):
                    raw = line.split(":")[-1].strip()[:8]
                    if len(raw) == 8:
                        date_str = "%s-%s-%s" % (raw[:4], raw[4:6], raw[6:8])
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
            self.status.config(text="Импортировано: %d" % count)
            self.refresh()
        except Exception as e:
            log_error("import_ics", e)

    def _stats(self):
        tasks = all_tasks(self.con)
        total = len(tasks)
        active = sum(1 for t in tasks if not t["archived"] and not t["done"])
        done = sum(1 for t in tasks if not t["archived"] and t["done"])
        arch = sum(1 for t in tasks if t["archived"])
        win = tk.Toplevel(self.root)
        win.title("Статистика")
        win.geometry("320x220")
        win.configure(bg=self.pal["panel"])
        for ln in ("Всего: %d" % total, "Активных: %d" % active,
                   "Выполнено: %d" % done, "В архиве: %d" % arch):
            tk.Label(win, text=ln, bg=self.pal["panel"], fg=self.pal["fg"],
                     font=self.f_task).pack(fill="x", padx=12, pady=4)

    def _show_errors(self):
        win = tk.Toplevel(self.root)
        win.title("Журнал ошибок")
        win.geometry("640x480")
        win.configure(bg=self.pal["panel"])
        text = tk.Text(win, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                       font=self.f_small, relief="solid", bd=1, wrap="word")
        text.pack(fill="both", expand=True, padx=8, pady=8)
        content = read_errors() or "Журнал пуст."
        text.insert("end", content)
        text.config(state="disabled")

    def _show_help(self):
        win = tk.Toplevel(self.root)
        win.title("Справка")
        win.geometry("640x560")
        win.configure(bg=self.pal["panel"])
        text = tk.Text(win, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                       font=self.f_small, relief="solid", bd=1, wrap="word")
        text.pack(fill="both", expand=True, padx=8, pady=8)
        text.insert("end",
                    "TaskFlow Notes — портативный блокнот-задачник.\n\n"
                    "Возможности: задачи с чекбоксами (квадрат, скруглённый, круг), "
                    "значки (галочка, сердечко, звезда, крестик), подзадачи, "
                    "архив, вкладки со счётчиками, 17 тем, нумерация, "
                    "безрамочное окно, прозрачность-бегунок, календарь, "
                    "дата/время создания и срока, будильник с напоминанием, "
                    "подсветка близких к выполнению, синхронизация, экспорт.\n\n"
                    "Горячие клавиши: Ctrl+N — фокус, Ctrl+F — поиск, Alt+1..4 — вкладки, "
                    "Space — переключить, Delete — удалить, F2 — переименовать, "
                    "Escape — закрыть.\n\n"
                    "Правая кнопка мыши: единое меню для окна и задачи.")
        text.config(state="disabled")

    def _copy_notes(self):
        text = "\n".join("[%s] %s" % ("x" if t["done"] else " ", t["text"])
                         for t in all_tasks(self.con))
        self.root.clipboard_clear()
        if text:
            self.root.clipboard_append(text)
        self.status.config(text=self.t("msg_copied"))

    def _copy_errors(self):
        text = read_errors()
        if not text:
            messagebox.showinfo("Ошибки", "Журнал пуст.", parent=self.root)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.status.config(text=self.t("msg_copied"))

    def _about(self):
        messagebox.showinfo(self.t("about"),
                            "%s — %s\nВерсия %s" % (APP_TITLE, APP_SUBTITLE, VERSION),
                            parent=self.root)

    def _check_updates(self):
        try:
            url = "https://api.github.com/repos/yvkholostykh/taskflow/releases/latest"
            req = urllib.request.Request(url, headers={"User-Agent": "TaskFlow"})
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read().decode("utf-8"))
            latest = str(data.get("tag_name", "")).lstrip("v")
            if latest and latest != VERSION:
                messagebox.showinfo("Обновления", "Доступна версия %s" % latest, parent=self.root)
            else:
                messagebox.showinfo("Обновления", "У вас последняя версия.", parent=self.root)
        except Exception as e:
            messagebox.showinfo("Обновления", "Не удалось проверить: %s" % e, parent=self.root)

    # ------------------------------------------------------------------
    # Настройки
    # ------------------------------------------------------------------
    def _choose_font(self):
        win = tk.Toplevel(self.root)
        win.title("Шрифт")
        win.configure(bg=self.pal["panel"])
        lb = tk.Listbox(win, height=10, bg=self.pal["entry_bg"], fg=self.pal["entry_fg"],
                        font=self.f_small, relief="solid", bd=1)
        for f in FONT_FAMILIES:
            lb.insert("end", f)
        lb.pack(fill="both", expand=True, padx=8, pady=8)

        def ok():
            sel = lb.curselection()
            if sel:
                self.font_family = FONT_FAMILIES[sel[0]]
                set_setting(self.con, "font_family", self.font_family)
                self._make_fonts()
                self._build_ui()
                self.refresh()
            win.destroy()

        self._btn(win, "OK", ok, bg_key="accent", fg_key="accent_fg").pack(pady=6)

    def _choose_size(self):
        v = self._ask_integer("Размер", "Размер текста задач",
                              initial=self.task_font_size, minvalue=7, maxvalue=40)
        if v:
            self.task_font_size = v
            set_setting(self.con, "task_font_size", str(v))
            self._make_fonts()
            self.refresh()

    def _choose_scale(self):
        v = self._ask_integer("Масштаб", "Масштаб", initial=self.scale,
                              minvalue=50, maxvalue=250)
        if v:
            self.scale = v
            set_setting(self.con, "scale", str(v))
            self._make_fonts()
            self._build_ui()
            self.refresh()

    def _choose_bg(self):
        c = colorchooser.askcolor(parent=self.root)
        if c and c[1]:
            self.bg_color = c[1]
            set_setting(self.con, "bg_color", self.bg_color)
            self._apply_palette()
            self._build_ui()
            self.refresh()

    def _choose_menu_fg(self):
        messagebox.showinfo("Цвет шрифта меню", "Шрифт меню всегда чёрный.", parent=self.root)

    def _choose_task_fg(self):
        c = colorchooser.askcolor(parent=self.root)
        if c and c[1]:
            self.task_fg = c[1]
            set_setting(self.con, "task_fg", self.task_fg)
            self._apply_palette()
            self.refresh()

    def _choose_task_done_fg(self):
        c = colorchooser.askcolor(parent=self.root)
        if c and c[1]:
            self.task_done_fg = c[1]
            set_setting(self.con, "task_done_fg", self.task_done_fg)
            self._apply_palette()
            self.refresh()

    def _reset_ui(self):
        for k in ("theme", "font_family", "task_font_size", "scale", "lang",
                  "numbering", "cb_form", "cb_mark", "bg_color", "alpha",
                  "task_fg", "task_done_fg"):
            delete_setting(self.con, k)
        self._load_settings()
        self._apply_palette()
        self._make_fonts()
        self._build_ui()
        self.refresh()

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

    def _toggle_autorun(self):
        if os.name != "nt":
            messagebox.showinfo("Автозапуск", "Только Windows.", parent=self.root)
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
            else:
                try:
                    winreg.DeleteValue(key, "TaskFlow")
                except FileNotFoundError:
                    pass
            winreg.CloseKey(key)
        except Exception as e:
            log_error("autorun", e)

    # ------------------------------------------------------------------
    # Окно
    # ------------------------------------------------------------------
    def _minimize(self):
        self.root.iconify()

    def _on_map(self, event=None):
        self.root.after(50, lambda: self.refresh() if self.root.winfo_exists() else None)

    def _quit(self):
        try:
            self.con.close()
        except Exception:
            pass
        self.root.destroy()

    def _bind_hotkeys(self):
        self.root.bind("<Control-n>", lambda e: self.entry.focus_set())
        self.root.bind("<Control-f>", lambda e: self._search_tasks())
        self.root.bind("<Alt-1>", lambda e: self._switch_tab("active"))
        self.root.bind("<Alt-2>", lambda e: self._switch_tab("done"))
        self.root.bind("<Alt-3>", lambda e: self._switch_tab("arch"))
        self.root.bind("<Alt-4>", lambda e: self._switch_tab("all"))
        self.root.bind("<space>", self._on_space)
        self.root.bind("<Delete>", self._on_delete)
        self.root.bind("<F2>", self._on_f2)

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

    def _show_files_info_once(self):
        if get_setting(self.con, "files_info_shown") == "1":
            return
        try:
            messagebox.showinfo("Файлы",
                                "notes.db, errors.log, libs/ — рядом с программой.",
                                parent=self.root)
        except Exception:
            pass
        set_setting(self.con, "files_info_shown", "1")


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
        App(root)
        root.mainloop()
    except (KeyboardInterrupt, SystemExit):
        pass
    except Exception as e:
        log_error("main", e)
        try:
            messagebox.showerror(APP_TITLE, "Критическая ошибка: %s\nСм. errors.log" % e)
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()