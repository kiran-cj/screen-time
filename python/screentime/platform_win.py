"""The Windows layer (spec section 13). The only module, with tray.py, that talks to Win32.

Everything runs on one thread around one hidden top-level window and its message loop. While
nothing happens the thread sits inside ``GetMessageW`` and uses no CPU. Signals:

* ``SetWinEventHook(EVENT_SYSTEM_FOREGROUND)``: foreground app changed.
* ``WTSRegisterSessionNotification``: lock and unlock.
* ``WM_POWERBROADCAST``: suspend and resume.
* ``WM_QUERYENDSESSION`` / ``WM_ENDSESSION``: log off and shut down.
* A coalescable timer: the idle check (30 s while ACTIVE or IDLE, 5 min otherwise), which also
  runs the daily update check (see updates.py).

The window is top level but never shown, because message-only windows do not receive the
broadcast power and end-session messages.

Uses only ``ctypes`` from the standard library, so the Python MVP has no runtime dependencies.
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import TYPE_CHECKING

from . import debuglog, launch, updates
from .app import App, now_ms
from .notrack import Focus

if TYPE_CHECKING:
    from .tray import TrayIcon

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)

LRESULT = wintypes.LPARAM
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
WINEVENTPROC = ctypes.WINFUNCTYPE(
    None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
    wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD,
)
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

# Messages and constants
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_TIMER = 0x0113
WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1
WM_APP = 0x8000

WTS_SESSION_LOCK = 0x7
WTS_SESSION_UNLOCK = 0x8
NOTIFY_FOR_THIS_SESSION = 0

PBT_APMSUSPEND = 0x4
PBT_APMRESUMESUSPEND = 0x7
PBT_APMRESUMEAUTOMATIC = 0x12

EVENT_SYSTEM_FOREGROUND = 0x0003
WINEVENT_OUTOFCONTEXT = 0x0000

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
DESKTOP_SWITCHDESKTOP = 0x0100
ERROR_ALREADY_EXISTS = 183

FLUSH_MESSAGE = "ScreenTime.Flush"
"""Registered message the window sends so the tracker writes what it has buffered."""
PAUSE_MESSAGE = "ScreenTime.TogglePause"
DEBUG_MESSAGE = "ScreenTime.Debug"
"""Registered message the window's Developer settings send. wParam: DEBUG_OFF, DEBUG_ON, DEBUG_CLEAR."""
DEBUG_OFF, DEBUG_ON, DEBUG_CLEAR = 0, 1, 2
NOT_TRACKED_MESSAGE = "ScreenTime.NotTracked"
"""The window changed the Not tracked list; the tracker reloads it."""
"""Registered message the window's Pause switch sends."""
UPDATE_MESSAGE = "ScreenTime.Update"
"""Registered message for updates. wParam: one of the UPDATE_* requests below."""
UPDATE_CHANGED, UPDATE_CHECK, UPDATE_INSTALL, UPDATE_CANCEL, UPDATE_SETTINGS = 0, 1, 2, 3, 4
"""CHANGED is the tracker's own worker thread saying update.json changed; SETTINGS is the window
saying "Update automatically" was switched."""
UPDATE_REQUESTS = {"check": UPDATE_CHECK, "install": UPDATE_INSTALL, "cancel": UPDATE_CANCEL,
                   "settings": UPDATE_SETTINGS}
WINDOW_CLASS = "ScreenTimeWindowUI"

IDLE_TIMER_ID = 1
TIMER_TOLERANCE_MS = 5_000  # lets Windows batch our wake-up with others


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


TH32CS_SNAPPROCESS = 0x2
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def _declare() -> None:
    """Give every function exact signatures: handles are pointer-sized on 64-bit Windows."""
    H, U, D, B = wintypes.HANDLE, wintypes.UINT, wintypes.DWORD, wintypes.BOOL
    # ctypes function pointers are not hashable, so this is a list rather than a dict.
    sigs = [
        (user32.RegisterClassW, [ctypes.POINTER(WNDCLASSW)], wintypes.ATOM),
        (user32.CreateWindowExW, [D, wintypes.LPCWSTR, wintypes.LPCWSTR, D, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                  wintypes.HINSTANCE, wintypes.LPVOID], wintypes.HWND),
        (user32.DefWindowProcW, [wintypes.HWND, U, wintypes.WPARAM, wintypes.LPARAM], LRESULT),
        (user32.DestroyWindow, [wintypes.HWND], B),
        (user32.PostQuitMessage, [ctypes.c_int], None),
        (user32.PostMessageW, [wintypes.HWND, U, wintypes.WPARAM, wintypes.LPARAM], B),
        (user32.GetMessageW, [ctypes.POINTER(wintypes.MSG), wintypes.HWND, U, U], B),
        (user32.TranslateMessage, [ctypes.POINTER(wintypes.MSG)], B),
        (user32.DispatchMessageW, [ctypes.POINTER(wintypes.MSG)], LRESULT),
        (user32.SetWinEventHook, [D, D, wintypes.HMODULE, WINEVENTPROC, D, D, D], H),
        (user32.UnhookWinEvent, [H], B),
        (user32.GetForegroundWindow, [], wintypes.HWND),
        (kernel32.CreateToolhelp32Snapshot, [D, D], H),
        (kernel32.Process32FirstW, [H, ctypes.POINTER(PROCESSENTRY32W)], B),
        (kernel32.Process32NextW, [H, ctypes.POINTER(PROCESSENTRY32W)], B),
        (user32.GetWindowThreadProcessId, [wintypes.HWND, ctypes.POINTER(D)], D),
        (user32.EnumChildWindows, [wintypes.HWND, WNDENUMPROC, wintypes.LPARAM], B),
        (user32.GetClassNameW, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int], ctypes.c_int),
        (user32.IsWindowVisible, [wintypes.HWND], B),
        (user32.GetWindowLongW, [wintypes.HWND, ctypes.c_int], wintypes.LONG),
        (user32.GetLastInputInfo, [ctypes.POINTER(LASTINPUTINFO)], B),
        (user32.SetTimer, [wintypes.HWND, ctypes.c_size_t, U, wintypes.LPVOID], ctypes.c_size_t),
        (user32.KillTimer, [wintypes.HWND, ctypes.c_size_t], B),
        (user32.OpenInputDesktop, [D, B, D], H),
        (user32.CloseDesktop, [H], B),
        (kernel32.GetModuleHandleW, [wintypes.LPCWSTR], wintypes.HMODULE),
        (kernel32.GetTickCount, [], D),
        (kernel32.OpenProcess, [D, B, D], H),
        (kernel32.CloseHandle, [H], B),
        (kernel32.QueryFullProcessImageNameW, [H, D, wintypes.LPWSTR, ctypes.POINTER(D)], B),
        (kernel32.CreateMutexW, [wintypes.LPVOID, B, wintypes.LPCWSTR], H),
        (user32.RegisterWindowMessageW, [wintypes.LPCWSTR], U),
        (user32.FindWindowW, [wintypes.LPCWSTR, wintypes.LPCWSTR], wintypes.HWND),
        (wtsapi32.WTSRegisterSessionNotification, [wintypes.HWND, D], B),
        (wtsapi32.WTSUnRegisterSessionNotification, [wintypes.HWND], B),
    ]
    for fn, args, res in sigs:
        fn.argtypes, fn.restype = args, res
    try:  # Windows 8+: a timer Windows may delay slightly to batch wake-ups.
        user32.SetCoalescableTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, U, wintypes.LPVOID, U]
        user32.SetCoalescableTimer.restype = ctypes.c_size_t
    except AttributeError:
        pass


_declare()


# ---------------------------------------------------------------------------- queries

EXE_PATHS: dict[str, str] = {}
"""Full path of each exe seen, by lower-case file name, so the window can show its icon."""


def _image_path(pid: int) -> tuple[str | None, str | None]:
    """(full exe path, None), or (None, why it failed) for the debug log."""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None, f"OpenProcess error {ctypes.get_last_error()}"
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return None, f"QueryFullProcessImageName error {ctypes.get_last_error()}"
        return buf.value, None
    finally:
        kernel32.CloseHandle(handle)


def process_exe(pid: int) -> str | None:
    path, _ = _image_path(pid)
    if not path:
        return None
    exe = os.path.basename(path).lower()
    if exe not in EXE_PATHS:
        EXE_PATHS[exe] = path
    return exe


def snapshot_exe(pid: int) -> str | None:
    """A process's exe name from a process snapshot, which needs no handle to the process (so it
    works where OpenProcess is refused). Slower: the debug log only, for now."""
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return None
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.th32ProcessID == pid:
                return entry.szExeFile.lower()
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
        return None
    finally:
        kernel32.CloseHandle(snap)


def window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def window_exe(hwnd: int | None) -> str | None:
    """The exe that owns a window. For Store apps, looks past ApplicationFrameHost.exe."""
    if not hwnd:
        return None
    host_pid = window_pid(hwnd)
    exe = process_exe(host_pid)
    if exe != "applicationframehost.exe":
        return exe

    found: list[str] = []

    @WNDENUMPROC
    def visit(child, _):
        pid = window_pid(child)
        if pid != host_pid:
            name = process_exe(pid)
            if name:
                found.append(name)
                return False
        return True

    user32.EnumChildWindows(hwnd, visit, 0)
    return found[0] if found else exe


def foreground_exe() -> str | None:
    return window_exe(user32.GetForegroundWindow())


GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080


def window_focus(hwnd: int | None) -> Focus:
    """The exe plus what kind of window it is (class name, visible, tool window), for the Not tracked
    list. The class is a fixed internal name like Shell_TrayWnd, never the window's title."""
    exe = window_exe(hwnd)
    if not hwnd:
        return Focus(exe)
    buf = ctypes.create_unicode_buffer(256)
    n = user32.GetClassNameW(hwnd, buf, 256)
    ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF
    return Focus(exe, buf.value[:n] if n > 0 else "", bool(user32.IsWindowVisible(hwnd)),
                 bool(ex & WS_EX_TOOLWINDOW))


def foreground_focus() -> Focus:
    return window_focus(user32.GetForegroundWindow())


def describe(hwnd: int | None, focus: Focus) -> str:
    """One debug-log description of a window: exe, process id, class and flags. When the exe can't
    be read, why, and the name a process snapshot gives instead. Never the window's title."""
    if not hwnd:
        return "no window"
    pid = window_pid(hwnd)
    flags = ["visible" if focus.visible else "hidden"]
    if focus.tool:
        flags.append("toolwindow")
    if focus.cls == "#32768":
        flags.append("menu")
    text = f"{focus.exe or 'exe=NONE'} pid={pid} class={focus.cls!r} {' '.join(flags)}"
    if focus.exe is None:
        _, why = _image_path(pid)
        text += f" [{why or 'no exe'}; process list says {snapshot_exe(pid) or 'nothing'}]"
    return text


def last_input_utc(now: int) -> int:
    """Last keyboard/mouse input as UTC ms. Tick counts wrap every 49.7 days, hence the mask."""
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return now
    idle = (kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF
    return now - idle


def session_locked() -> bool:
    """True if the input desktop is not ours, which is the case on the lock screen."""
    desk = user32.OpenInputDesktop(0, False, DESKTOP_SWITCHDESKTOP)
    if not desk:
        return True
    user32.CloseDesktop(desk)
    return False


def acquire_single_instance(name: str = "Local\\ScreenTimeTracker", wait_s: float = 0) -> bool:
    """Hold a named mutex for the life of the process; False if another tracker has it.

    ``wait_s``: keep trying this long, for a tracker started by an update while the old one exits.
    """
    deadline = time.monotonic() + wait_s
    while True:
        handle = kernel32.CreateMutexW(None, False, name)
        if handle and ctypes.get_last_error() != ERROR_ALREADY_EXISTS:
            return True
        if handle:
            kernel32.CloseHandle(handle)  # or our own handle keeps the mutex alive
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)


# ---------------------------------------------------------------------------- host

class WindowsHost:
    """Owns the hidden window and message loop, and feeds Windows events to :class:`App`."""

    CLASS_NAME = "ScreenTimeTrackerWindow"

    def __init__(self, app: App, open_window: bool = False) -> None:
        self.app = app
        self._open_window = open_window
        self.updater: updates.Updater | None = None
        self._update_msg = 0
        self.hwnd: int | None = None
        self.tray: TrayIcon | None = None
        self._locked = False
        self._timer_ms = 0
        self._stopped = False
        # Keep the ctypes callbacks referenced, or they are garbage collected.
        self._wndproc = WNDPROC(self._window_proc)
        self._winevent = WINEVENTPROC(self._on_win_event)
        self._hook = None
        self._handlers: dict[int, callable] = {}
        self._named: set[str] = set()
        self._update_status = ""

    # -------------------------------------------------------------- debug log

    def _log(self, kind: str, text: str) -> None:
        self.app._log(now_ms(), kind, text)

    def set_debug(self, on: bool) -> None:
        """Start or stop writing the debug log (see debuglog.py)."""
        if on and not self.app.debug:
            self.app.debug = debuglog.DebugLog(debuglog.log_path(Path(self.app.storage.path)))
            hwnd = user32.GetForegroundWindow()
            self._log("DEBUG", f"debug log on, tracker pid {os.getpid()}, state "
                      f"{self.app.tracker.state.value}, tracking {self.app.tracking()}"
                      + (" (paused)" if self.app.paused else ""))
            self._log("DEBUG", "in front: " + describe(hwnd, window_focus(hwnd)))
        elif not on and self.app.debug:
            self._log("DEBUG", "debug log off")
            self.app.debug.close()
            self.app.debug = None

    def _on_debug_request(self, wparam, lparam) -> int:
        if wparam == DEBUG_CLEAR:
            if self.app.debug:
                self.app.debug.clear()
                self._log("DEBUG", "log cleared")
            else:
                debuglog.DebugLog(debuglog.log_path(Path(self.app.storage.path))).clear()
        else:
            self.set_debug(wparam == DEBUG_ON)
        return 0

    def _log_check(self, now: int) -> None:
        """Each timer tick: input idle time, what is tracked, and the window really in front.
        MISMATCH: a foreground change was missed or could not be read."""
        idle_s = (now - last_input_utc(now)) / 1000
        hwnd = user32.GetForegroundWindow()
        focus = window_focus(hwnd)
        span = self.app.tracker.open_span
        flag = ""
        if span is not None and span.exe != focus.exe and not self.app.tracker.carrying:
            flag = "  MISMATCH"
        self._log("CHECK", f"state={self.app.tracker.state.value} idle={idle_s:.0f}s "
                  f"tracking={self.app.tracking()} front: {describe(hwnd, focus)}{flag}")

    def _log_update(self) -> None:
        u = self.updater
        if u is None or not self.app.debug:
            return
        st = u.state
        if st.status == self._update_status:
            return
        self._update_status = st.status
        latest = (st.latest or {}).get("version")
        extra = f", latest {latest}" if latest else ""
        self._log("UPDATE", f"{st.status}{extra}" + (f" ({st.error})" if st.error else ""))

    # --------------------------------------------------------------- lifecycle

    def run(self) -> None:
        hinstance = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinstance
        wc.lpszClassName = self.CLASS_NAME
        if not user32.RegisterClassW(ctypes.byref(wc)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.hwnd = user32.CreateWindowExW(
            0, self.CLASS_NAME, "Screen Time", 0, 0, 0, 0, 0, None, None, hinstance, None
        )
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())

        wtsapi32.WTSRegisterSessionNotification(self.hwnd, NOTIFY_FOR_THIS_SESSION)
        self._hook = user32.SetWinEventHook(
            EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, None,
            self._winevent, 0, 0, WINEVENT_OUTOFCONTEXT,
        )

        from .tray import TrayIcon  # imported here so tray.py can import this module

        self.tray = TrayIcon(self)
        self.tray.show()

        self.register_message(user32.RegisterWindowMessageW(FLUSH_MESSAGE), self._on_flush_request)
        self.register_message(user32.RegisterWindowMessageW(PAUSE_MESSAGE), self._on_pause_request)
        self.register_message(user32.RegisterWindowMessageW(DEBUG_MESSAGE), self._on_debug_request)
        self._update_msg = user32.RegisterWindowMessageW(UPDATE_MESSAGE)
        self.register_message(self._update_msg, self._on_update_message)
        exe = Path(sys.executable) if launch.is_frozen() else None
        hwnd = self.hwnd
        self.updater = updates.Updater(
            updates.state_path(self.app.storage.path), exe,
            notify=lambda: user32.PostMessageW(hwnd, self._update_msg, UPDATE_CHANGED, 0))

        self.register_message(user32.RegisterWindowMessageW(NOT_TRACKED_MESSAGE), self._on_not_tracked)

        self._locked = session_locked()
        if self.app.storage.get_meta(debuglog.META_KEY) == "1":
            self.set_debug(True)
        self._log("START", f"tracker starting, locked={self._locked}")
        focus = foreground_focus()
        self.app.start(now_ms(), focus, self._locked)
        self._note_path(focus.exe)
        self._update_timer()
        if self._open_window and self.tray:
            self.tray.open_window()

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        self._shutdown()

    def quit(self) -> None:
        """Stop tracking and close the Screen Time window too, if it is open."""
        window = user32.FindWindowW(WINDOW_CLASS, None)
        if window:
            user32.PostMessageW(window, WM_CLOSE, 0, 0)
        user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)

    def _shutdown(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        self._log("STOP", "tracker stopping")
        self.app.stop(now_ms())
        self.set_debug(False)
        if self._hook:
            user32.UnhookWinEvent(self._hook)
        if self.tray:
            self.tray.hide()
        if self.hwnd:
            wtsapi32.WTSUnRegisterSessionNotification(self.hwnd)

    def register_message(self, msg: int, handler) -> None:
        """Let the tray route its own window messages through this window."""
        self._handlers[msg] = handler

    def _on_flush_request(self, wparam, lparam) -> int:
        self.app.flush(now_ms())
        return 0

    def _on_not_tracked(self, wparam, lparam) -> int:
        self.app.reload_not_tracked()
        return 0

    def _on_pause_request(self, wparam, lparam) -> int:
        self.toggle_pause()
        if self.tray:
            self.tray.update_tip()
        return 0

    # ----------------------------------------------------------------- updates

    def _auto_update(self) -> bool:
        return self.app.storage.get_meta("auto_update") == "1"

    def _user_idle(self, now: int) -> bool:
        return now - last_input_utc(now) >= self.app.settings.idle_threshold_ms

    def _on_update_message(self, wparam, lparam) -> int:
        u = self.updater
        if u is None:
            return 0
        names = {UPDATE_CHECK: "check", UPDATE_INSTALL: "install", UPDATE_CANCEL: "cancel"}
        if wparam in names:
            self._log("UPDATE", f"{names[wparam]} asked for from the window")
        if wparam == UPDATE_CHECK:
            u.check()
        elif wparam == UPDATE_INSTALL:
            u.install()
        elif wparam == UPDATE_CANCEL:
            u.cancel()
        elif wparam == UPDATE_SETTINGS:
            u.tick(now_ms(), self._auto_update())
        self._log_update()
        self._maybe_install(now_ms())
        return 0

    def _update_tick(self, now: int) -> None:
        if self.updater is None:
            return
        self.updater.tick(now, self._auto_update())
        self._log_update()
        self._maybe_install(now)

    def _maybe_install(self, now: int) -> None:
        """Restart into a downloaded update: at once after "Install", or once the user is idle
        when it came from "Update automatically"."""
        u = self.updater
        if u is None or u.state.status != updates.READY or not u.can_install:
            return
        if u.install_when_ready or (self._auto_update() and self._user_idle(now)):
            self._restart_into_update()

    def _restart_into_update(self) -> None:
        u = self.updater
        exe = u.exe
        u.mark_installing()
        self._log("UPDATE", "installing: restarting into the new version")
        window = user32.FindWindowW(WINDOW_CLASS, None)
        try:
            updates.swap(exe)
        except OSError:
            log.exception("Could not swap in the update")
            u.install_failed("Couldn't replace ScreenTime.exe")
            return
        args = ["--db", str(self.app.storage.path), "run", "--after-update"]
        if window:
            args.append("--open-window")
        try:
            # The new tracker waits for this one to exit (single-instance mutex).
            subprocess.Popen([str(exe), *args], env=launch.child_env())
        except OSError:
            log.exception("Could not start the updated exe")
            try:
                os.replace(exe, updates.new_path(exe))
                os.replace(updates.old_path(exe), exe)
            except OSError:
                log.exception("Could not put the old exe back")
            u.install_failed("Couldn't start the new version")
            return
        self.quit()  # closes the window too

    def _note_path(self, exe: str | None) -> None:
        """Record an exe's path (for its icon) and its own name, once per exe per run."""
        if not exe or exe not in EXE_PATHS or exe in self._named:
            return
        self._named.add(exe)
        from .appnames_win import friendly_name

        path = EXE_PATHS[exe]
        self.app.storage.note_app_path(exe, path, friendly_name(exe, path) or "")

    def toggle_pause(self) -> None:
        now = now_ms()
        if self.app.paused:
            self._log("PAUSE", "resumed")
            self.app.unpause(now, foreground_focus(), self._locked)
        else:
            self._log("PAUSE", "paused")
            self.app.pause(now)
        self._update_timer()

    # ------------------------------------------------------------------ events

    def _on_win_event(self, hook, event, hwnd, id_object, id_child, thread, time_ms) -> None:
        try:
            if event == EVENT_SYSTEM_FOREGROUND and not self.app.paused:
                focus = window_focus(hwnd)
                if self.app.debug:
                    self._log("FG", describe(hwnd, focus))
                self.app.on_foreground(now_ms(), focus)
                self._note_path(focus.exe)
                self._update_timer()
            elif event == EVENT_SYSTEM_FOREGROUND and self.app.debug:
                self._log("FG", f"(paused, not tracked) {describe(hwnd, window_focus(hwnd))}")
        except Exception as exc:
            log.exception("foreground event failed")
            self._log("ERROR", f"foreground event failed: {exc!r}")

    def _window_proc(self, hwnd, msg, wparam, lparam):
        try:
            result = self._handle(hwnd, msg, wparam, lparam)
            if result is not None:
                return result
        except Exception as exc:
            log.exception("message %#x failed", msg)
            self._log("ERROR", f"message {msg:#x} failed: {exc!r}")
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _handle(self, hwnd, msg, wparam, lparam):
        if self._stopped:
            return None
        now = now_ms()
        paused = self.app.paused
        if msg == WM_TIMER and wparam == IDLE_TIMER_ID:
            if self.app.debug:
                self._log_check(now)
            if not paused:
                self.app.on_timer(now, last_input_utc(now))
            else:
                self.app.flush(now)
            self._update_timer()
            self._update_tick(now)
            return 0
        if msg == WM_WTSSESSION_CHANGE:
            if wparam in (WTS_SESSION_LOCK, WTS_SESSION_UNLOCK):
                self._log("SESSION", "locked" if wparam == WTS_SESSION_LOCK else "unlocked")
            if wparam == WTS_SESSION_LOCK:
                self._locked = True
                if not paused:
                    self.app.on_lock(now)
            elif wparam == WTS_SESSION_UNLOCK:
                self._locked = False
                if not paused:
                    self.app.on_unlock(now)
            self._update_timer()
            return 0
        if msg == WM_POWERBROADCAST:
            if wparam in (PBT_APMSUSPEND, PBT_APMRESUMEAUTOMATIC, PBT_APMRESUMESUSPEND):
                self._log("POWER", {PBT_APMSUSPEND: "suspend", PBT_APMRESUMEAUTOMATIC: "resume",
                                    PBT_APMRESUMESUSPEND: "resume (user)"}[wparam])
            if wparam == PBT_APMSUSPEND and not paused:
                self.app.on_suspend(now)
            elif wparam in (PBT_APMRESUMEAUTOMATIC, PBT_APMRESUMESUSPEND) and not paused:
                self.app.on_resume(now, session_locked())
            self._update_timer()
            return 1
        if msg == WM_QUERYENDSESSION:
            return 1
        if msg == WM_ENDSESSION:
            if wparam:
                self._log("SESSION", "Windows is signing out or shutting down")
                self._shutdown()
            return 0
        if msg == WM_CLOSE:
            user32.DestroyWindow(hwnd)
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        handler = self._handlers.get(msg)
        if handler is not None:
            return handler(wparam, lparam)
        return None

    def _update_timer(self) -> None:
        """30 s idle checks while ACTIVE or IDLE; a 5 min heartbeat otherwise."""
        s = self.app.settings
        interval = s.idle_check_interval_ms if self.app.needs_fast_timer else s.last_seen_interval_ms
        if interval == self._timer_ms:
            return
        self._timer_ms = interval
        if hasattr(user32, "SetCoalescableTimer"):
            user32.SetCoalescableTimer(self.hwnd, IDLE_TIMER_ID, interval, None, TIMER_TOLERANCE_MS)
        else:
            user32.SetTimer(self.hwnd, IDLE_TIMER_ID, interval, None)
