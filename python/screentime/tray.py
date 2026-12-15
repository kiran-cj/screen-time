"""Tray icon: double-click opens the Screen Time window; the menu has Open Screen Time,
Today's report, Pause/Resume, Start with Windows and Quit.

Built on ``Shell_NotifyIconW`` through ``ctypes`` and the host's hidden window, so it adds no
dependency and no extra thread. The window and the report each run in their own process, keeping
the always-on tracker small (spec: the report runs separately).
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path
from typing import TYPE_CHECKING

from . import autostart
from .app import now_ms
from .platform_win import WM_APP, user32

if TYPE_CHECKING:
    from .platform_win import WindowsHost

shell32 = ctypes.WinDLL("shell32", use_last_error=True)

WM_NULL = 0x0000
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B

NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 0x1, 0x2, 0x4
MF_STRING, MF_SEPARATOR, MF_CHECKED = 0x0, 0x800, 0x8
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY = 0x2, 0x100, 0x80
IDI_APPLICATION = 32512
SM_CXSMICON = 49
CREATE_NEW_CONSOLE = 0x10

TRAY_MESSAGE = WM_APP + 1
CMD_REPORT, CMD_PAUSE, CMD_QUIT, CMD_AUTOSTART, CMD_WINDOW = 1, 2, 3, 4, 5


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", wintypes.HICON),
    ]


shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = wintypes.BOOL
user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
user32.LoadIconW.restype = wintypes.HICON
user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
user32.RegisterWindowMessageW.restype = wintypes.UINT
user32.CreatePopupMenu.argtypes = []
user32.CreatePopupMenu.restype = wintypes.HMENU
user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
user32.AppendMenuW.restype = wintypes.BOOL
user32.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, wintypes.HWND, wintypes.LPVOID]
user32.TrackPopupMenu.restype = ctypes.c_int
user32.DestroyMenu.argtypes = [wintypes.HMENU]
user32.DestroyMenu.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int


class TrayIcon:
    def __init__(self, host: WindowsHost) -> None:
        self.host = host
        self._data = NOTIFYICONDATAW()
        self._data.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        self._data.hWnd = host.hwnd
        self._data.uID = 1
        self._data.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        self._data.uCallbackMessage = TRAY_MESSAGE
        self._data.hIcon = _tray_icon()
        self._data.szTip = "Screen Time"
        host.register_message(TRAY_MESSAGE, self._on_tray_message)
        # Explorer broadcasts this after it restarts; the icon has to be added again.
        host.register_message(user32.RegisterWindowMessageW("TaskbarCreated"), self._on_taskbar_created)

    def show(self) -> None:
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self._data))

    def hide(self) -> None:
        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._data))

    def _set_tip(self, text: str) -> None:
        self._data.szTip = text
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._data))

    def update_tip(self) -> None:
        self._set_tip("Screen Time (paused)" if self.host.app.paused else "Screen Time")

    def _on_taskbar_created(self, wparam, lparam) -> int:
        self.show()
        return 0

    def _on_tray_message(self, wparam, lparam) -> int:
        event = lparam & 0xFFFF
        if event == WM_LBUTTONDBLCLK:
            self.open_window()
        elif event in (WM_RBUTTONUP, WM_CONTEXTMENU):
            self._show_menu()
        return 0

    def _show_menu(self) -> None:
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, MF_STRING, CMD_WINDOW, "Open Screen Time")
        user32.AppendMenuW(menu, MF_STRING, CMD_REPORT, "Today's report")
        pause_label = "Resume tracking" if self.host.app.paused else "Pause tracking"
        user32.AppendMenuW(menu, MF_STRING, CMD_PAUSE, pause_label)
        auto_flags = MF_STRING | (MF_CHECKED if autostart.is_enabled() else 0)
        user32.AppendMenuW(menu, auto_flags, CMD_AUTOSTART, "Start with Windows")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, CMD_QUIT, "Quit")
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        # Without this the menu does not close when the user clicks elsewhere.
        user32.SetForegroundWindow(self.host.hwnd)
        cmd = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY,
                                    pt.x, pt.y, 0, self.host.hwnd, None)
        user32.PostMessageW(self.host.hwnd, WM_NULL, 0, 0)
        user32.DestroyMenu(menu)

        if cmd == CMD_WINDOW:
            self.open_window()
        elif cmd == CMD_REPORT:
            self.open_report()
        elif cmd == CMD_PAUSE:
            self.host.toggle_pause()
            self.update_tip()
        elif cmd == CMD_AUTOSTART:
            autostart.set_enabled(not autostart.is_enabled())
        elif cmd == CMD_QUIT:
            self.host.quit()

    def _launch(self, python: Path, args: list[str], flags: int = 0) -> None:
        package_root = str(Path(__file__).resolve().parents[1])
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [package_root, env.get("PYTHONPATH")]))
        subprocess.Popen([str(python), "-m", "screentime", *args], creationflags=flags, env=env)

    def open_window(self) -> None:
        """Commit what is buffered, then open the window in its own process (no console).
        A window that is already open comes to the front instead."""
        self.host.app.flush(now_ms())
        python = Path(sys.executable)
        pythonw = python.with_name("pythonw.exe")
        if pythonw.exists():
            python = pythonw
        self._launch(python, ["--db", str(self.host.app.storage.path), "window"])

    def open_report(self) -> None:
        """Commit what is buffered, then show the report in its own console window."""
        self.host.app.flush(now_ms())
        python = Path(sys.executable)
        if python.name.lower() == "pythonw.exe":  # pythonw has no console to print to
            python = python.with_name("python.exe")
        db = str(self.host.app.storage.path)
        self._launch(python, ["report", "--wait", "--db", db], CREATE_NEW_CONSOLE)


def _tray_icon() -> int:
    """The checker icon at the tray's size, or the stock application icon if that fails."""
    try:
        from .icon_win import make_icon

        icon = make_icon(user32.GetSystemMetrics(SM_CXSMICON) or 16)
        if icon:
            return icon
    except OSError:
        pass
    return user32.LoadIconW(None, IDI_APPLICATION)
