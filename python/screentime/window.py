"""The Screen Time window (Windows only): a small fixed-size Win32 window that hosts the view.

Runs as its own process, started from the tray (``python -m screentime window``), so the
always-on tracker stays small. It reads the tracker's database with its own connection and talks
to the tracker through two registered window messages:

* ``ScreenTime.Flush``: write what is buffered, so the window shows up-to-the-minute numbers.
* ``ScreenTime.TogglePause``: the Settings page's Pause switch.

While open it refreshes every 60 s. After 3 minutes without input it stops refreshing (the footer
square turns yellow) and refreshes at once when input returns. Animations use a 16 ms timer that
runs only while something moves.
"""

from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes
from datetime import date, datetime
from pathlib import Path

from . import debuglog, gfx_win, icon_win, iconimage, imagein_win, launch, updates, winsize
from .platform_win import (
    DEBUG_CLEAR,
    DEBUG_MESSAGE,
    DEBUG_OFF,
    DEBUG_ON,
    FLUSH_MESSAGE,
    NOT_TRACKED_MESSAGE,
    PAUSE_MESSAGE,
    UPDATE_MESSAGE,
    UPDATE_REQUESTS,
    last_input_utc,
)
from .storage import Storage
from .ui_logic import Theme, TrackerWatch
from .uidata import UiData
from .view import CH, CW, ScreenTimeView

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
try:
    dwmapi = ctypes.WinDLL("dwmapi")
except OSError:  # pragma: no cover - present on every supported Windows
    dwmapi = None

LRESULT = wintypes.LPARAM
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

CLASS_NAME = "ScreenTimeWindowUI"
TRACKER_CLASS = "ScreenTimeTrackerWindow"
MUTEX_NAME = "Local\\ScreenTimeWindow"

WS_CAPTION, WS_SYSMENU, WS_MINIMIZEBOX = 0x00C00000, 0x00080000, 0x00020000
STYLE = WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX
CW_USEDEFAULT = -0x80000000

WM_DESTROY, WM_PAINT, WM_CLOSE, WM_ERASEBKGND = 0x0002, 0x000F, 0x0010, 0x0014
WM_ACTIVATEAPP, WM_SETCURSOR = 0x001C, 0x0020
WM_KEYDOWN, WM_CHAR, WM_TIMER = 0x0100, 0x0102, 0x0113
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0200, 0x0201, 0x0202
WM_RBUTTONDOWN, WM_MOUSEWHEEL = 0x0204, 0x020A
WM_MOUSELEAVE, WM_DPICHANGED = 0x02A3, 0x02E0
WM_DISPLAYCHANGE, WM_SETTINGCHANGE = 0x007E, 0x001A
WM_ENTERSIZEMOVE, WM_EXITSIZEMOVE = 0x0231, 0x0232
SPI_SETWORKAREA = 0x002F
MK_CONTROL, VK_CONTROL, VK_MENU = 0x0008, 0x11, 0x12
VK_V = 0x56
ZOOM_KEYS = {0xBB: "bigger", 0x6B: "bigger", 0xBD: "smaller", 0x6D: "smaller", 0x30: "auto", 0x60: "auto"}
"""Ctrl + these: = and numpad +, - and numpad -, 0 and numpad 0."""
HTCLIENT = 1
SW_SHOW, SW_RESTORE = 5, 9
SRCCOPY = 0x00CC0020
TME_LEAVE = 0x2
MONITOR_DEFAULTTONULL, MONITOR_DEFAULTTONEAREST = 0, 2
SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010
ERROR_ALREADY_EXISTS = 183
ERROR_CLASS_ALREADY_EXISTS = 1410
DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_CAPTION_COLOR, DWMWA_TEXT_COLOR = 20, 35, 36
ICON_SMALL, ICON_BIG, WM_SETICON = 0, 1, 0x0080

ANIM_TIMER, REFRESH_TIMER, RELOAD_TIMER, IDLE_TIMER, UPDATE_TIMER = 1, 2, 3, 4, 5
UPDATE_POLL_MS = 500
"""How often update.json's timestamp is looked at, to follow a check or download."""
ANIM_MS, REFRESH_MS, RELOAD_DELAY_MS, IDLE_POLL_MS = 16, 60_000, 400, 2_000
IDLE_AFTER_MS = 3 * 60_000
"""Same 3 minutes the tracker uses before it counts you as idle."""

KEYS = {0x1B: "esc", 0x0D: "enter", 0x08: "back", 0x2E: "delete",
        0x25: "left", 0x27: "right", 0x24: "home", 0x23: "end"}
CURSORS = {"arrow": 32512, "ibeam": 32513, "move": 32646, "hand": 32649}


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class PAINTSTRUCT(ctypes.Structure):
    _fields_ = [("hdc", wintypes.HDC), ("fErase", wintypes.BOOL), ("rcPaint", wintypes.RECT),
                ("fRestore", wintypes.BOOL), ("fIncUpdate", wintypes.BOOL),
                ("rgbReserved", ctypes.c_byte * 32)]


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("dwFlags", wintypes.DWORD), ("hwndTrack", wintypes.HWND),
                ("dwHoverTime", wintypes.DWORD)]


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]


def _declare() -> None:
    H, U, D, B, I = wintypes.HANDLE, wintypes.UINT, wintypes.DWORD, wintypes.BOOL, ctypes.c_int  # noqa: E741
    HW = wintypes.HWND
    sigs = [
        (user32.RegisterClassW, [ctypes.POINTER(WNDCLASSW)], wintypes.ATOM),
        (user32.CreateWindowExW, [D, wintypes.LPCWSTR, wintypes.LPCWSTR, D, I, I, I, I, HW, wintypes.HMENU,
                                  wintypes.HINSTANCE, wintypes.LPVOID], HW),
        (user32.DefWindowProcW, [HW, U, wintypes.WPARAM, wintypes.LPARAM], LRESULT),
        (user32.DestroyWindow, [HW], B),
        (user32.ShowWindow, [HW, I], B),
        (user32.UpdateWindow, [HW], B),
        (user32.SetForegroundWindow, [HW], B),
        (user32.PostQuitMessage, [I], None),
        (user32.PostMessageW, [HW, U, wintypes.WPARAM, wintypes.LPARAM], B),
        (user32.SendMessageW, [HW, U, wintypes.WPARAM, wintypes.LPARAM], LRESULT),
        (user32.GetMessageW, [ctypes.POINTER(wintypes.MSG), HW, U, U], B),
        (user32.TranslateMessage, [ctypes.POINTER(wintypes.MSG)], B),
        (user32.DispatchMessageW, [ctypes.POINTER(wintypes.MSG)], LRESULT),
        (user32.FindWindowW, [wintypes.LPCWSTR, wintypes.LPCWSTR], HW),
        (user32.RegisterWindowMessageW, [wintypes.LPCWSTR], U),
        (user32.BeginPaint, [HW, ctypes.POINTER(PAINTSTRUCT)], wintypes.HDC),
        (user32.EndPaint, [HW, ctypes.POINTER(PAINTSTRUCT)], B),
        (user32.InvalidateRect, [HW, ctypes.c_void_p, B], B),
        (user32.SetTimer, [HW, ctypes.c_size_t, U, ctypes.c_void_p], ctypes.c_size_t),
        (user32.KillTimer, [HW, ctypes.c_size_t], B),
        (user32.SetCapture, [HW], HW),
        (user32.ReleaseCapture, [], B),
        (user32.TrackMouseEvent, [ctypes.POINTER(TRACKMOUSEEVENT)], B),
        (user32.LoadCursorW, [wintypes.HINSTANCE, ctypes.c_void_p], H),
        (user32.SetCursor, [H], H),
        (user32.GetWindowRect, [HW, ctypes.POINTER(wintypes.RECT)], B),
        (user32.SetWindowPos, [HW, HW, I, I, I, I, U], B),
        (user32.AdjustWindowRectEx, [ctypes.POINTER(wintypes.RECT), D, B, D], B),
        (user32.MonitorFromPoint, [wintypes.POINT, D], H),
        (user32.MonitorFromWindow, [HW, D], H),
        (user32.MonitorFromRect, [ctypes.POINTER(wintypes.RECT), D], H),
        (user32.GetMonitorInfoW, [H, ctypes.POINTER(MONITORINFOEXW)], B),
        (user32.GetKeyState, [I], ctypes.c_short),
        (user32.DestroyIcon, [wintypes.HICON], wintypes.BOOL),
        (kernel32.GetModuleHandleW, [wintypes.LPCWSTR], wintypes.HMODULE),
        (kernel32.CreateMutexW, [wintypes.LPVOID, B, wintypes.LPCWSTR], H),
        (shell32.SHDefExtractIconW, [wintypes.LPCWSTR, I, U, ctypes.POINTER(wintypes.HICON),
                                     ctypes.POINTER(wintypes.HICON), U], ctypes.c_long),
        (gfx_win.gdi32.BitBlt, [wintypes.HDC, I, I, I, I, wintypes.HDC, I, I, D], B),
    ]
    for fn, args, res in sigs:
        fn.argtypes, fn.restype = args, res
    for name, args, res in [
        ("SetProcessDpiAwarenessContext", [ctypes.c_void_p], B),
        ("GetDpiForWindow", [HW], U),
        ("AdjustWindowRectExForDpi", [ctypes.POINTER(wintypes.RECT), D, B, D, U], B),
    ]:
        fn = getattr(user32, name, None)  # Windows 10 1607 and later
        if fn is not None:
            fn.argtypes, fn.restype = args, res
    if dwmapi is not None:
        dwmapi.DwmSetWindowAttribute.argtypes = [HW, D, ctypes.c_void_p, D]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long


_declare()


def _signed_xy(lparam: int) -> tuple[int, int]:
    x = lparam & 0xFFFF
    y = (lparam >> 16) & 0xFFFF
    return (x - 0x10000 if x & 0x8000 else x), (y - 0x10000 if y & 0x8000 else y)


def _colorref(color: str) -> int:
    c = color.lstrip("#")
    return int(c[0:2], 16) | int(c[2:4], 16) << 8 | int(c[4:6], 16) << 16


def enable_dpi_awareness() -> None:
    fn = getattr(user32, "SetProcessDpiAwarenessContext", None)
    if fn is not None:
        fn(ctypes.c_void_p(-4))  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2


class AppIcons:
    """App icons from the exe paths the tracker stored, at the size asked for, cached."""

    def __init__(self, data: UiData) -> None:
        self.data = data
        self._cache: dict[tuple[str, int], int] = {}

    def __call__(self, exe: str, px: int) -> int:
        key = (exe, px)
        if key not in self._cache:
            self._cache[key] = self._load(exe, px)
        return self._cache[key]

    def forget(self, exe: str) -> None:
        for key in [k for k in self._cache if k[0] == exe]:
            if self._cache[key]:
                user32.DestroyIcon(self._cache[key])
            del self._cache[key]

    def _load(self, exe: str, px: int) -> int:
        custom = self.data.app_icon(exe)
        if custom is not None:  # set in the window: wins over the app's own icon
            try:
                img = iconimage.at_size(iconimage.decode_png(custom.icon), px, custom.style)
                return icon_win.icon_from_rgba(img)
            except (ValueError, OSError):
                log.exception("Could not draw the custom icon for %s", exe)
        path = self.data.app_path(exe)
        if not path:
            return 0
        icon = wintypes.HICON()
        try:
            hr = shell32.SHDefExtractIconW(path, 0, 0, ctypes.byref(icon), None, px | (px << 16))
        except OSError:
            return 0
        return (icon.value or 0) if hr == 0 else 0


class ScreenTimeWindow:
    """Owns the Win32 window and acts as the view's host."""

    def __init__(self, db_path: Path) -> None:
        self.db = Path(db_path)
        self.storage = Storage(self.db)
        self.data = UiData(self.storage.conn)
        self.hwnd: int | None = None
        self.scale = 1.0
        self.fonts: gfx_win.Fonts | None = None
        self.surface: gfx_win.Surface | None = None
        self.icons = AppIcons(self.data)
        self._wndproc = WNDPROC(self._window_proc)
        self._tracking_leave = False
        self._anim_on = False
        self._cursor = user32.LoadCursorW(None, ctypes.c_void_p(CURSORS["arrow"]))
        self._today = date.today()
        self.flush_msg = user32.RegisterWindowMessageW(FLUSH_MESSAGE)
        self.pause_msg = user32.RegisterWindowMessageW(PAUSE_MESSAGE)
        self.not_tracked_msg = user32.RegisterWindowMessageW(NOT_TRACKED_MESSAGE)
        self.debug_msg = user32.RegisterWindowMessageW(DEBUG_MESSAGE)
        self.update_msg = user32.RegisterWindowMessageW(UPDATE_MESSAGE)
        self._update_file = updates.state_path(self.db)
        self._update_mtime = self._mtime()
        self._tracker_watch = TrackerWatch()
        self._moving = False
        self.view = ScreenTimeView(self.data, self)

    # ------------------------------------------------------------ host API

    def now_ms(self) -> int:
        from .app import now_ms

        return now_ms()

    def invalidate(self) -> None:
        if not self.hwnd:
            return
        user32.InvalidateRect(self.hwnd, None, False)
        if not self._anim_on and self.view.animating():
            self._anim_on = True
            user32.SetTimer(self.hwnd, ANIM_TIMER, ANIM_MS, None)

    def _tracker(self) -> int:
        return user32.FindWindowW(TRACKER_CLASS, None) or 0

    def tracker_running(self) -> bool:
        return bool(self._tracker())

    def toggle_pause(self) -> None:
        tracker = self._tracker()
        if tracker:
            user32.PostMessageW(tracker, self.pause_msg, 0, 0)
            user32.SetTimer(self.hwnd, RELOAD_TIMER, RELOAD_DELAY_MS, None)

    def autostart_enabled(self) -> bool:
        from . import autostart

        try:
            return autostart.is_enabled()
        except OSError:
            return False

    def set_autostart(self, on: bool) -> None:
        from . import autostart

        try:
            autostart.set_enabled(on)
        except OSError:
            log.exception("Could not change Start with Windows")

    def db_path(self) -> str:
        return str(self.db)

    def theme_changed(self, theme: Theme) -> None:
        self._apply_caption(theme)

    def update_state(self) -> updates.UpdateState:
        return updates.UpdateState.load(self._update_file)

    def update_request(self, what: str) -> None:
        tracker = self._tracker()
        if tracker:
            user32.PostMessageW(tracker, self.update_msg, UPDATE_REQUESTS[what], 0)

    def can_install(self) -> bool:
        return launch.is_frozen()

    def open_url(self, url: str) -> None:
        if url.startswith("https://"):
            os.startfile(url)  # noqa: S606 - opens the default browser

    def open_data_folder(self) -> None:
        folder = self.db.parent
        if folder.is_dir():
            os.startfile(folder)  # noqa: S606 - opens File Explorer there

    def icons_changed(self, exe: str) -> None:
        self.icons.forget(exe)

    def not_tracked_changed(self) -> None:
        tracker = self._tracker()
        if tracker:
            user32.PostMessageW(tracker, self.not_tracked_msg, 0, 0)

    # Developer settings: the tracker writes the debug log; the window only asks.
    def _debug_path(self) -> Path:
        return debuglog.log_path(Path(self.db))

    def debug_log(self, what: str) -> None:
        tracker = self._tracker()
        code = {"on": DEBUG_ON, "off": DEBUG_OFF, "clear": DEBUG_CLEAR}[what]
        if tracker:
            user32.PostMessageW(tracker, self.debug_msg, code, 0)
        elif what == "clear":
            debuglog.DebugLog(self._debug_path()).clear()
        user32.SetTimer(self.hwnd, RELOAD_TIMER, RELOAD_DELAY_MS, None)  # repaint the size line

    def debug_log_size(self) -> int | None:
        try:
            return self._debug_path().stat().st_size
        except OSError:
            return None

    def open_debug_log(self) -> None:
        path = self._debug_path()
        if path.exists():
            os.startfile(path)  # noqa: S606 - the default editor for .log files (Notepad)

    def show_debug_folder(self) -> None:
        import subprocess

        path = self._debug_path()
        if path.exists():
            subprocess.Popen(["explorer.exe", f"/select,{path}"])  # noqa: S603,S607
        elif path.parent.is_dir():
            os.startfile(path.parent)  # noqa: S606

    def window_size(self) -> winsize.SizeInfo:
        return winsize.info(self.data, self._screen(), CW, CH)

    def set_window_size(self, action: str) -> None:
        if winsize.change(self.data, self._screen(), CW, CH, action):
            self._apply_size()

    def _mtime(self) -> float:
        try:
            return self._update_file.stat().st_mtime
        except OSError:
            return 0.0

    def _poll_update(self) -> None:
        if self._tracker_watch.lost(self.tracker_running()):
            # The tracker was ended (Task Manager, a crash): the window goes with it.
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
            return
        mtime = self._mtime()
        if mtime != self._update_mtime:
            state = updates.UpdateState.read(self._update_file)
            if state is not None:  # else caught mid-write: try again on the next poll
                self._update_mtime = mtime
                self.view.update_changed(state)

    def set_cursor(self, name: str) -> None:
        self._cursor = user32.LoadCursorW(None, ctypes.c_void_p(CURSORS.get(name, CURSORS["arrow"])))
        user32.SetCursor(self._cursor)

    # ------------------------------------------------------------ lifecycle

    def run(self) -> None:
        hinstance = kernel32.GetModuleHandleW(None)
        self._icon_big = icon_win.make_icon(32)
        self._icon_small = icon_win.make_icon(16)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinstance
        wc.hIcon = self._icon_big
        wc.hCursor = self._cursor
        wc.lpszClassName = CLASS_NAME
        if not user32.RegisterClassW(ctypes.byref(wc)):
            err = ctypes.get_last_error()
            if err != ERROR_CLASS_ALREADY_EXISTS:
                raise ctypes.WinError(err)

        x, y = self._saved_position()
        self.hwnd = user32.CreateWindowExW(0, CLASS_NAME, "Screen Time", STYLE, x, y, 400, 560,
                                           None, None, hinstance, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        user32.SendMessageW(self.hwnd, WM_SETICON, ICON_BIG, self._icon_big)
        user32.SendMessageW(self.hwnd, WM_SETICON, ICON_SMALL, self._icon_small)
        self._apply_size()
        self._apply_caption(self.view.theme)

        self._fill_app_names()
        self.view.reload()
        self._drop = imagein_win.DropTarget(self.hwnd, self.view,
                                            lambda x, y: (x / self.scale, y / self.scale))
        self._drop.register()
        user32.ShowWindow(self.hwnd, SW_SHOW)
        user32.UpdateWindow(self.hwnd)
        self._refresh()
        user32.SetTimer(self.hwnd, REFRESH_TIMER, REFRESH_MS, None)
        user32.SetTimer(self.hwnd, IDLE_TIMER, IDLE_POLL_MS, None)
        user32.SetTimer(self.hwnd, UPDATE_TIMER, UPDATE_POLL_MS, None)

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        self._close()

    def _paste(self) -> None:
        """Ctrl+V with an app menu or the icon panel open: an image goes to the icon panel, text to
        the name being typed."""
        image = imagein_win.clipboard_image(self.hwnd)
        if image is not None:
            self.view.receive_image(image)
            return
        text = imagein_win.clipboard_text(self.hwnd)
        if text:
            self.view.paste_text(text)

    def _fill_app_names(self) -> None:
        """Read names for apps the tracker saw before it recorded them (older history)."""
        from .appnames_win import friendly_name

        try:
            for exe, path in self.data.apps_needing_names():
                self.data.set_auto_name(exe, friendly_name(exe, path) or "")
        except Exception:
            log.exception("Could not fill in app names")

    def _close(self) -> None:
        if self.surface:
            self.surface.close()
        if self.fonts:
            self.fonts.close()
        self.storage.close()

    def _saved_position(self) -> tuple[int, int]:
        raw = self.data.get_setting("ui_pos")
        try:
            x, y = (int(v) for v in raw.split(","))
        except (AttributeError, ValueError):
            return CW_USEDEFAULT, CW_USEDEFAULT
        # Only if that spot is still on a monitor (a second screen may have gone).
        if not user32.MonitorFromPoint(wintypes.POINT(x + 60, y + 12), MONITOR_DEFAULTTONULL):
            return CW_USEDEFAULT, CW_USEDEFAULT
        return x, y

    def _save_position(self) -> None:
        rc = wintypes.RECT()
        if user32.GetWindowRect(self.hwnd, ctypes.byref(rc)):
            try:
                self.data.set_setting("ui_pos", f"{rc.left},{rc.top}")
            except Exception:
                log.exception("Could not save the window position")

    def _window_dpi(self) -> int:
        fn = getattr(user32, "GetDpiForWindow", None)
        return (fn(self.hwnd) if fn is not None else 96) or 96

    def _monitor_info(self, monitor=None) -> MONITORINFOEXW:
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(MONITORINFOEXW)
        mon = monitor or user32.MonitorFromWindow(self.hwnd, MONITOR_DEFAULTTONEAREST)
        if not mon or not user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
            # No monitor to ask: act like a plain 1080p screen.
            mi.rcMonitor = mi.rcWork = wintypes.RECT(0, 0, 1920, 1040)
        return mi

    def _frame(self, dpi: int) -> tuple[int, int]:
        """Device pixels the border and title bar add around the content at ``dpi``."""
        rc = wintypes.RECT(0, 0, 0, 0)
        adjust = getattr(user32, "AdjustWindowRectExForDpi", None)
        if adjust is not None:
            adjust(ctypes.byref(rc), STYLE, False, 0, dpi)
        else:
            user32.AdjustWindowRectEx(ctypes.byref(rc), STYLE, False, 0)
        return rc.right - rc.left, rc.bottom - rc.top

    def _screen(self, dpi: int | None = None, monitor=None) -> winsize.Screen:
        dpi = dpi or self._window_dpi()
        mi = self._monitor_info(monitor)
        mon, work = mi.rcMonitor, mi.rcWork
        fw, fh = self._frame(dpi)
        key = f"{mi.szDevice or 'screen'}@{mon.right - mon.left}x{mon.bottom - mon.top}"
        return winsize.Screen(key, work.right - work.left, work.bottom - work.top, dpi / 96, fw, fh)

    def _apply_size(self, dpi: int | None = None, suggested: wintypes.RECT | None = None) -> None:
        """Size the window for the monitor it's on (or is moving to): Auto or your saved size.

        Called at start, on a DPI change (with Windows' suggested rect), at the end of a move,
        when a display or the taskbar changes, and when you change the size."""
        dpi = dpi or self._window_dpi()
        fw, fh = self._frame(dpi)
        monitor = None
        if suggested is not None:
            monitor = user32.MonitorFromRect(ctypes.byref(suggested), MONITOR_DEFAULTTONEAREST)
        if self._moving and suggested is not None:
            # Mid-drag onto a monitor with other scaling: take Windows' rect as it is (a different
            # size here can bounce the window between monitors); the drop sets the real size.
            scale = max(0.5, (suggested.right - suggested.left - fw) / CW)
        else:
            scale = winsize.current_scale(self.data, self._screen(dpi, monitor), CW, CH)
        if scale != self.scale or self.fonts is None:
            self.scale = scale
            if self.fonts:
                self.fonts.close()
            if self.surface:
                self.surface.close()
                self.surface = None
            self.fonts = gfx_win.Fonts(self.scale)
            self.icons._cache.clear()
        w, h = round(CW * self.scale) + fw, round(CH * self.scale) + fh
        if suggested is not None:
            left, top = suggested.left, suggested.top
            if self._moving:
                w, h = suggested.right - left, suggested.bottom - top
        else:
            cur = wintypes.RECT()
            user32.GetWindowRect(self.hwnd, ctypes.byref(cur))
            left, top = cur.left, cur.top
        if not self._moving:  # keep it on the screen, but don't fight a drag in progress
            work = self._monitor_info(monitor).rcWork
            left = max(work.left, min(left, work.right - w))
            top = max(work.top, min(top, work.bottom - h))
        user32.SetWindowPos(self.hwnd, None, left, top, w, h, SWP_NOZORDER | SWP_NOACTIVATE)
        user32.InvalidateRect(self.hwnd, None, False)

    def _apply_caption(self, theme: Theme) -> None:
        if dwmapi is None or not self.hwnd:
            return
        for attr, value in ((DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if theme.name == "dark" else 0),
                            (DWMWA_CAPTION_COLOR, _colorref(theme.caption)),
                            (DWMWA_TEXT_COLOR, _colorref(theme.t1))):
            v = ctypes.c_int(value)
            dwmapi.DwmSetWindowAttribute(self.hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))

    # -------------------------------------------------------------- refresh

    def _refresh(self) -> None:
        """Ask the tracker to write what it has buffered, then reload shortly after."""
        tracker = self._tracker()
        if tracker:
            user32.PostMessageW(tracker, self.flush_msg, 0, 0)
            user32.SetTimer(self.hwnd, RELOAD_TIMER, RELOAD_DELAY_MS, None)
        else:
            self.view.reload()

    def _poll_idle(self) -> None:
        now = self.now_ms()
        idle = now - last_input_utc(now) >= IDLE_AFTER_MS
        if self.view.idle and not idle:
            self.view.set_idle(False)
            self._refresh()
        elif idle and not self.view.idle:
            self.view.set_idle(True)
        today = date.today()
        if today != self._today:
            old, self._today = self._today, today
            self.view.day_changed(old)
            self._refresh()

    # -------------------------------------------------------------- painting

    def paint(self, hdc: int) -> None:
        w, h = round(CW * self.scale), round(CH * self.scale)
        if self.surface is None or (self.surface.width, self.surface.height) != (w, h):
            if self.surface:
                self.surface.close()
            self.surface = gfx_win.Surface(w, h)
        canvas = gfx_win.GdipCanvas(self.surface.dc, self.fonts, self.icons)
        try:
            self.view.paint(canvas)
        finally:
            canvas.close()
        gfx_win.gdi32.BitBlt(hdc, 0, 0, w, h, self.surface.dc, 0, 0, SRCCOPY)

    # -------------------------------------------------------------- messages

    def _window_proc(self, hwnd, msg, wparam, lparam):
        try:
            result = self._handle(hwnd, msg, wparam, lparam)
            if result is not None:
                return result
        except Exception:
            log.exception("window message %#x failed", msg)
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _xy(self, lparam: int) -> tuple[float, float]:
        x, y = _signed_xy(lparam)
        return x / self.scale, y / self.scale

    def _handle(self, hwnd, msg, wparam, lparam):
        v = self.view
        if msg == WM_PAINT:
            ps = PAINTSTRUCT()
            hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
            try:
                self.paint(hdc)
            finally:
                user32.EndPaint(hwnd, ctypes.byref(ps))
            return 0
        if msg == WM_ERASEBKGND:
            return 1
        if msg == WM_MOUSEMOVE:
            if not self._tracking_leave:
                tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE, hwnd, 0)
                user32.TrackMouseEvent(ctypes.byref(tme))
                self._tracking_leave = True
            v.mouse_move(*self._xy(lparam))
            return 0
        if msg == WM_MOUSELEAVE:
            self._tracking_leave = False
            v.mouse_leave()
            return 0
        if msg == WM_LBUTTONDOWN:
            user32.SetCapture(hwnd)
            v.mouse_down(*self._xy(lparam), "left")
            return 0
        if msg == WM_LBUTTONUP:
            user32.ReleaseCapture()
            v.mouse_up(*self._xy(lparam), "left")
            return 0
        if msg == WM_RBUTTONDOWN:
            v.mouse_down(*self._xy(lparam), "right")
            return 0
        if msg == WM_MOUSEWHEEL:
            delta = (wparam >> 16) & 0xFFFF
            if delta & 0x8000:
                delta -= 0x10000
            if wparam & MK_CONTROL:
                self.set_window_size("bigger" if delta > 0 else "smaller")
            else:
                v.wheel(delta / 120)
            return 0
        if msg == WM_KEYDOWN:
            ctrl = user32.GetKeyState(VK_CONTROL) < 0 and user32.GetKeyState(VK_MENU) >= 0
            if ctrl and wparam in ZOOM_KEYS:
                self.set_window_size(ZOOM_KEYS[wparam])
                return 0
            if ctrl and wparam == VK_V and v.wants_image():
                self._paste()
                return 0
            name = KEYS.get(wparam)
            if name:
                v.key(name)
            return 0
        if msg == WM_CHAR:
            if wparam >= 32 and wparam != 127:
                v.char(chr(wparam))
            return 0
        if msg == WM_SETCURSOR and (lparam & 0xFFFF) == HTCLIENT:
            user32.SetCursor(self._cursor)
            return 1
        if msg == WM_TIMER:
            if wparam == ANIM_TIMER:
                if not v.tick():
                    user32.KillTimer(hwnd, ANIM_TIMER)
                    self._anim_on = False
            elif wparam == REFRESH_TIMER:
                if not v.idle:
                    self._refresh()
            elif wparam == RELOAD_TIMER:
                user32.KillTimer(hwnd, RELOAD_TIMER)
                v.reload()
            elif wparam == IDLE_TIMER:
                self._poll_idle()
            elif wparam == UPDATE_TIMER:
                self._poll_update()
            return 0
        if msg == WM_ACTIVATEAPP and wparam and not v.idle:
            self._refresh()
            return 0
        if msg == WM_DPICHANGED:
            rc = ctypes.cast(lparam, ctypes.POINTER(wintypes.RECT)).contents
            self._apply_size((wparam >> 16) & 0xFFFF, rc)
            return 0
        if msg == WM_ENTERSIZEMOVE:
            self._moving = True
            return 0
        if msg == WM_EXITSIZEMOVE:
            self._moving = False
            self._apply_size()  # dropped on another monitor: its size; and keep it on screen
            return 0
        if msg == WM_DISPLAYCHANGE or (msg == WM_SETTINGCHANGE and wparam == SPI_SETWORKAREA):
            self._apply_size()
            return None
        if msg == WM_CLOSE:
            self._save_position()
            user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            if getattr(self, "_drop", None) is not None:
                self._drop.revoke()
            user32.PostQuitMessage(0)
            return 0
        return None


def bring_existing_to_front() -> bool:
    hwnd = user32.FindWindowW(CLASS_NAME, None)
    if not hwnd:
        return False
    user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    return True


def run_window(db_path: Path) -> int:
    """Open the window, or bring an open one to the front. Returns when it closes."""
    handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if not handle or ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        bring_existing_to_front()
        return 0
    enable_dpi_awareness()
    gfx_win.startup()
    ScreenTimeWindow(db_path).run()
    return 0


def render_png(db_path: Path, out: Path, scale: float = 1.0, setup=None, today=None) -> None:
    """Paint the view offscreen with the real GDI+ drawing and save it (tests, screenshots).

    ``setup(view)`` runs after a first paint, so it can find controls in ``view._hits``."""
    gfx_win.startup()
    storage = Storage(db_path)
    try:
        from .demo import FakeHost

        data = UiData(storage.conn)
        clock = [0.0]
        view = ScreenTimeView(data, FakeHost(datetime.now()), clock=lambda: clock[0],
                              today=(lambda: today) if today else None, seed=1)
        view.clock_ref = clock
        view.reload()
        fonts = gfx_win.Fonts(scale)
        surface = gfx_win.Surface(round(CW * scale), round(CH * scale))
        for final in (False, True):
            if final and setup:
                setup(view)
            canvas = gfx_win.GdipCanvas(surface.dc, fonts, AppIcons(data))
            try:
                view.paint(canvas)
            finally:
                canvas.close()
        surface.save_png(str(out))
        surface.close()
        fonts.close()
    finally:
        storage.close()
