"""Not tracked: Windows pieces and apps whose focus time goes to the app used before them.

CJ, Dec 18 2026. Like iPhone Screen Time, which never counts Face ID or the search bar, Windows Search,
Start, flyouts, sign-in prompts, menus and so on never show up as apps. While one has focus, the app
used before it keeps its span, for at most a minute (``Settings.ignore_cap_ms``).

Built-in pieces come in groups the window lists by name. The user can take a group off the list, and
add any app with "Do Not Track" from its right-click menu. Both live in the ``not_tracked`` table.

Rules that keep it safe on any Windows build:

* Each group lists every known exe and window class, old and new (Search alone has three exes).
* Popup menus, tool windows and invisible windows are matched by what they are, not by name.
* Anything not recognised is tracked as a normal app, and an exe that can't be read is never treated
  as not tracked (it stays a visible gap, see tracking-bugs). A new Windows build can at worst add a
  row the user hides with "Do Not Track"; it can never lose or move time.

No Windows calls here: ``platform_win`` reads the focused window's exe, class and styles.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

MENU_CLASS = "#32768"
"""The window class of every popup menu (right-click menus, tray icon menus)."""


@dataclass(frozen=True)
class Group:
    key: str
    name: str
    exes: frozenset[str] = frozenset()
    classes: frozenset[tuple[str, str]] = frozenset()
    """(exe, window class) pairs, for pieces that share an exe with something tracked."""
    menus: bool = False
    """Also matches popup menus, tool windows and invisible windows of any app."""


def _g(key: str, name: str, exes: Iterable[str] = (), classes: Iterable[tuple[str, str]] = (),
       menus: bool = False) -> Group:
    return Group(key, name, frozenset(exes), frozenset((e, c.lower()) for e, c in classes), menus)


EXPLORER = "explorer.exe"

GROUPS: tuple[Group, ...] = (
    _g("search", "Windows Search", ["searchhost.exe", "searchapp.exe", "searchui.exe"]),
    _g("start", "Start menu", ["startmenuexperiencehost.exe"]),
    # explorer.exe is also the desktop and File Explorer, which stay tracked: only these classes go.
    _g("taskbar", "Taskbar, Alt+Tab and Task View", classes=[
        (EXPLORER, "Shell_TrayWnd"), (EXPLORER, "Shell_SecondaryTrayWnd"),
        (EXPLORER, "XamlExplorerHostIslandWindow"),  # Alt+Tab and Task View, Windows 11
        (EXPLORER, "MultitaskingViewFrame"),  # Alt+Tab, Windows 10
        (EXPLORER, "TaskSwitcherWnd"), (EXPLORER, "ForegroundStaging"),
        (EXPLORER, "TaskListThumbnailWnd"),  # taskbar thumbnails
        (EXPLORER, "NotifyIconOverflowWindow"),  # tray overflow, Windows 10
        (EXPLORER, "TopLevelWindowForOverflowXamlIsland"),  # tray overflow, Windows 11
    ]),
    _g("notifications", "Notifications and Quick Settings",
       ["shellexperiencehost.exe", "shellhost.exe", "sihost.exe"]),
    _g("emoji", "Emoji and clipboard panel", ["textinputhost.exe"]),
    _g("widgets", "Widgets", ["widgets.exe", "widgetboard.exe"]),
    _g("signin", "Sign-in and security prompts",
       ["credentialuibroker.exe", "consent.exe", "logonui.exe", "lockapp.exe"]),
    _g("screenshot", "Screenshot overlay", ["screenclippinghost.exe"]),
    _g("openwith", "Open with and file pickers", ["openwith.exe", "pickerhost.exe", "rundll32.exe"]),
    _g("menus", "Menus and tray icons", ["dwm.exe", "systemsettingsbroker.exe"], menus=True),
)
GROUP_KEYS = tuple(g.key for g in GROUPS)


@dataclass(frozen=True)
class Focus:
    """What the platform layer knows about the window that just took focus."""
    exe: str | None
    cls: str = ""
    visible: bool = True
    tool: bool = False
    """WS_EX_TOOLWINDOW: palettes and tray helper windows, never in Alt+Tab or the taskbar."""


@dataclass
class NotTracked:
    """The list as the tracker uses it: built-in groups that are on, plus the user's apps."""
    off: set[str] = field(default_factory=set)
    """Built-in group keys the user took off the list."""
    apps: set[str] = field(default_factory=set)
    """Exes the user chose Do Not Track for."""

    def groups(self) -> list[Group]:
        return [g for g in GROUPS if g.key not in self.off]

    def ignores(self, f: Focus) -> bool:
        exe = f.exe.lower() if f.exe else None
        if not exe:
            return False  # an exe that can't be read is never carried (it stays a visible gap)
        if exe in self.apps:
            return True
        cls = f.cls.lower()
        for g in self.groups():
            if exe in g.exes or (exe, cls) in g.classes:
                return True
            if g.menus and (cls == MENU_CLASS.lower() or f.tool or not f.visible):
                return True
        return False

    def exes(self) -> set[str]:
        """Every exe that is never tracked, for cleaning up past days (which have no window classes)."""
        out = set(self.apps)
        for g in self.groups():
            out |= g.exes
        return out

    @property
    def count(self) -> int:
        return len(self.groups()) + len(self.apps)


# ------------------------------------------------------------------ database


def load(conn: sqlite3.Connection) -> NotTracked:
    nt = NotTracked()
    try:
        rows = list(conn.execute("SELECT key, kind, ignored FROM not_tracked"))
    except sqlite3.OperationalError:  # a read-only report on a database the tracker hasn't upgraded
        return nt
    for key, kind, ignored in rows:
        if kind == "group" and not ignored:
            nt.off.add(key)
        elif kind == "exe" and ignored:
            nt.apps.add(key)
    return nt


def add_app(conn: sqlite3.Connection, exe: str) -> None:
    conn.execute("INSERT INTO not_tracked (key, kind, ignored) VALUES (?, 'exe', 1) "
                 "ON CONFLICT(key) DO UPDATE SET ignored = 1", (exe.lower(),))


def remove(conn: sqlite3.Connection, key: str) -> None:
    """Take a group or an app off the list (the × on its row)."""
    key = key.lower()
    if key in GROUP_KEYS:
        conn.execute("INSERT INTO not_tracked (key, kind, ignored) VALUES (?, 'group', 0) "
                     "ON CONFLICT(key) DO UPDATE SET ignored = 0", (key,))
    else:
        conn.execute("DELETE FROM not_tracked WHERE key = ? AND kind = 'exe'", (key,))


# ------------------------------------------------------------------- cleanup

CLEANUP_KEY = "not_tracked_cleanup"


def clean_past_days(conn: sqlite3.Connection, cap_ms: int, exes: set[str] | None = None) -> tuple[int, int]:
    """Apply the not-tracked rules to spans already stored.

    A not-tracked span that starts exactly where a tracked span ended is handed to that app, up to
    ``cap_ms`` for the whole run of not-tracked spans in a row; the rest is deleted. Only exes can be
    matched here: past days have no window classes, so taskbar and Alt+Tab time saved as File
    Explorer stays as it is. Returns (spans handed over, spans deleted)."""
    exes = load(conn).exes() if exes is None else exes
    if not exes:
        return 0, 0
    rows = list(conn.execute(
        "SELECT id, start_utc, end_utc, exe, via FROM spans WHERE span_type = 'screen' "
        "ORDER BY start_utc, id"))
    handed = deleted = 0
    prev_exe: str | None = None
    prev_via: str | None = None
    chain_end: int | None = None  # where the last tracked or handed-over time ended
    used = 0
    for sid, start, end, exe, via in rows:
        if exe not in exes:
            prev_exe, prev_via, chain_end, used = exe, via, end, 0
            continue
        if prev_exe and chain_end == start and used < cap_ms:
            give = min(end - start, cap_ms - used)
            conn.execute("UPDATE spans SET exe = ?, via = ?, end_utc = ? WHERE id = ?",
                         (prev_exe, prev_via, start + give, sid))
            handed += 1
            used += give
            chain_end = end if give == end - start else None
        else:  # nothing right before it, or the minute is used up
            conn.execute("DELETE FROM spans WHERE id = ?", (sid,))
            deleted += 1
            chain_end = None
    return handed, deleted


def backup_path(db: Path) -> Path:
    return db.with_name(db.stem + ".before-not-tracked.bak")


def run_cleanup(conn: sqlite3.Connection, db: Path | None, cap_ms: int,
                force: bool = False) -> tuple[int, int] | None:
    """The one-time cleanup: backs the database up first, then cleans, once (``force`` runs it again).
    Returns None when it has already run."""
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (CLEANUP_KEY,)).fetchone()
    if row and row[0] == "1" and not force:
        return None
    has_spans = conn.execute("SELECT 1 FROM spans LIMIT 1").fetchone() is not None
    if has_spans and db is not None and db.exists():
        dest = sqlite3.connect(str(backup_path(db)))
        try:
            conn.backup(dest)
        finally:
            dest.close()
    conn.execute("BEGIN")
    try:
        result = clean_past_days(conn, cap_ms)
        conn.execute("INSERT INTO meta (key, value) VALUES (?, '1') "
                     "ON CONFLICT(key) DO UPDATE SET value = '1'", (CLEANUP_KEY,))
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return result


__all__ = ["GROUPS", "Focus", "Group", "NotTracked", "add_app", "clean_past_days", "load", "remove",
           "run_cleanup"]
