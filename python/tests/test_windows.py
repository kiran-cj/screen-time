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


def test_debug_queries():
    import os

    from screentime import platform_win as pw

    me = pw.snapshot_exe(os.getpid())
    assert me and me.endswith(".exe")
    hwnd = pw.user32.GetForegroundWindow()
    from screentime.notrack import Focus

    text = pw.describe(hwnd, Focus(None))  # forces the "why not" branch
    assert text == "no window" or "exe=NONE" in text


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
    from datetime import date, datetime, time

    from screentime.demo import make_demo_db

    db = tmp_path / "demo.db"
    # A fixed afternoon, not now: just after midnight today has no use yet and the app list is empty.
    make_demo_db(db, date.today(), datetime.combine(date.today(), time(16, 2)))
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

    def icon_panel(view):
        from screentime import iconimage as ii

        data = bytearray()
        for y in range(90):
            for x in range(140):
                data += bytes((x, y * 2, 160, 255))
        view.mouse_down(*_center(view, ("app", view.snap.apps[0].exe)), "right")
        view.receive_image(ii.Rgba(140, 90, bytes(data)))
        view.clock_ref[0] += 1000
        view.menu.style, view.menu.rounded = ii.PIXEL, True

    shots = {"day": None, "hover": hover, "week": week, "app-menu": app_menu, "cat-menu": cat_menu,
             "settings": settings, "icon-panel": icon_panel}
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


def test_images_in_from_files_clipboard_bitmaps_and_icons():
    import struct

    from screentime import icon_win, imagein_win
    from screentime import iconimage as ii

    pic = ii.Rgba(40, 20, bytes((200, 40, 10, 255)) * 800)
    got = imagein_win.decode(ii.encode_png(pic))
    assert isinstance(got, ii.Rgba) and (got.width, got.height) == (40, 20)
    assert got.pixel(10, 10) == (200, 40, 10, 255)
    # A clipboard bitmap (DIB, bottom-up 32 bpp) gets its file header back and reads.
    w = h = 4
    dib = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 32, 0, w * h * 4, 0, 0, 0, 0)
    dib += bytes((0, 0, 255, 0)) * (w * h)
    red = imagein_win.decode(imagein_win.dib_to_bmp(dib))
    assert isinstance(red, ii.Rgba) and red.pixel(1, 1)[:3] == (255, 0, 0)
    assert imagein_win.decode(b"not an image") == ii.UNREADABLE
    assert imagein_win.decode(b"\0" * (ii.MAX_BYTES + 1)) == ii.TOO_LARGE
    big = ii.Rgba(900, 300, bytes((1, 2, 3, 255)) * 270000)
    shrunk = imagein_win.decode(ii.encode_png(big))
    assert (shrunk.width, shrunk.height) == (ii.SOURCE_PX, 85)
    assert icon_win.icon_from_rgba(ii.at_size(pic, 16))


def test_drop_target_answers_through_its_vtable():
    import ctypes

    from screentime import imagein_win as iw

    class View:
        def __init__(self):
            self.over, self.left = [], 0

        def drag_over(self, x, y):
            self.over.append((x, y))
            return True

        def drag_leave(self):
            self.left += 1

    view = View()
    t = iw.DropTarget(None, view, lambda x, y: (x / 2, y / 2))
    VP = ctypes.POINTER(ctypes.c_void_p)
    vtbl = ctypes.cast(ctypes.cast(t.ptr, VP)[0], VP)
    qi = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_char_p, VP)(vtbl[0])
    out = ctypes.c_void_p()
    assert qi(t.ptr, iw.IID_IDROPTARGET, ctypes.byref(out)) == 0 and out.value == t.ptr
    assert qi(t.ptr, b"\1" * 16, ctypes.byref(out)) != 0
    effect = ctypes.c_ulong(7)
    t._offered = True
    over = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_ulong, *iw._PT,
                              ctypes.POINTER(ctypes.c_ulong))(vtbl[4])
    point = ((30 << 32) | 50,) if len(iw._PT) == 1 else (50, 30)
    assert over(t.ptr, 0, *point, ctypes.byref(effect)) == 0
    assert effect.value == iw.DROPEFFECT_COPY and view.over  # mapped through ScreenToClient
    leave = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[5])
    assert leave(t.ptr) == 0 and view.left == 1
