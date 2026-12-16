"""Smoke tests that only run on Windows (CI runs them on windows-latest)."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


def test_modules_import_and_basic_queries():
    from screentime import platform_win, tray  # noqa: F401
    from screentime.app import now_ms

    now = now_ms()
    assert platform_win.last_input_utc(now) <= now
    assert isinstance(platform_win.session_locked(), bool)
    platform_win.foreground_exe()  # may be None on a headless runner


def test_cli_report_without_data(tmp_path, capsys):
    from screentime.__main__ import main

    assert main(["--db", str(tmp_path / "none.db"), "report"]) == 0
    assert "No data yet" in capsys.readouterr().out


def test_autostart_command_uses_this_interpreter():
    import sys

    from screentime import autostart

    assert autostart.launch_code() in autostart.command()
    assert isinstance(autostart.is_enabled(), bool)
    assert sys.executable.rsplit("\\", 1)[0] in autostart.command()


# ---------------------------------------------------------------------------- the window


def _demo_db(tmp_path):
    from datetime import date, datetime

    from screentime.demo import make_demo_db

    db = tmp_path / "demo.db"
    make_demo_db(db, date.today(), datetime.now())
    return db


def _out_dir(tmp_path):
    import os
    from pathlib import Path

    out = Path(os.environ.get("SCREENTIME_RENDER_DIR") or tmp_path)
    out.mkdir(parents=True, exist_ok=True)
    return out


def _center(view, key):
    for k, (x, y, w, h) in view._hits:
        if k == key:
            return x + w / 2, y + h / 2
    raise AssertionError(f"{key} not drawn")


def test_gdiplus_renders_the_window(tmp_path):
    """Real GDI+ drawing, saved as PNGs (CI uploads them, so the rendering can be looked at)."""
    from screentime.window import render_png

    db = _demo_db(tmp_path)
    out = _out_dir(tmp_path)

    def hover(view):
        view.mouse_move(*_center(view, ("bar", 10)))
        view.clock_ref[0] += 1000

    def week(view):
        view.set_kind("week")

    def app_menu(view):
        view.mouse_down(*_center(view, ("app", view.snap.apps[0].exe)), "right")

    def cat_menu(view):
        view.mouse_down(*_center(view, ("cat", "Social")), "right")

    def light(view):
        view.set_theme("light")

    def settings(view):
        view.page = "settings"

    shots = {"day": None, "hover": hover, "week": week, "app-menu": app_menu, "cat-menu": cat_menu,
             "settings": settings}
    for scale in (1.0, 1.5):
        for name, setup in shots.items():
            path = out / f"window-{name}@{scale}x.png"
            render_png(db, path, scale=scale, setup=setup)
            assert path.stat().st_size > 2000
    render_png(db, out / "window-light@1.0x.png", setup=light)
    render_png(db, out / "window-dark-again@1.0x.png", setup=lambda v: v.set_theme("dark"))


def test_window_opens_handles_input_and_closes(tmp_path, caplog):
    import logging
    import threading
    import time

    from screentime import gfx_win, window

    db = _demo_db(tmp_path)
    u = window.user32
    WM_MOUSEMOVE, WM_RBUTTONDOWN, WM_LBUTTONDOWN, WM_LBUTTONUP = 0x200, 0x204, 0x201, 0x202
    WM_KEYDOWN, WM_CHAR, WM_CLOSE, WM_MOUSEWHEEL = 0x100, 0x102, 0x10, 0x20A
    seen = {}

    def lp(x, y):
        return (int(y) << 16) | int(x)

    def driver():
        hwnd = 0
        for _ in range(100):
            hwnd = u.FindWindowW(window.CLASS_NAME, None)
            if hwnd:
                break
            time.sleep(0.05)
        seen["hwnd"] = hwnd
        time.sleep(0.5)
        for x in range(40, 370, 6):  # sweep the chart
            u.PostMessageW(hwnd, WM_MOUSEMOVE, 0, lp(x, 140))
        steps = [
            (WM_RBUTTONDOWN, 0, lp(100, 370)),  # an app row: its menu
            (WM_KEYDOWN, 0x1B, 0),
            (WM_RBUTTONDOWN, 0, lp(60, 270)),  # a category row
            (WM_CHAR, ord("x"), 0),
            (WM_KEYDOWN, 0x1B, 0),
            (WM_KEYDOWN, 0x1B, 0),
            (WM_LBUTTONDOWN, 0, lp(270, 18)),  # Week
            (WM_LBUTTONUP, 0, lp(270, 18)),
            (WM_MOUSEWHEEL, (-120 & 0xFFFF) << 16, 0),
            (WM_MOUSEWHEEL, (120 << 16) | 0x8, 0),  # Ctrl + scroll: bigger, if it fits
            (WM_MOUSEWHEEL, ((-120 & 0xFFFF) << 16) | 0x8, 0),  # and back
            (WM_KEYDOWN, 0x25, 0),  # previous week
            (WM_LBUTTONDOWN, 0, lp(340, 484)),  # Settings
            (WM_LBUTTONUP, 0, lp(340, 484)),
        ]
        for msg, wparam, lparam in steps:
            u.PostMessageW(hwnd, msg, wparam, lparam)
            time.sleep(0.05)
        time.sleep(0.8)
        u.PostMessageW(hwnd, WM_CLOSE, 0, 0)

    gfx_win.startup()
    caplog.set_level(logging.WARNING)
    t = threading.Thread(target=driver, daemon=True)
    t.start()
    w = window.ScreenTimeWindow(db)
    w.run()
    t.join(5)
    assert seen.get("hwnd")
    assert w.view.page == "settings" and w.view.kind == "week"
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert not errors, errors[0].getMessage() + "\n" + (errors[0].exc_text or "")


def test_friendly_names_from_real_exes():
    import os
    import sys

    from screentime.appnames_win import friendly_name, package_name, version_strings

    description, product = version_strings(sys.executable)
    assert description or product
    assert friendly_name("python.exe", sys.executable)
    notepad = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "notepad.exe")
    if os.path.exists(notepad):
        assert friendly_name("notepad.exe", notepad)
    assert package_name(r"C:\Program Files\App\app.exe") is None
    assert friendly_name("missing.exe", r"C:\nowhere\missing.exe") is None
