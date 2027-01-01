"""The Screen Time window's contents: layout, painting, mouse and keyboard, animation.

No Windows calls here. ``window.py`` hosts this in a real Win32 window and feeds it messages;
tests host it with a fake and paint it with Pillow. Everything is in logical (96 dpi) pixels on
a fixed 380 x 496 client area.

Painting records hit areas as it goes, so input is matched against exactly what was drawn.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Protocol

from . import __version__
from . import iconimage as ii
from . import updates as upd
from .appnames import MAX_NAME
from .debuglog import META_KEY as DEBUG_META
from .debuglog import SINCE_KEY as DEBUG_SINCE_META
from .gfx import Canvas, Font
from .ui_logic import (
    THEMES,
    Anim,
    SweepDetector,
    TextField,
    Theme,
    day_label,
    decipher,
    ease_in_out,
    ease_out,
    lerp,
    mix,
    nice_hours,
    scramble,
    week_label,
)
from .uidata import (
    HOUR_MS,
    IDLE_NAME,
    PALETTE,
    AppIcon,
    AppRow,
    Category,
    EditError,
    UiData,
    format_app_time,
    format_minutes,
    normalise_hex,
    week_start,
)
from .uidata import View as Snapshot
from .winsize import SizeInfo

CW, CH = 380, 496
PAD = 8
RIGHT = CW - PAD
FOOT_H = 24
FOOT_Y = CH - FOOT_H

F_UI = Font(11)
F_SMALL = Font(10)
F_MORE = Font(10.5)
F_HEAD = Font(9.5, spacing=0.6)
F_BIG = Font(28)
F_MONO = Font(10, mono=True)

CHART_X = 36
CHART_W = RIGHT - CHART_X
CHART_TOP = 104
CHART_H = 62
CHART_BASE = CHART_TOP + CHART_H
TAG_H1 = 18
TAG_H2 = 30
"""Height of the bar hover tag: one line, or two with the bar's idle time under it."""
APP_ROW = 17

HOVER_MS = 500
HINT_IN_MS, HINT_HOLD_MS = 180, 2500
HINT_GAP_MS = 10_000
"""After a hint goes, the next one waits at least this long (CJ: 5 to 10 s)."""
HINT_FIRST_MS = 5_000
"""The first hint waits this long after the window opens."""
HINT_MAX = 3
DISCO_MS = 3000
DISCO_FRAME_MS = 130
HINT_TEXT = "Right-click to edit app"
CHECK_REUSE_MS = 10_000
"""Check now presses this soon after the last one reuse its answer instead of asking GitHub again."""
EGG_PRESSES, EGG_WINDOW_MS = 3, 5_000
"""Pressing Check now this many times within this long plays the Check now easter egg."""
EGG_IN_MS, EGG_HOLD_MS = HINT_IN_MS, 3_500
EGG_TEXT = "Kalikkatheda Polayadi Mone"
DEV_PASSWORD = "devmode"
"""Typed as the first characters after Settings opens, it shows Developer settings (CJ, Dec 23).
Capitals count the same; only typed characters count. Change it here only."""
DEV_LABEL = "Developer settings"
DEV_DECODE_MS = 700
"""The Developer settings row "decodes" in: random characters settle into the words (CJ, Jan 1)."""
DECODE_GLYPHS = "#%&*@$?!<>/=+0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"
DEBUG_LOG_NAME = "screentime-debug.log"
SETTINGS_FOOT_H = 30
INSTALLED_FOR_MS = 24 * 3600_000
"""How long Settings says "Installed 12m ago" after an update, before "Checked …" again."""
MIN_APP_MS = 2 * 60_000
PANEL_MS = 250
"""How long the All apps list takes to slide up over Categories (and back down)."""
LIST_MS = 250
"""How long the All apps list takes to change when a bar is hovered."""
PANEL_TOP = 182
"""Where the All apps list stops: just under the chart, so its heading sits where CATEGORIES is."""
"""Apps with less time than this in the day or week shown are left out of the app lists (CJ, Dec 16)."""


class Host(Protocol):
    """What the view needs from the window that holds it."""

    def now_ms(self) -> int: ...
    def invalidate(self) -> None: ...
    def tracker_running(self) -> bool: ...
    def toggle_pause(self) -> None: ...
    def autostart_enabled(self) -> bool: ...
    def set_autostart(self, on: bool) -> None: ...
    def db_path(self) -> str: ...
    def theme_changed(self, theme: Theme) -> None: ...
    def set_cursor(self, name: str) -> None: ...
    def update_state(self) -> upd.UpdateState: ...
    def update_request(self, what: str) -> None:
        """Ask the tracker to ``check``, ``install`` or ``cancel``, or say ``settings`` changed."""
    def can_install(self) -> bool: ...
    def open_url(self, url: str) -> None: ...
    def open_data_folder(self) -> None:
        """Show the folder that holds the database in File Explorer."""
    def window_size(self) -> SizeInfo: ...
    def set_window_size(self, action: str) -> None:
        """``bigger``, ``smaller`` or ``auto`` (see :mod:`screentime.winsize`)."""
    def icons_changed(self, exe: str) -> None:
        """A custom icon was set or removed: forget cached icons for ``exe``."""
    def not_tracked_changed(self) -> None:
        """The Not tracked list changed: tell the tracker to reload it."""
    def debug_log(self, what: str) -> None:
        """Developer settings: ``on``, ``off`` or ``clear`` the tracker's debug log."""
    def debug_log_size(self) -> int | None:
        """Size of the debug log in bytes, or None while there is no log file."""
    def open_debug_log(self) -> None:
        """Open the debug log in the default text editor."""
    def show_debug_folder(self) -> None:
        """Open the folder with the debug logs in File Explorer, the current log selected."""


@dataclass
class AppMenu:
    exe: str
    current: str | None
    name: str = ""
    """The app's name as shown now; typing replaces it."""
    x: float = 0
    y: float = 0
    w: float = 170
    h: float = 0
    name_field: TextField = field(default_factory=lambda: TextField(max_len=MAX_NAME))
    focus: bool = False
    ignored: bool = False
    """The app is on the Not tracked list (Do Not Track shows a tick)."""


@dataclass
class CatMenu:
    name: str | None
    """The category being edited, or None while creating one."""
    exe: str | None = None
    """New category only: the app that moves into it."""
    color: str | None = None
    x: float = 0
    y: float = 0
    w: float = 206
    h: float = 0
    name_field: TextField = field(default_factory=lambda: TextField(max_len=24))
    hex_field: TextField = field(default_factory=lambda: TextField(max_len=7))
    focus: str | None = None
    """``"name"``, ``"hex"`` or None."""
    name_error: str = ""
    hex_error: str = ""
    confirm: bool = False
    deletable: bool = True


COMPACT_W, COMPACT_H = 220, 176
FULL_W, FULL_H = 300, 236
GROW_MS = 260
PICK = 150
"""Side of the image area in the icon panel."""


@dataclass
class IconPanel:
    """The panel for an app's custom icon. Small ("Drop an image") until an image arrives, then it
    grows, top-left corner fixed, into the full panel: crop, style, preview, rounded corners."""

    exe: str
    name: str
    x: float = 0
    y: float = 0
    source: ii.Rgba | None = None
    crop: ii.Crop | None = None
    style: str = ii.SMOOTH
    rounded: bool = False
    error: str = ""
    over: bool = False
    """An image is being dragged over the window."""
    has_custom: bool = False
    """The app already has a custom icon (offers Reset to original)."""
    grow_t0: float | None = None
    crop_drag: tuple[str, float, float, ii.Crop] | None = None
    """(handle, mouse x, mouse y, crop) when the drag started."""
    geom: tuple[float, float, float] = (0.0, 0.0, 1.0)
    """Where the image was last painted: (x, y, logical px per source px)."""
    _icon: tuple | None = None
    _sized: dict = field(default_factory=dict)

    @property
    def full(self) -> bool:
        return self.source is not None

    def icon(self) -> ii.Rgba:
        """The finished icon (64 px) for the current choices, made again only when they change."""
        key = (id(self.source), self.crop, self.style, self.rounded)
        if self._icon is None or self._icon[0] != key:
            self._icon = (key, ii.make_icon(self.source, self.crop, self.style, self.rounded))
            self._sized = {}
        return self._icon[1]

    def sized(self, px: int) -> ii.Rgba:
        icon = self.icon()
        if px not in self._sized:
            self._sized[px] = ii.at_size(icon, px, self.style)
        return self._sized[px]


@dataclass
class Drag:
    name: str
    y0: float
    grab: float
    y: float
    active: bool = False


def ago(now_ms: int, then_ms: int) -> str:
    mins = max(0, now_ms - then_ms) // 60_000
    if mins < 1:
        return "just now"
    if mins < 60:
        return f"{mins}m ago"
    if mins < 24 * 60:
        return f"{mins // 60}h ago"
    return "on " + datetime.fromtimestamp(then_ms / 1000).strftime("%d %b").lstrip("0")


def megabytes(n: int) -> str:
    return f"{n / 1_000_000:.1f} MB"


def log_size(n: int) -> str:
    """The debug log's size: "0 KB", "340 KB", "1.2 MB"."""
    return megabytes(n) if n >= 1_000_000 else f"{round(n / 1000)} KB"


def long_date(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d %b %Y").lstrip("0")
    except ValueError:
        return ""


def wrap(c: Canvas, text: str, font: Font, width: float) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and c.measure(trial, font) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


@dataclass
class UpdateRow:
    """What the Updates row shows for a given state."""
    title: str
    """Left side: the status (CJ, Dec 16: the version itself only shows in the footer)."""
    buttons: list[tuple[str, str]]
    """(label, action) from right to left; action is a click key."""
    sub: str
    error: bool = False
    progress: tuple[int, int] | None = None


def update_row(state: upd.UpdateState, tracker: bool, can_install: bool, now_ms: int,
               pending: str | None = None) -> UpdateRow:
    status = pending or state.status
    rel = state.release
    check = ("Check now", "upd-check")
    if not tracker:
        return UpdateRow("Can't check", [], "Start Screen Time to check")
    if status == upd.CHECKING:
        return UpdateRow("Checking…", [], "Asking GitHub for the latest release")
    if status == upd.INSTALLING:
        return UpdateRow(f"Installing {rel.version}" if rel else "Installing", [], "Screen Time will restart")
    # "What's new" stays next to the main button until the new version is installed (CJ, Dec 16),
    # and only shows while a newer version is there.
    notes = ("What's new", "upd-notes")
    if status == upd.DOWNLOADING and rel:
        total = state.total or rel.exe_size
        return UpdateRow(f"Downloading {rel.version}", [("Cancel", "upd-cancel"), notes], "",
                         progress=(state.done, total))
    if status == upd.READY and rel:
        return UpdateRow(f"{rel.version} is ready", [("Install now", "upd-install"), notes],
                         "Screen Time will restart")
    if status == upd.AVAILABLE and rel:
        parts = [f"Out {long_date(rel.published)[:-5]}"] if rel.published else []
        if can_install and rel.exe_size:
            parts.append(megabytes(rel.exe_size))
        action = ("Install", "upd-install") if can_install else ("Open on GitHub", "upd-page")
        return UpdateRow(f"{rel.version} is available", [action, notes], " · ".join(parts))
    if status == upd.ERROR:
        retry = "upd-install" if rel and can_install else "upd-check"
        title = f"{rel.version} is available" if rel else "Couldn't check"
        buttons = [("Try again", retry)] + ([notes] if rel else [])
        return UpdateRow(title, buttons, state.error or "Something went wrong", error=True)
    if state.installed_ms and 0 <= now_ms - state.installed_ms < INSTALLED_FOR_MS:
        return UpdateRow("Latest version", [check], f"Installed {ago(now_ms, state.installed_ms)}")
    if state.checked_ms:
        return UpdateRow("Latest version", [check], f"Checked {ago(now_ms, state.checked_ms)}")
    return UpdateRow("Not checked yet", [check], "Last checked: never")


class ScreenTimeView:
    def __init__(self, data: UiData, host: Host, clock=None, today=None, seed: int | None = None) -> None:
        self.data = data
        self.host = host
        self.clock = clock or (lambda: time.monotonic() * 1000)
        self._today_fn = today or date.today
        self.rng = random.Random(seed)
        self.theme = THEMES.get(data.get_setting("ui_theme", "dark") or "dark", THEMES["dark"])

        self.page = "main"
        self.kind = "day"
        self.day = self._today_fn()
        self.monday = week_start(self.day)
        self.snap: Snapshot | None = None
        self.cats: list[Category] = []
        self.paused = False
        self.idle = False
        self.updated_at: datetime | None = None

        self.hover: tuple | None = None
        self.mouse: tuple[float, float] | None = None
        self.bar: int | None = None
        self.filter: str | None = None
        self.expanded = False
        self.scroll = 0
        self.menu: AppMenu | CatMenu | IconPanel | None = None
        self.drop_row: str | None = None
        """The app row an image is being dragged over."""
        self.drag: Drag | None = None
        self._pending_pause: bool | None = None

        self._hits: list[tuple[tuple, tuple[float, float, float, float]]] = []
        self._bar_anim = Anim(HOVER_MS)
        self._cat_anim = Anim(HOVER_MS)
        self._seg_anim = Anim(160)
        self._seg_from = 0.0
        self._lines_now: dict[str, float] = {}
        self._lines_from: dict[str, float] = {}
        self._cat_seed = 0
        self._hint_t0: float | None = None
        self._hint_count = 0
        self._hint_end: float | None = self.clock() - HINT_GAP_MS + HINT_FIRST_MS
        self._hint_app: str | None = None
        self._sweep = SweepDetector()
        self._disco_t0: float | None = None
        self._disco_seed = self.rng.randrange(1 << 30)
        self.rows_fit = 6
        self.all_apps = False
        """The All apps list is up over Categories and Most used."""
        self.all_scroll = 0
        self.all_fit = 10
        self._panel_anim = Anim(PANEL_MS)
        self._panel_closing = False
        self._apps_hy = float(FOOT_Y - 40)
        """Where the MOST USED heading was last painted: the All apps list rises from there."""
        self._list_anim = Anim(LIST_MS)
        self._list_key: int | None = None
        self._list_from: list[tuple[AppRow, int]] = []
        self._list_shown: list[tuple[AppRow, int]] = []
        self.update = host.update_state()
        self._upd_pending: tuple[str, float] | None = None
        """A status shown at once after a click, until the tracker's answer arrives."""
        self._last_check: float | None = None
        self._check_presses: list[float] = []
        self._egg_t0: float | None = None
        self._egg_played = False
        """The Check now easter egg plays once per window opening."""
        self._hints_shown: set[str] = set()
        """Easter-egg hints the user revealed on the notes pages."""
        self.dev_unlocked = False
        """The password was typed: Developer settings shows until the window closes."""
        self._pw_typed = 0
        self._pw_dead = False
        self._dev_t0: float | None = None

    # ================================================================= data

    @property
    def today(self) -> date:
        return self._today_fn()

    def reload(self) -> None:
        today = self.today
        now = self.host.now_ms()
        if self.day > today:
            self.day = today
        if self.kind == "day":
            self.snap = self.data.day_view(self.day, now, today)
        else:
            self.snap = self.data.week_view(self.monday, now, today)
        self.cats = self.data.categories()
        if self.filter and self.filter not in {c.name for c in self.cats}:
            self.filter = None
        self.paused = self.data.paused
        self._pending_pause = None
        self.updated_at = datetime.now()
        self.host.invalidate()

    def day_changed(self, old_today: date) -> None:
        """Called after midnight: a window that was showing today moves on to the new today."""
        if self.day == old_today:
            self.day = self.today
        if self.monday == week_start(old_today):
            self.monday = week_start(self.today)

    def colors(self) -> dict[str, str]:
        c = {cat.name: self.theme.cat(cat.color) for cat in self.cats}
        c[IDLE_NAME] = self.theme.idle
        return c

    def update_changed(self, state: upd.UpdateState) -> None:
        """The window saw update.json change."""
        self.update = state
        self._upd_pending = None
        self.host.invalidate()

    def update_dot(self) -> bool:
        return self.update.status in (upd.AVAILABLE, upd.DOWNLOADING, upd.READY)

    def _pending_status(self) -> str | None:
        if self._upd_pending and self.clock() - self._upd_pending[1] < 5000:
            return self._upd_pending[0]
        return None

    def set_idle(self, idle: bool) -> None:
        if idle != self.idle:
            self.idle = idle
            self.host.invalidate()

    def status(self) -> tuple[str, str]:
        """(square colour, footer text)."""
        t = self.theme
        stamp = self.updated_at.strftime("%H:%M") if self.updated_at else "--:--"
        paused = self.paused if self._pending_pause is None else self._pending_pause
        if not self.host.tracker_running():
            return t.t3, "Tracker not running"
        if paused:
            return t.t3, "Paused"
        if self.idle:
            return t.yellow, f"Idle · paused at {stamp}"
        return t.green, f"Updated {stamp}"

    # ============================================================ animation

    def animating(self) -> bool:
        now = self.clock()
        return (self._bar_anim.running(now) or self._cat_anim.running(now) or self._seg_anim.running(now)
                or self._hint_t0 is not None or self._disco_t0 is not None or self._egg_t0 is not None
                or (isinstance(self.menu, IconPanel) and self.menu.grow_t0 is not None)
                or self._panel_anim.running(now) or self._list_anim.running(now)
                or self._dev_t0 is not None)

    def tick(self) -> bool:
        """Advance time-based effects; returns whether another frame is needed."""
        now = self.clock()
        if self._hint_t0 is not None and now - self._hint_t0 > 2 * HINT_IN_MS + HINT_HOLD_MS:
            self._hint_t0 = None
            self._hint_end = now
        if self._disco_t0 is not None and now - self._disco_t0 > DISCO_MS:
            self._disco_t0 = None
            self._start_cat_anim()
        if self._egg_t0 is not None and now - self._egg_t0 > 2 * EGG_IN_MS + EGG_HOLD_MS:
            self._egg_t0 = None
        if self._dev_t0 is not None and now - self._dev_t0 > DEV_DECODE_MS:
            self._dev_t0 = None
        hint_el = now - self._hint_t0 if self._hint_t0 is not None else -1
        holding = (HINT_IN_MS + 20 < hint_el < HINT_IN_MS + HINT_HOLD_MS
                   and not (self._bar_anim.running(now) or self._cat_anim.running(now)
                            or self._seg_anim.running(now) or self._disco_t0 is not None))
        if not holding:  # nothing moves while the hint just sits there, so skip those repaints
            self.host.invalidate()
        return self.animating()

    def _start_cat_anim(self) -> None:
        self._lines_from = dict(self._lines_now)
        self._cat_seed = self.rng.randrange(1 << 30)
        self._cat_anim.start(self.clock())

    def disco(self) -> bool:
        return self._disco_t0 is not None

    # ================================================================ paint

    def _hit(self, key: tuple, x: float, y: float, w: float, h: float) -> None:
        self._hits.append((key, (x, y, w, h)))

    def hit_test(self, x: float, y: float) -> tuple | None:
        for key, (hx, hy, hw, hh) in reversed(self._hits):
            if hx <= x < hx + hw and hy <= y < hy + hh:
                return key
        return None

    def paint(self, c: Canvas) -> None:
        self._hits = []
        t = self.theme
        c.rect(0, 0, CW, CH, t.bg)
        if self.snap is None:
            self.reload()
        if self.page == "settings":
            self._paint_settings(c)
            return
        if self.page == "dev":
            self._paint_dev(c)
            return
        if self.page in ("whatsnew", "notes"):
            self._paint_whats_new(c)
            return
        if self.page == "nottracked":
            self._paint_not_tracked(c)
            return
        self._paint_header(c)
        self._paint_chart(c)
        y = self._paint_categories(c)
        self._paint_apps(c, y)
        if self.all_apps or self._panel_closing:
            self._paint_all_apps(c)
        self._paint_footer(c)
        if self.menu is not None:
            self._hit(("menu-outside",), 0, 0, CW, CH)
            if isinstance(self.menu, AppMenu):
                self._paint_app_menu(c, self.menu)
            elif isinstance(self.menu, IconPanel):
                self._paint_icon_panel(c, self.menu)
            else:
                self._paint_cat_menu(c, self.menu)

    def _button(self, c: Canvas, key: tuple, x, y, w, h, radius=6.0) -> None:
        """A plain control: its outline shows only while the mouse is over it."""
        self._hit(key, x, y, w, h)
        if self.hover == key and self.menu is None and self.drag is None:
            c.frame(x, y, w, h, self.theme.hover, radius=radius)

    # ---------------------------------------------------------------- header

    def _paint_header(self, c: Canvas) -> None:
        t = self.theme
        snap = self.snap
        # Day | Week segmented control; the selected pill slides.
        c.rect(PAD, 8, CW - 2 * PAD, 20, t.seg, radius=8)
        half = (CW - 2 * PAD - 2) / 2
        target = 0.0 if self.kind == "day" else 1.0
        pos = lerp(self._seg_from, target, ease_out(self._seg_anim.progress(self.clock())))
        c.rect(PAD + 1 + pos * half, 9, half, 18, t.seg_on, radius=7)
        for i, (label, kind) in enumerate((("Day", "day"), ("Week", "week"))):
            key = ("seg", kind)
            self._hit(key, PAD + 1 + i * half, 8, half, 20)
            on = kind == self.kind
            color = t.seg_on_text if on else (t.t1 if self.hover == key else t.t2)
            c.text(PAD + 1 + i * half, 8, half, 20, label, F_UI, color, "c")

        # ◀ label ▶
        ny = 31
        for key, x, enabled, left in ((("prev",), PAD, snap.has_prev, True),
                                      (("next",), RIGHT - 24, snap.has_next, False)):
            if enabled:
                self._button(c, key, x, ny, 24, 18)
            color = t.acc if enabled else t.disabled
            cx, cy = x + 12, ny + 9
            pts = ([(cx - 4, cy), (cx + 3, cy - 4.5), (cx + 3, cy + 4.5)] if left
                   else [(cx + 4, cy), (cx - 3, cy - 4.5), (cx - 3, cy + 4.5)])
            c.polygon(pts, color)
        label = day_label(self.day, self.today) if self.kind == "day" else week_label(self.monday, self.today)
        c.text(PAD + 28, ny, CW - 2 * PAD - 56, 18, label, F_UI, t.t1, "c")

        # Total and how it compares.
        c.text(PAD - 1, 50, 300, 30, format_minutes(snap.total_ms), F_BIG, t.t1)
        arrow, text = self.compare_text()
        x = PAD
        if arrow:
            ax, ay = x + 3, 87
            if arrow == "down":
                c.line(ax, ay - 4, ax, ay + 3.5, t.t3, 1.1)
                c.polyline([(ax - 2.6, ay + 1), (ax, ay + 3.8), (ax + 2.6, ay + 1)], t.t3, 1.1)
            else:
                c.line(ax, ay - 3.5, ax, ay + 4, t.t3, 1.1)
                c.polyline([(ax - 2.6, ay - 1), (ax, ay - 3.8), (ax + 2.6, ay - 1)], t.t3, 1.1)
            x += 10
        c.text(x, 80, RIGHT - x, 14, text, F_SMALL, t.t3)

    def compare_text(self) -> tuple[str | None, str]:
        s = self.snap
        if s.kind == "day":
            if s.average_ms is None:
                return None, "First week · averages start after 7 days"
            avg = format_minutes(s.average_ms)
            if s.compare_pct == 0:
                return None, f"Same as your daily average ({avg})"
            arrow = "down" if s.compare_pct < 0 else "up"
            return arrow, f"{abs(s.compare_pct)}% from your daily average ({avg})"
        per_day = format_minutes(s.per_day_ms or 0)
        if s.compare_pct is None:
            return None, f"{per_day} a day · no data for the week before"
        if s.compare_pct == 0:
            return None, f"Same as last week ({per_day} a day)"
        arrow = "down" if s.compare_pct < 0 else "up"
        return arrow, f"{abs(s.compare_pct)}% from last week ({per_day} a day)"

    # ----------------------------------------------------------------- chart

    def _chart_scale(self) -> tuple[int, list[str]]:
        s = self.snap
        if s.kind == "day":
            return HOUR_MS, ["60m", "30m"]
        tallest = max([b.active_ms + b.idle_ms for b in s.buckets] + [s.average_ms or 0, 1])
        top = nice_hours(tallest)
        return top * HOUR_MS, [f"{top}h", f"{top // 2}h"]

    def bar_rects(self) -> list[tuple[float, float]]:
        """(x, width) of each bar."""
        n = len(self.snap.buckets)
        if n == 24:
            gap = 2.0
            w = (CHART_W - gap * (n - 1)) / n
            return [(CHART_X + i * (w + gap), w) for i in range(n)]
        slot = CHART_W / n
        return [(CHART_X + i * slot + 8, slot - 16) for i in range(n)]

    def _paint_chart(self, c: Canvas) -> None:
        t = self.theme
        s = self.snap
        scale, labels = self._chart_scale()
        for frac, label in ((1.0, labels[0]), (0.5, labels[1])):
            y = CHART_BASE - CHART_H * frac
            c.line(CHART_X, y, RIGHT, y, t.line, 1, dash=(3, 3))
            c.text(PAD - 2, y - 7, 24, 14, label, F_SMALL, t.t3, "r")
        c.line(CHART_X, CHART_BASE + 0.5, RIGHT, CHART_BASE + 0.5, t.line, 1)

        now = self.clock()
        colors = self.colors()
        order = [cat.name for cat in self.cats]
        disco = self._disco_t0 is not None
        frame = int((now - self._disco_t0) / DISCO_FRAME_MS) if disco else 0
        palette = list(colors.values())[:-1] or [t.bar]
        fill = ease_out(self._bar_anim.progress(now))

        rects = self.bar_rects()
        for i, (b, (x, w)) in enumerate(zip(s.buckets, rects, strict=True)):
            slot_w = CHART_W / len(rects)
            self._hit(("bar", i), CHART_X + i * slot_w, CHART_TOP - 6, slot_w, CHART_H + 6)
            active, idle = b.active_ms, b.idle_ms
            if disco:
                r = random.Random(self._disco_seed + frame * 97 + i)
                if active + idle == 0 and r.random() < 0.6:
                    continue
                h_act = CHART_H * r.uniform(0.15, 0.95)
                c.rect(x, CHART_BASE - h_act, w, h_act, r.choice(palette), radius=2, top_only=True)
                continue
            if active + idle == 0:
                continue
            h_act = min(CHART_H, active / scale * CHART_H)
            h_idle = min(CHART_H - h_act, idle / scale * CHART_H)
            top = CHART_BASE - h_act - h_idle
            if h_idle > 0:
                c.rect(x, top, w, h_idle, t.idle, radius=2, top_only=True)
            if h_act > 0:
                c.rect(x, CHART_BASE - h_act, w, h_act, t.bar, radius=0 if h_idle > 0 else 2, top_only=True)
            if i == self.bar and h_act > 0:
                # Glass fill: category colours rise from the bottom.
                limit = h_act * fill
                y = CHART_BASE
                for name in order:
                    ms = b.by_category.get(name, 0)
                    if not ms or limit <= 0:
                        continue
                    seg = min(limit, ms / max(active, 1) * h_act)
                    flat = h_idle > 0 or seg < limit or y - seg > top + 0.5
                    c.rect(x, y - seg, w, seg, colors.get(name, t.bar),
                           radius=0 if flat else 2, top_only=True)
                    y -= seg
                    limit -= seg

        if s.kind == "week":
            avg = s.average_ms or s.per_day_ms
            if avg:
                y = CHART_BASE - min(CHART_H, avg / scale * CHART_H)
                c.line(CHART_X, y, RIGHT, y, t.acc, 1, dash=(4, 3), alpha=0.7)

        # X labels.
        if s.kind == "day":
            for k, label in enumerate(("00", "06", "12", "18", "24")):
                x = CHART_X + k * CHART_W / 4
                align = "l" if k == 0 else "r" if k == 4 else "c"
                bx = x if k == 0 else x - 30 if k == 4 else x - 15
                c.text(bx, CHART_BASE + 2, 30, 14, label, F_SMALL, t.t3, align)
        else:
            slot = CHART_W / 7
            for i, b in enumerate(s.buckets):
                color = t.t1 if i == self.bar else t.t3
                c.text(CHART_X + i * slot, CHART_BASE + 2, slot, 14, f"{b.start:%a}", F_SMALL, color, "c")

        if self.bar is not None and not disco:
            self._paint_tag(c, self.bar, scale)

    def _paint_tag(self, c: Canvas, i: int, scale: int) -> None:
        """Hovered bar's tag: "11:00 · 24m" (Week: "Mon 14 Dec · 9h 0m"), its idle greyed under it."""
        t = self.theme
        b = self.snap.buckets[i]
        label = f"{self._bar_when(i)} · {format_minutes(b.active_ms)}"
        idle = f"{format_minutes(b.idle_ms)} idle" if b.idle_ms >= 30_000 else ""
        w = max(c.measure(label, F_SMALL), c.measure(idle, F_SMALL) if idle else 0) + 16
        h = TAG_H2 if idle else TAG_H1
        x, bw = self.bar_rects()[i]
        bar_top = CHART_BASE - min(CHART_H, (b.active_ms + b.idle_ms) / scale * CHART_H)
        tx = x + bw + 4
        if tx + w > RIGHT + 4:
            tx = x - 4 - w
        ty = min(max(bar_top - 2, CHART_TOP - 12), CHART_BASE - h)
        c.rect(tx + 0.5, ty + 1.5, w, h, "#000000", alpha=t.shadow * 0.5, radius=6)
        c.rect(tx, ty, w, h, t.pop, radius=6)
        c.text(tx + 8, ty + 2, w - 16, 14, label, F_SMALL, t.t1)
        if idle:
            c.text(tx + 8, ty + 14, w - 16, 14, idle, F_SMALL, t.t3)

    # ------------------------------------------------------------ categories

    def category_values(self) -> tuple[dict[str, int], int, int]:
        """(time per category, idle time, full length of a line) for what is shown now."""
        s = self.snap
        if self.bar is not None:
            b = s.buckets[self.bar]
            if s.kind == "day":
                return b.by_category, b.idle_ms, HOUR_MS
            values = b.by_category
            scale = s.average_ms or max(list(values.values()) + [b.idle_ms, 1])
            return values, b.idle_ms, scale
        scale = s.scale_ms or max(list(s.by_category.values()) + [1])
        return s.by_category, s.idle_ms, scale

    def category_rows(self) -> list[str]:
        names = [c.name for c in self.cats]
        if self.drag and self.drag.active:
            names.remove(self.drag.name)
            names.insert(self.drag_target(), self.drag.name)
        return names + [IDLE_NAME]

    def _row_h(self) -> float:
        return 20 if len(self.cats) + 1 <= 8 else 17

    CAT_TOP = 198

    def drag_target(self) -> int:
        n = len(self.cats)
        idx = round((self.drag.y - self.drag.grab - self.CAT_TOP) / self._row_h())
        return max(0, min(n - 1, idx))

    def _paint_categories(self, c: Canvas) -> float:
        t = self.theme
        c.text(PAD, 184, 200, 12, "CATEGORIES", F_HEAD, t.t3)
        values, idle_ms, scale = self.category_values()
        colors = self.colors()
        now = self.clock()
        p = self._cat_anim.progress(now)
        e = ease_out(p)
        disco = self._disco_t0 is not None
        frame = int((now - self._disco_t0) / DISCO_FRAME_MS) if disco else 0
        rh = self._row_h()
        y = self.CAT_TOP
        menu_cat = self.menu.name if isinstance(self.menu, CatMenu) else None
        floating = None
        for name in self.category_rows():
            ms = idle_ms if name == IDLE_NAME else values.get(name, 0)
            target = min(1.0, ms / scale) if scale else 0.0
            frac = lerp(self._lines_from.get(name, target), target, e) if p < 1 else target
            self._lines_now[name] = frac
            text = format_minutes(ms)
            if disco:
                r = random.Random(self._disco_seed + frame * 31 + hash(name) % 1000)
                frac = r.random()
                text = scramble(text, self._disco_seed + frame * 7 + len(name))
            elif p < 1:
                text = decipher(text, p, self._cat_seed + len(name))
            if self.drag and self.drag.active and name == self.drag.name:
                c.frame(PAD - 4, y - 1, CW - 2 * PAD + 8, rh, t.hover, radius=6)
                floating = (name, frac, text)
            else:
                highlight = name == menu_cat or (name == self.filter and self.menu is None)
                self._cat_row(c, name, y, rh, frac, text, colors, highlight)
            if name != IDLE_NAME:
                self._hit(("cat", name), 0, y - 1, CW, rh)
            y += rh
        if floating:
            fy = self.drag.y - self.drag.grab
            c.rect(PAD - 6 + 2, fy + 3, CW - 2 * PAD + 12, rh, "#000000", alpha=t.shadow * 0.6, radius=6)
            c.rect(PAD - 6, fy - 1, CW - 2 * PAD + 12, rh, t.pop, radius=6)
            self._cat_row(c, floating[0], fy, rh, floating[1], floating[2], colors, False)
        return y

    def _cat_row(self, c, name, y, rh, frac, text, colors, highlight) -> None:
        t = self.theme
        if highlight:
            c.rect(PAD - 4, y - 1, CW - 2 * PAD + 8, rh, t.off, radius=6)
        dim = name in (IDLE_NAME,) or any(cat.is_other and cat.name == name for cat in self.cats)
        color = colors.get(name, t.bar)
        tc = t.t3 if dim else t.t1
        c.rect(PAD, y + 2.5, 8, 8, color, radius=2)
        c.text(PAD + 12, y - 1, 240, 15, name, F_UI, tc)
        c.text(RIGHT - 90, y - 1, 90, 15, text, F_UI, tc, "r")
        track = t.off if not highlight else t.bg
        c.rect(PAD + 12, y + 13, RIGHT - PAD - 12, 3, track, radius=1.5)
        if frac > 0:
            c.rect(PAD + 12, y + 13, max(3.0, (RIGHT - PAD - 12) * frac), 3, color, radius=1.5)

    # ------------------------------------------------------------- most used

    def visible_apps(self):
        apps = [a for a in self.snap.apps if a.ms >= MIN_APP_MS]
        if self.filter:
            apps = [a for a in apps if a.category == self.filter]
        return apps

    def hidden_apps(self) -> int:
        """How many apps of this day or week the lists leave out for being under MIN_APP_MS."""
        return sum(1 for a in self.snap.apps if a.ms < MIN_APP_MS)

    def _list_items(self) -> int:
        """Rows of MOST USED: its apps, plus the "+N apps · View all" row when some are left out."""
        extra = 1 if (self.hidden_apps() and not self.filter) else 0
        return len(self.visible_apps()) + extra

    def _paint_apps(self, c: Canvas, y: float) -> None:
        t = self.theme
        hy = y + 2
        self._apps_hy = hy
        heading = "MOST USED" if not self.filter else f"MOST USED · {self.filter.upper()}"
        c.text(PAD, hy, 280, 12, heading, F_HEAD, t.t3)
        apps = self.visible_apps()
        hidden = self.hidden_apps() if not self.filter else 0
        items = len(apps) + (1 if hidden else 0)
        top = hy + 15
        bottom = FOOT_Y - 2
        self.rows_fit = max(1, int((bottom - top) // APP_ROW))
        more = items > self.rows_fit
        if more or self.expanded:
            label = "Show less" if self.expanded else "Show more"
            w = c.measure(label, F_MORE) + 12
            self._button(c, ("more",), RIGHT - w + 6, hy - 3, w, 17)
            c.text(RIGHT - w + 6, hy - 3, w, 17, label, F_MORE, t.acc, "c")
        if not items:
            text = "No apps yet" if not self.filter else f"No apps in {self.filter} here"
            c.text(PAD, top, 300, APP_ROW, text, F_UI, t.t3)
            return
        if not self.expanded:
            self.scroll = 0
        self.scroll = max(0, min(self.scroll, max(0, items - self.rows_fit)))
        end = self.scroll + self.rows_fit + (1 if self.expanded else 0)
        menu_exe = self.menu.exe if isinstance(self.menu, (AppMenu, IconPanel)) else None
        c.push_clip(0, top, CW, self.rows_fit * APP_ROW)
        for k, idx in enumerate(range(self.scroll, min(end, items))):
            ry = top + k * APP_ROW
            visible = ry < top + self.rows_fit * APP_ROW
            if idx < len(apps):
                app = apps[idx]
                if visible:
                    self._hit(("app", app.exe), 0, ry, CW - 6, APP_ROW)
                self._app_row(c, app, app.ms, ry, menu_exe)
            else:
                self._view_all_row(c, ry, hidden, visible)
        c.pop_clip()
        if self.expanded and items > self.rows_fit:
            track_h = self.rows_fit * APP_ROW
            thumb = max(12, track_h * self.rows_fit / items)
            span = items - self.rows_fit
            ty = top + (track_h - thumb) * (self.scroll / span if span else 0)
            c.rect(CW - 4, ty, 2, thumb, t.t3, alpha=0.6, radius=1)

    def _app_row(self, c: Canvas, app: AppRow, ms: int, ry: float, menu_exe: str | None,
                 live: bool = True) -> None:
        """One app: colour strip, icon, name, Uncategorised tag, time. ``live`` rows show hover."""
        t = self.theme
        key = ("app", app.exe)
        hl = live and ((self.hover == key and self.menu is None and self.drag is None) or app.exe == menu_exe)
        if hl:
            c.rect(PAD - 4, ry, CW - 2 * PAD + 8, APP_ROW, t.off, radius=6)
        if live and app.exe == self.drop_row:
            c.frame(PAD - 4, ry, CW - 2 * PAD + 8, APP_ROW, t.acc, radius=6, width=1.5)
        dim = app.uncategorised or app.category not in {cat.name for cat in self.cats}
        if not dim:
            c.rect(PAD - 2 if hl else PAD - 6, ry + 4, 3, APP_ROW - 8, self.colors().get(app.category, t.bar),
                   radius=1.5)
        if not c.icon(app.exe, PAD + 1, ry + 0.5, 16):
            c.rect(PAD + 1, ry + 0.5, 16, 16, t.off, radius=3)
            c.frame(PAD + 4.5, ry + 4, 9, 9, t.t3, radius=1, width=1)
        tc = t.t3 if dim else t.t1
        time_w = 60
        label_w = 0
        if dim:
            label_w = c.measure("Uncategorised", F_SMALL) + 14
            c.text(RIGHT - time_w - label_w, ry, label_w, APP_ROW, "Uncategorised", F_SMALL, t.t3, "r")
        name_w = RIGHT - time_w - label_w - (PAD + 22)
        c.text(PAD + 22, ry, name_w, APP_ROW, app.name, F_UI, tc)
        c.text(RIGHT - time_w, ry, time_w, APP_ROW, format_app_time(ms, MIN_APP_MS), F_UI, tc, "r")

    def _view_all_row(self, c: Canvas, ry: float, hidden: int, visible: bool) -> None:
        """The last row of MOST USED: "··· +7 apps" and "View all", which brings up All apps."""
        t = self.theme
        key = ("all-open",)
        if visible:
            self._hit(key, 0, ry, CW - 6, APP_ROW)
        for i in range(3):
            c.circle(PAD + 6 + i * 4.5, ry + 9, 1.2, t.t3)
        c.text(PAD + 22, ry, 200, APP_ROW, f"+{hidden} apps", F_UI, t.t3)
        label = "View all"
        w = c.measure(label, F_UI)
        if self.hover == key and self.menu is None:
            c.frame(RIGHT - w - 6, ry + 1, w + 12, APP_ROW - 2, t.hover, radius=6)
        c.text(RIGHT - 60, ry, 60, APP_ROW, label, F_UI, t.acc, "r")

    # ------------------------------------------------------------- all apps

    def all_rows(self) -> list[tuple[AppRow, int]]:
        """Every app of this day or week with its time; only the hovered bar's apps while one is."""
        apps = self.snap.apps
        if self.bar is None:
            return [(a, a.ms) for a in apps]
        by_app = self.snap.buckets[self.bar].by_app
        rows = [(a, by_app[a.exe]) for a in apps if by_app.get(a.exe, 0) > 0]
        rows.sort(key=lambda r: (-r[1], r[0].name.lower()))
        return rows

    def _bar_when(self, i: int) -> str:
        b = self.snap.buckets[i]
        return f"{b.start:%H}:00" if self.snap.kind == "day" else f"{b.start:%a} {b.start.day} {b.start:%b}"

    def open_all_apps(self) -> None:
        if self.all_apps:
            return
        self.all_apps = True
        self._panel_closing = False
        self.all_scroll = 0
        self._list_key = self.bar
        self._list_from = self._list_shown = []
        self._panel_anim.start(self.clock())
        self._set_hover(None, None)
        self.host.invalidate()

    def close_all_apps(self) -> None:
        if not self.all_apps:
            return
        self.all_apps = False
        self._panel_closing = True
        self._panel_anim.start(self.clock())
        self._set_hover(None, None)
        self.host.invalidate()

    def _paint_all_apps(self, c: Canvas) -> None:
        """All apps: rises from where MOST USED is to just under the chart, flush, no border."""
        t = self.theme
        now = self.clock()
        p = self._panel_anim.progress(now)
        if self._panel_closing and p >= 1:
            self._panel_closing = False
            return
        e = ease_out(p)
        start = self._apps_hy - 2
        top = lerp(PANEL_TOP, start, e) if self._panel_closing else lerp(start, PANEL_TOP, e)
        bottom = FOOT_Y
        c.rect(0, top, CW, bottom - top, t.bg)
        self._hit(("panel",), 0, top, CW, bottom - top)

        rows = self.all_rows()
        if self.bar != self._list_key:
            self._list_from = self._list_shown or rows
            self._list_key = self.bar
            self._list_anim.start(now)
            self.all_scroll = 0
        self._list_shown = rows

        y = top + 2
        if self.bar is None:
            heading = f"ALL APPS · {len(rows)}"
        else:
            heading = f"ALL APPS · {self._bar_when(self.bar).upper()} · {len(rows)}"
        c.text(PAD, y, 280, 12, heading, F_HEAD, t.t3)
        self._button(c, ("all-close",), RIGHT - 18, y - 4, 20, 18)
        c.polyline([(RIGHT - 12, y + 3), (RIGHT - 8, y + 7), (RIGHT - 4, y + 3)], t.acc, 1.4)

        y0 = y + 15
        self.all_fit = fit = max(1, int((bottom - 2 - y0) // APP_ROW))
        self.all_scroll = max(0, min(self.all_scroll, max(0, len(rows) - fit)))
        menu_exe = self.menu.exe if isinstance(self.menu, (AppMenu, IconPanel)) else None
        k = self._list_anim.progress(now)
        c.push_clip(0, y0, CW, bottom - 2 - y0)
        if k >= 1:
            for i, (app, ms) in enumerate(rows[self.all_scroll: self.all_scroll + fit + 1]):
                ry = y0 + i * APP_ROW
                if i < fit and p >= 1 and not self._panel_closing:
                    self._hit(("app", app.exe), 0, ry, CW - 6, APP_ROW)
                self._app_row(c, app, ms, ry, menu_exe)
        else:
            self._paint_list_change(c, self._list_from, rows, ease_in_out(k), y0)
        c.pop_clip()
        if not rows:
            c.text(PAD, y0, 300, APP_ROW, "No apps here", F_UI, t.t3)
        if len(rows) > fit and k >= 1:
            track = fit * APP_ROW
            thumb = max(12, track * fit / len(rows))
            span = len(rows) - fit
            ty = y0 + (track - thumb) * (self.all_scroll / span if span else 0)
            c.rect(CW - 4, ty, 2, thumb, t.t3, alpha=0.6, radius=1)

    def _paint_list_change(self, c: Canvas, old: list[tuple[AppRow, int]], new: list[tuple[AppRow, int]],
                           e: float, y0: float) -> None:
        """Apps that go fade out where they were; apps that stay slide to their new place (their time
        switches halfway); apps that come fade in at theirs."""
        t = self.theme
        before = {a.exe: (i, ms) for i, (a, ms) in enumerate(old)}
        after = {a.exe: i for i, (a, _) in enumerate(new)}

        def faded(app, ms, ry, fade):
            c.rect(0, ry, CW - 6, APP_ROW, t.bg)
            self._app_row(c, app, ms, ry, None, live=False)
            if fade > 0:
                c.rect(0, ry, CW - 6, APP_ROW, t.bg, alpha=min(1.0, fade))

        for app, ms in old:
            if app.exe not in after:
                faded(app, ms, y0 + before[app.exe][0] * APP_ROW - 4 * e, e)
        for i, (app, ms) in enumerate(new):
            if app.exe not in before:
                faded(app, ms, y0 + i * APP_ROW + 4 * (1 - e), 1 - e)
        for i, (app, ms) in enumerate(new):
            if app.exe in before:
                j, old_ms = before[app.exe]
                faded(app, old_ms if e < 0.5 else ms, lerp(y0 + j * APP_ROW, y0 + i * APP_ROW, e), 0)

    # ---------------------------------------------------------------- footer

    def _paint_footer(self, c: Canvas) -> None:
        t = self.theme
        now = self.clock()
        offset = 0.0
        if self._hint_t0 is not None:
            el = now - self._hint_t0
            if el < HINT_IN_MS:
                offset = ease_out(el / HINT_IN_MS)
            elif el < HINT_IN_MS + HINT_HOLD_MS:
                offset = 1.0
            else:
                offset = 1 - ease_out((el - HINT_IN_MS - HINT_HOLD_MS) / HINT_IN_MS)
        c.push_clip(0, FOOT_Y, CW, FOOT_H)
        y = FOOT_Y - offset * FOOT_H
        square, text = self.status()
        if self._disco_t0 is not None:
            square = PALETTE[int((now - self._disco_t0) / DISCO_FRAME_MS) % len(PALETTE)]
        c.rect(PAD, y + 9, 6, 6, square, radius=2)
        c.text(PAD + 12, y, 220, FOOT_H, text, F_UI, t.t3)
        dot = self.update_dot()
        w = c.measure("Settings", F_UI) + 30 + (8 if dot else 0)
        bx = RIGHT - w + 4
        if offset < 1:
            self._button(c, ("settings",), bx, y + 3, w, 18)
        self._gear(c, bx + 11, y + 12, t.acc)
        c.text(bx + 20, y, w - 20, FOOT_H, "Settings", F_UI, t.acc)
        if dot:  # an update is waiting: a small dot after the label
            c.circle(bx + 20 + c.measure("Settings", F_UI) + 5, y + 12, 2.5, t.red)
        if offset > 0:
            c.text(PAD, y + FOOT_H, CW - 2 * PAD, FOOT_H, HINT_TEXT, F_UI, t.t2)
        c.pop_clip()

    def _gear(self, c: Canvas, cx: float, cy: float, color: str) -> None:
        import math

        pts = []
        for k in range(16):
            a = k * math.pi / 8
            r = 5.2 if k % 2 == 0 else 4.0
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        pts.append(pts[0])
        c.polyline(pts, color, 1.2)
        c.ring(cx, cy, 1.9, color, 1.2)

    # ----------------------------------------------------------------- menus

    def _popup(self, c: Canvas, x, y, w, h) -> None:
        t = self.theme
        c.rect(x + 1, y + 3, w, h, "#000000", alpha=t.shadow * 0.45, radius=9)
        c.rect(x, y, w, h, t.pop, radius=8)
        c.frame(x, y, w, h, t.line, radius=8)

    def _place(self, menu, x: float, y: float) -> None:
        menu.x = max(4, min(x + 2, CW - 4 - menu.w))
        menu.y = max(4, min(y + 2, CH - 4 - menu.h))

    def _app_menu_height(self) -> float:
        return 4 + 20 + 7 + 18 * len(self.cats) + 7 + 18 + 7 + 18 + 4

    def _paint_app_menu(self, c: Canvas, m: AppMenu) -> None:
        t = self.theme
        m.h = self._app_menu_height()
        self._popup(c, m.x, m.y, m.w, m.h)
        self._hit(("menu-bg",), m.x, m.y, m.w, m.h)
        x, y, w = m.x + 4, m.y + 4, m.w - 8
        # The app's name: grey, brightens under the mouse; type to replace it, Enter to save.
        key = ("am-name",)
        nw = w - 24
        self._hit(key, x, y, nw, 20)
        text = m.name_field.text
        if text:
            c.text(x + 6, y, nw - 10, 20, text, F_UI, t.t1)
        else:
            color = t.t2 if self.hover == key or m.focus else t.t3
            c.text(x + 6, y, nw - 10, 20, m.name, F_UI, color)
        # The app's icon at the right end: click it (or drop / paste an image) for the icon panel.
        ikey = ("am-icon",)
        self._hit(ikey, x + w - 22, y + 1, 20, 18)
        lit = self.hover == ikey
        fill = mix(t.pop, t.t1, 0.12)
        if lit:  # D3: a light fill behind the icon and a small amber pencil badge, only on hover
            c.rect(x + w - 23, y, 22, 20, fill, radius=5)
        if not c.icon(m.exe, x + w - 20, y + 2, 16):
            c.frame(x + w - 18, y + 5, 10, 10, t.t3, radius=2)
        if lit:
            bx, by = x + w - 5, y + 16
            c.circle(bx, by, 4.8, fill)
            c.circle(bx, by, 4.0, t.acc)
            c.line(bx - 1.8, by + 1.8, bx + 1.8, by - 1.8, t.pop, 1.3)
        if m.focus:
            cx = x + 6 + min(nw - 10, c.measure(text[: m.name_field.caret], F_UI))
            c.line(cx + 0.5, y + 4, cx + 0.5, y + 16, t.t1, 1)
        y += 20
        c.line(x + 2, y + 3.5, x + w - 2, y + 3.5, t.line, 1)
        y += 7
        for cat in self.cats:
            key = ("am-cat", cat.name)
            self._hit(key, x, y, w, 18)
            if cat.name == m.current or self.hover == key:
                c.rect(x, y, w, 18, t.off, radius=5)
            c.rect(x + 6, y + 5, 8, 8, t.cat(cat.color), radius=2)
            c.text(x + 20, y, w - 40, 18, cat.name, F_UI, t.t1)
            if cat.name == m.current:
                c.polyline([(x + w - 15, y + 9), (x + w - 12, y + 12), (x + w - 7, y + 6)], t.t1, 1.3)
            y += 18
        c.line(x + 2, y + 3.5, x + w - 2, y + 3.5, t.line, 1)
        y += 7
        key = ("am-new",)
        self._hit(key, x, y, w, 18)
        if self.hover == key:
            c.rect(x, y, w, 18, t.off, radius=5)
        c.frame(x + 6, y + 5, 8, 8, t.t3, radius=2)
        c.text(x + 20, y, w - 24, 18, "New category…", F_UI, t.t1)
        y += 18
        # Do Not Track (CJ, Dec 18): the app goes on the Not tracked list; a tick if it already is.
        c.line(x + 2, y + 3.5, x + w - 2, y + 3.5, t.line, 1)
        y += 7
        key = ("am-dnt",)
        self._hit(key, x, y, w, 18)
        if self.hover == key:
            c.rect(x, y, w, 18, t.off, radius=5)
        c.frame(x + 6, y + 5, 8, 8, t.t3, radius=4)  # a small "not" sign
        c.line(x + 7.5, y + 11.5, x + 12.5, y + 6.5, t.t3, 1.1)
        c.text(x + 20, y, w - 40, 18, "Do Not Track", F_UI, t.t1)
        if m.ignored:
            c.polyline([(x + w - 15, y + 9), (x + w - 12, y + 12), (x + w - 7, y + 6)], t.t1, 1.3)

    # ------------------------------------------------------------ icon panel

    def _grow(self, p: IconPanel) -> float:
        """0 -> 1 while the panel grows; 1 once it is full size."""
        if not p.full:
            return 0.0
        if p.grow_t0 is None:
            return 1.0
        k = (self.clock() - p.grow_t0) / GROW_MS
        if k >= 1:
            p.grow_t0 = None
            return 1.0
        return ease_out(max(0.0, k))

    def _paint_icon_panel(self, c: Canvas, p: IconPanel) -> None:
        t = self.theme
        g = self._grow(p)
        w, h = lerp(COMPACT_W, FULL_W, g), lerp(COMPACT_H, FULL_H, g)
        x, y = p.x, p.y
        self._popup(c, x, y, w, h)
        self._hit(("menu-bg",), x, y, w, h)
        if not c.icon(p.exe, x + 10, y + 7, 14):
            c.frame(x + 12, y + 9, 10, 10, t.t3, radius=2)
        c.text(x + 30, y + 4, w - 40, 20, f"Icon for {p.name}", F_UI, t.t1)
        foot = y + h - 26
        if not p.full:
            bx, by, bw, bh = x + 12, y + 32, w - 24, 112
            self._hit(("ip-box",), bx, by, bw, bh)
            c.rect(bx, by, bw, bh, t.bg, radius=8)
            col = t.red if p.error else (t.acc if p.over else t.t3)
            c.line(bx + 6, by + 0.5, bx + bw - 6, by + 0.5, col, 1, dash=(4, 3))
            c.line(bx + 6, by + bh - 0.5, bx + bw - 6, by + bh - 0.5, col, 1, dash=(4, 3))
            c.line(bx + 0.5, by + 6, bx + 0.5, by + bh - 6, col, 1, dash=(4, 3))
            c.line(bx + bw - 0.5, by + 6, bx + bw - 0.5, by + bh - 6, col, 1, dash=(4, 3))
            c.text(bx, by + 36, bw, 18, "Drop an image", F_UI, t.acc if p.over else t.t2, "c")
            c.text(bx, by + 62, bw, 14, "PNG, JPG, BMP, GIF or ICO", F_SMALL, t.t3, "c")
            c.text(bx, by + 76, bw, 14, "Up to 20 MB", F_SMALL, t.t3, "c")
            if p.error:
                c.text(x + 12, foot, w - 90, 20, p.error, F_SMALL, t.red)
            self._button(c, ("ip-cancel",), x + w - 70, foot, 60, 20)
            c.text(x + w - 70, foot, 60, 20, "Cancel", F_UI, t.t2, "c")
            return
        # The image, scaled to fit the pick area, growing out of the drop box.
        src = p.source
        k = PICK / max(src.width, src.height)
        iw, ih = src.width * k, src.height * k
        ax, ay = lerp(x + 12 + (COMPACT_W - 24 - PICK * 0.6) / 2, x + 10, g), lerp(y + 32 + 10, y + 30, g)
        size = lerp(0.6, 1.0, g)
        ox, oy = ax + (PICK - iw) / 2 * size, ay + (PICK - ih) / 2 * size
        c.rect(ax, ay, PICK * size, PICK * size, t.bg, radius=4)
        c.bitmap(src, ox, oy, iw * size, ih * size)
        p.geom = (ox, oy, k)
        if g < 1:
            return
        # Crop square: darken outside, white frame, corner handles.
        cr = p.crop
        sx, sy, ss = ox + cr.x * k, oy + cr.y * k, cr.side * k
        for rx, ry, rw, rh in ((ox, oy, iw, sy - oy), (ox, sy + ss, iw, oy + ih - sy - ss),
                               (ox, sy, sx - ox, ss), (sx + ss, sy, ox + iw - sx - ss, ss)):
            if rw > 0.1 and rh > 0.1:
                c.rect(rx, ry, rw, rh, "#000000", alpha=0.45)
        self._hit(("ip-crop", "move"), sx, sy, ss, ss)
        c.frame(sx, sy, ss, ss, "#FFFFFF", width=1.3)
        corners = (("nw", sx, sy), ("ne", sx + ss, sy), ("sw", sx, sy + ss), ("se", sx + ss, sy + ss))
        for name, hx, hy in corners:
            self._hit(("ip-crop", name), hx - 6, hy - 6, 12, 12)
            c.rect(hx - 3, hy - 3, 6, 6, "#FFFFFF")
        c.text(x + 10, y + 30 + PICK + 4, PICK, 14, "Drag the square to crop", F_SMALL, t.t3)
        # Right column.
        px = x + 172
        c.text(px, y + 30, 120, 14, "Style", F_SMALL, t.t3)
        c.rect(px, y + 46, 116, 18, t.seg, radius=8)
        sel = 0 if p.style == ii.SMOOTH else 1
        c.rect(px + 1 + sel * 57, y + 47, 57, 16, t.seg_on, radius=7)
        for i, (style, label) in enumerate(((ii.SMOOTH, "Smooth"), (ii.PIXEL, "Pixel"))):
            self._hit(("ip-style", style), px + 1 + i * 57, y + 46, 57, 18)
            c.text(px + 1 + i * 57, y + 46, 57, 18, label, F_SMALL, t.seg_on_text if i == sel else t.t2, "c")
        c.text(px, y + 74, 120, 14, "Preview", F_SMALL, t.t3)
        for size_, dx in ((16, 0), (24, 24), (32, 56)):
            img = p.sized(max(1, round(size_ * c.scale)))
            c.bitmap(img, px + dx, y + 92 + (32 - size_) / 2, size_, size_, smooth=False)
        ty = y + 132
        self._hit(("ip-round",), px - 2, ty, 120, 18)
        if p.rounded:
            c.rect(px, ty + 3, 12, 12, t.acc, radius=3)
            c.polyline([(px + 3, ty + 9), (px + 5.2, ty + 11.5), (px + 9.5, ty + 6)], t.bg, 1.6)
        else:
            c.frame(px, ty + 3, 12, 12, t.t3 if self.hover != ("ip-round",) else t.t2, radius=3)
        c.text(px + 18, ty, 100, 18, "Rounded corners", F_SMALL, t.t1)
        if p.has_custom:
            rw = c.measure("Reset to original", F_SMALL) + 8
            self._button(c, ("ip-reset",), px - 4, y + 158, rw, 18)
            c.text(px - 4, y + 158, rw, 18, "Reset to original", F_SMALL, t.acc, "c")
        if p.error:
            c.text(x + 12, foot, w - 150, 20, p.error, F_SMALL, t.red)
        self._button(c, ("ip-cancel",), x + w - 128, foot, 56, 20)
        c.text(x + w - 128, foot, 56, 20, "Cancel", F_UI, t.t2, "c")
        self._button(c, ("ip-apply",), x + w - 68, foot, 58, 20)
        c.text(x + w - 68, foot, 58, 20, "Apply", F_UI, t.acc, "c")

    def _cat_menu_height(self, m: CatMenu) -> float:
        if m.confirm:
            return 76
        return 4 + 20 + 7 + 20 + 22 + (7 + 18 if m.deletable else 0) + 4

    def _paint_cat_menu(self, c: Canvas, m: CatMenu) -> None:
        t = self.theme
        m.h = self._cat_menu_height(m)
        self._popup(c, m.x, m.y, m.w, m.h)
        self._hit(("menu-bg",), m.x, m.y, m.w, m.h)
        x, y, w = m.x + 4, m.y + 4, m.w - 8
        if m.confirm:
            c.text(x + 6, y + 2, w - 12, 18, f"Delete {m.name}?", F_UI, t.t1)
            c.text(x + 6, y + 19, w - 12, 14, "Its apps move to Other", F_SMALL, t.t3)
            by = y + 42
            for key, label, color, bx in ((("cm-yes",), "Delete", t.red, x + 2),
                                          (("cm-no",), "Cancel", t.t2, x + 66)):
                bw = c.measure(label, F_UI) + 18
                self._button(c, key, bx, by, bw, 20)
                c.text(bx, by, bw, 20, label, F_UI, color, "c")
            return

        # Name: plain text, brightens under the mouse; type and press Enter to rename.
        key = ("cm-name",)
        self._hit(key, x, y, w, 20)
        field_x = x + 6
        text = m.name_field.text
        err_w = c.measure(m.name_error, F_SMALL) + 8 if m.name_error else 0
        if text:
            c.text(field_x, y, w - 12 - err_w, 20, text, F_UI, t.t1)
        else:
            placeholder = m.name or "Name"
            color = t.t2 if self.hover == key or m.focus == "name" else t.t3
            c.text(field_x, y, w - 12 - err_w, 20, placeholder, F_UI, color)
        if m.focus == "name":
            cx = field_x + c.measure(text[: m.name_field.caret], F_UI)
            c.line(cx + 0.5, y + 4, cx + 0.5, y + 16, t.t1, 1)
        if m.name_error:
            c.text(x + w - err_w - 4, y, err_w, 20, m.name_error, F_SMALL, t.red, "r")
        y += 20
        c.line(x + 2, y + 3.5, x + w - 2, y + 3.5, t.line, 1)
        y += 7

        # Swatches: colours other categories use are faded; the current one is ringed.
        taken = {cat.color for cat in self.cats if cat.name != m.name}
        for i, color in enumerate(PALETTE):
            cx = x + 12 + i * 17
            cy = y + 10
            self._hit(("cm-sw", i), cx - 8, y, 17, 20)
            alpha = 0.22 if color in taken else 1.0
            c.circle(cx, cy, 6, t.cat(color), alpha=alpha)
            if color == m.color:
                c.ring(cx, cy, 8.5, t.t1, 1.5)
            elif self.hover == ("cm-sw", i) and color not in taken:
                c.ring(cx, cy, 8.5, t.hover, 1)
        y += 20

        # Hex box.
        c.text(x + 6, y, 30, 22, "Hex", F_SMALL, t.t2)
        bx, bw = x + 32, 70
        self._hit(("cm-hex",), bx, y + 3, bw, 16)
        c.rect(bx, y + 3, bw, 16, t.off, radius=5)
        if m.hex_error:
            c.frame(bx, y + 3, bw, 16, t.red, radius=5)
        c.text(bx + 6, y + 3, bw - 10, 16, m.hex_field.text, F_MONO, t.t1)
        if m.focus == "hex":
            cx = bx + 6 + c.measure(m.hex_field.text[: m.hex_field.caret], F_MONO)
            c.line(cx + 0.5, y + 6, cx + 0.5, y + 16, t.t1, 1)
        if m.hex_error:
            c.text(bx + bw + 6, y, w - (bx + bw + 6 - x), 22, m.hex_error, F_SMALL, t.red)
        y += 22

        if m.deletable:
            c.line(x + 2, y + 3.5, x + w - 2, y + 3.5, t.line, 1)
            y += 7
            key = ("cm-del",)
            self._hit(key, x, y, w, 18)
            if self.hover == key:
                c.rect(x, y, w, 18, t.off, radius=5)
            c.text(x + 6, y, w - 12, 18, "Delete…", F_UI, t.red)

    # -------------------------------------------------------------- settings

    def _paint_settings(self, c: Canvas) -> None:
        t = self.theme
        w = c.measure("‹ Back", F_UI) + 14
        self._button(c, ("back",), PAD - 4, 7, w, 20)
        c.text(PAD - 4, 7, w, 20, "‹ Back", F_UI, t.acc, "c")
        c.text(0, 7, CW, 20, "Settings", F_UI, t.t1, "c")
        c.text(PAD, 40, 200, 12, "GENERAL", F_HEAD, t.t3)

        y = 54
        rows = ("Theme", "Window size", "Start with Windows", "Pause tracking")
        running = self.host.tracker_running()
        for k, label in enumerate(rows):
            c.text(PAD, y, 200, 30, label, F_UI, t.t1 if (k < 3 or running) else t.t3)
            if k == 0:
                self._theme_toggle(c, y + 6)
            elif k == 1:
                self._size_row(c, y + 6)
            elif k == 2:
                self._switch(c, ("autostart",), y + 6, self.host.autostart_enabled(), True)
            else:
                paused = self.paused if self._pending_pause is None else self._pending_pause
                self._switch(c, ("pause",), y + 6, paused, running)
            if k < len(rows) - 1:
                c.line(PAD, y + 30.5, RIGHT, y + 30.5, t.line, 1)
            y += 30

        # Not tracked (CJ, Dec 18): opens the list of Windows pieces and apps that aren't tracked.
        c.line(PAD, y + 0.5, RIGHT, y + 0.5, t.line, 1)
        key = ("nt-open",)
        self._hit(key, PAD - 4, y + 4, CW - 2 * PAD + 8, 22)
        if self.hover == key:
            c.frame(PAD - 4, y + 4, CW - 2 * PAD + 8, 22, t.hover, radius=6)
        c.text(PAD, y, 200, 30, "Not tracked", F_UI, t.t1)
        n = self.data.not_tracked().count
        c.text(RIGHT - 150, y, 150, 30, f"{n} app{'' if n == 1 else 's'}  ›", F_UI, t.t2, "r")
        y += 30

        self._paint_updates(c, y + 16)
        c.line(PAD, CH - 30.5, RIGHT, CH - 30.5, t.line, 1)
        self._paint_settings_footer(c)

    def _paint_not_tracked(self, c: Canvas) -> None:
        """The Not tracked list (mockup v3, CJ Dec 18): the user's apps, then the built-in Windows
        pieces. A × shows on the row under the mouse and takes it off the list."""
        t = self.theme
        w = c.measure("‹ Back", F_UI) + 14
        self._button(c, ("back-settings",), PAD - 4, 7, w, 20)
        c.text(PAD - 4, 7, w, 20, "‹ Back", F_UI, t.acc, "c")
        c.text(0, 7, CW, 20, "Not tracked", F_UI, t.t1, "c")
        y = 36.0
        for line in wrap(c, "Time in these goes to the app you were in before, up to 1 min.", F_SMALL,
                         CW - 2 * PAD):
            c.text(PAD, y, CW - 2 * PAD, 14, line, F_SMALL, t.t3)
            y += 14
        y += 10
        nt = self.data.not_tracked()
        names = self.data.app_names()
        apps = sorted(((names.get(e, e), e) for e in nt.apps), key=lambda a: a[0].lower())
        groups = [(g.name, g.key) for g in nt.groups()]
        rows = max(1, len(apps)) + len(groups)
        room = CH - 12 - y - 2 * (14 + 12)
        rh = max(18.0, min(26.0, room / max(1, rows)))

        def section(title: str, items: list[tuple[str, str]], icons: bool, empty: str) -> None:
            nonlocal y
            c.text(PAD, y, 200, 12, title, F_HEAD, t.t3)
            y += 14
            if not items:
                c.text(PAD, y, CW - 2 * PAD, rh, empty, F_UI, t.t3)
                y += rh
            for i, (name, key) in enumerate(items):
                if i:
                    c.line(PAD + 24, y + 0.5, RIGHT, y + 0.5, t.line, 1)
                row = ("nt-row", key)
                self._hit(row, PAD - 4, y, CW - 2 * PAD + 8, rh)
                if not (icons and c.icon(key, PAD, y + (rh - 16) / 2, 16)):
                    for dx in (0, 6):
                        for dy in (0, 6):
                            c.rect(PAD + 3 + dx, y + (rh - 11) / 2 + dy, 5, 5, t.t3, radius=1)
                c.text(PAD + 24, y, RIGHT - PAD - 48, rh, name, F_UI, t.t1)
                xkey = ("nt-x", key)
                if self.hover in (row, xkey):
                    cx, cy = RIGHT - 6, y + rh / 2
                    self._hit(xkey, cx - 10, cy - 10, 20, 20)
                    c.circle(cx, cy, 8, t.hover if self.hover == xkey else t.off)
                    c.line(cx - 3, cy - 3, cx + 3, cy + 3, t.t1, 1.3)
                    c.line(cx - 3, cy + 3, cx + 3, cy - 3, t.t1, 1.3)
                y += rh
            y += 12

        section("ADDED BY YOU", apps, True, "Right-click an app and choose Do Not Track.")
        section("WINDOWS", groups, False, "")

    def _egg_offset(self) -> float:
        """0..1: how far the Check now easter egg has pushed the Settings footer up."""
        if self._egg_t0 is None:
            return 0.0
        el = self.clock() - self._egg_t0
        if el < EGG_IN_MS:
            return ease_out(el / EGG_IN_MS)
        if el < EGG_IN_MS + EGG_HOLD_MS:
            return 1.0
        return max(0.0, 1 - ease_out((el - EGG_IN_MS - EGG_HOLD_MS) / EGG_IN_MS))

    def _paint_settings_footer(self, c: Canvas) -> None:
        """v0.3.1 · Release notes on the left, Raw data on the right (CJ, Dec 16)."""
        t = self.theme
        fh = SETTINGS_FOOT_H
        off = self._egg_offset()
        dy = -off * fh
        c.push_clip(0, CH - fh, CW, fh)
        y = CH - 26 + dy

        def link(x: float, label: str, key: tuple) -> None:
            bw = c.measure(label, F_SMALL) + 10
            if off == 0:
                self._button(c, key, x - 5, y, bw, 18)
            c.text(x - 5, CH - 32 + dy, bw, 30, label, F_SMALL, t.t1 if self.hover == key else t.t2, "c")

        ver = f"v{__version__}"
        c.text(PAD, CH - 32 + dy, 100, 30, ver, F_SMALL, t.t3)
        x = PAD + c.measure(ver, F_SMALL)
        c.text(x, CH - 32 + dy, 20, 30, " · ", F_SMALL, t.t3)
        link(x + c.measure(" · ", F_SMALL), "Release notes", ("release-notes",))
        link(RIGHT - c.measure("Raw data", F_SMALL), "Raw data", ("raw-data",))
        if off > 0:
            c.text(PAD, CH - 32 + dy + fh, CW - 2 * PAD, 30, EGG_TEXT, F_UI, t.acc, "c")
        c.pop_clip()

    def _paint_updates(self, c: Canvas, y: float) -> None:
        t = self.theme
        c.text(PAD, y, 200, 12, "UPDATES", F_HEAD, t.t3)
        y += 14
        row = update_row(self.update, self.host.tracker_running(), self.host.can_install(),
                         self.host.now_ms(), self._pending_status())
        c.text(PAD, y, 200, 30, row.title, F_UI, t.t1)
        right = RIGHT + 2
        for i, (label, action) in enumerate(row.buttons):
            right = self._text_button(c, (action,), label, right, y + 6, t.acc if i == 0 else t.t2) - 2
        if row.progress is not None:
            done, total = row.progress
            frac = min(1.0, done / total) if total else 0.0
            c.rect(PAD, y + 27, 220, 4, t.off, radius=2)
            if frac > 0:
                c.rect(PAD, y + 27, max(4.0, 220 * frac), 4, t.acc, radius=2)
            label = f"{megabytes(done)[:-3]} of {megabytes(total)}" if total else megabytes(done)
            c.text(PAD + 228, y + 22, 140, 14, label, F_SMALL, t.t3)
        else:
            c.text(PAD, y + 22, CW - 2 * PAD, 14, row.sub, F_SMALL, t.red if row.error else t.t3)
        y += 42
        c.line(PAD, y + 0.5, RIGHT, y + 0.5, t.line, 1)
        running = self.host.tracker_running()
        c.text(PAD, y, 220, 30, "Update automatically", F_UI, t.t1 if running else t.t3)
        self._switch(c, ("auto-update",), y + 6, self.data.get_setting("auto_update") == "1", running)
        if self.dev_unlocked:
            y += 30
            c.line(PAD, y + 0.5, RIGHT, y + 0.5, t.line, 1)
            label, show_btn = self._dev_label()
            c.text(PAD, y, 220, 30, label, F_UI, t.t1)
            if show_btn:
                self._text_button(c, ("dev-open",), "Open ›", RIGHT + 2, y, t.acc)

    def _text_button(self, c: Canvas, key: tuple, label: str, right: float, y: float, color) -> float:
        """A text button whose box ends at ``right`` (the switches' hover edge), in a row starting at
        ``y``; a two-line row passes ``y + 6`` so the button sits mid-row. Returns its left edge."""
        bw = c.measure(label, F_UI) + 16
        x = right - bw
        self._button(c, key, x, y + 6, bw, 18)
        c.text(x, y, bw, 30, label, F_UI, color, "c")
        return x

    def _dev_label(self) -> tuple[str, bool]:
        """The Developer settings row's text while it decodes in, and whether Open › shows yet."""
        if self._dev_t0 is None:
            return DEV_LABEL, True
        u = max(0.0, (self.clock() - self._dev_t0) / DEV_DECODE_MS)
        rnd = random.Random(int(u * 20))  # new glyphs about every 35 ms
        out = []
        for i, ch in enumerate(DEV_LABEL):
            settled = ch == " " or u >= 0.15 + 0.7 * i / len(DEV_LABEL)
            out.append(ch if settled else rnd.choice(DECODE_GLYPHS))
        return "".join(out), u >= 0.9

    # ------------------------------------------------------- developer settings

    def _open_settings(self) -> None:
        """Every opening of Settings starts a fresh password check."""
        self.page = "settings"
        self._pw_typed = 0
        self._pw_dead = False

    def _password_char(self, ch: str) -> None:
        """The first characters typed on Settings: all of DEV_PASSWORD, in order, shows Developer
        settings. The first wrong one ends the check until Settings opens again. Shows nothing."""
        if self.dev_unlocked or self._pw_dead:
            return
        if ch.lower() != DEV_PASSWORD[self._pw_typed]:
            self._pw_dead = True
            return
        self._pw_typed += 1
        if self._pw_typed == len(DEV_PASSWORD):
            self.dev_unlocked = True
            self._dev_t0 = self.clock()
            self.host.invalidate()

    def _debug_on(self) -> bool:
        return self.data.get_setting(DEBUG_META) == "1"

    def _paint_dev(self, c: Canvas) -> None:
        """Developer settings (mockup v4, CJ Jan 1): the debug log switch, then Open log · Clear on
        the left (grey until a log exists) and Show in folder on the right (always works)."""
        t = self.theme
        w = c.measure("‹ Back", F_UI) + 14
        self._button(c, ("back-settings",), PAD - 4, 7, w, 20)
        c.text(PAD - 4, 7, w, 20, "‹ Back", F_UI, t.acc, "c")
        c.text(0, 7, CW, 20, DEV_LABEL, F_UI, t.t1, "c")
        c.text(PAD, 40, 200, 12, "DEBUG LOG", F_HEAD, t.t3)
        y = 54
        on = self._debug_on()
        size = self.host.debug_log_size()
        c.text(PAD, y, 220, 30, "Write debug log", F_UI, t.t1)
        self._switch(c, ("dbg-switch",), y + 12, on, True)
        if on:
            sub = f"On since {self._since()} · {log_size(size or 0)} · {DEBUG_LOG_NAME}"
        else:
            sub = "Off · saves every tracking event to a file"
        c.text(PAD, y + 22, CW - 2 * PAD, 14, sub, F_SMALL, t.t3)
        y += 44
        x = PAD
        links = [("Open log", "dbg-open", size is not None), ("Clear", "dbg-clear", bool(size))]
        for i, (label, kind, active) in enumerate(links):
            if i:
                c.text(x, y, 30, 18, "  ·  ", F_UI, t.t3)
                x += c.measure("  ·  ", F_UI)
            lw = c.measure(label, F_UI)
            if active:
                self._button(c, (kind,), x - 5, y, lw + 10, 18)
            c.text(x, y, lw + 2, 18, label, F_UI, (t.acc if i == 0 else t.t2) if active else t.t3)
            x += lw
        lw = c.measure("Show in folder", F_UI)
        self._button(c, ("dbg-folder",), RIGHT - lw - 5, y, lw + 10, 18)
        c.text(RIGHT - lw, y, lw + 2, 18, "Show in folder", F_UI, t.acc)

    def _since(self) -> str:
        raw = self.data.get_setting(DEBUG_SINCE_META)
        if not raw:
            return "now"
        when = datetime.fromtimestamp(int(raw) / 1000)
        return f"{when:%H:%M}" if when.date() == self.today else f"{when.day} {when:%b}"

    def _toggle_debug(self) -> None:
        on = not self._debug_on()
        self.data.set_setting(DEBUG_META, "1" if on else "0")
        if on:
            self.data.set_setting(DEBUG_SINCE_META, str(self.host.now_ms()))
        self.host.debug_log("on" if on else "off")

    def _paint_whats_new(self, c: Canvas) -> None:
        """What's new (the version to install, notes of every skipped version combined) or
        Release notes (the running version's own notes)."""
        t = self.theme
        mine = self.page == "notes"
        w = c.measure("‹ Back", F_UI) + 14
        self._button(c, ("back-settings",), PAD - 4, 7, w, 20)
        c.text(PAD - 4, 7, w, 20, "‹ Back", F_UI, t.acc, "c")
        c.text(0, 7, CW, 20, "Release notes" if mine else "What's new", F_UI, t.t1, "c")
        rel = self.update.installed_release if mine else self.update.release
        if rel is None:
            empty = ("Notes for this version show up after the next check." if mine
                     else "No new version right now.")
            c.text(PAD, 40, CW - 2 * PAD, 20, empty, F_UI, t.t3)
        else:
            c.text(PAD, 40, 200, 12, f"VERSION {rel.version}", F_HEAD, t.t3)
            when = long_date(rel.published) if rel.published else ""
            if mine and self.update.installed_ms:
                day = datetime.fromtimestamp(self.update.installed_ms / 1000).date().isoformat()
                when = "Installed " + long_date(day)
            if when:
                c.text(RIGHT - 200, 40, 200, 12, when, F_SMALL, t.t3, "r")
            self._paint_notes(c, rel.notes)
        c.line(PAD, CH - 34.5, RIGHT, CH - 34.5, t.line, 1)
        gw = c.measure("Full notes on GitHub ↗", F_UI) + 12
        self._button(c, ("upd-page", "mine" if mine else "new"), PAD - 6, CH - 26, gw, 18)
        c.text(PAD - 6, CH - 32, gw, 30, "Full notes on GitHub ↗", F_UI, t.t2, "c")
        status = self._pending_status() or self.update.status
        if (not mine and rel and self.host.can_install() and self.host.tracker_running()
                and status in (upd.AVAILABLE, upd.READY)):
            label = "Install now" if status == upd.READY else f"Install {rel.version}"
            bw = c.measure(label, F_UI) + 16
            self._button(c, ("upd-install",), RIGHT - bw + 4, CH - 26, bw, 18)
            c.text(RIGHT - bw + 4, CH - 32, bw, 30, label, F_UI, t.acc, "c")

    def _paint_notes(self, c: Canvas, notes: list[str]) -> None:
        t = self.theme
        y = 58.0
        bottom = CH - 40
        if not notes:
            c.text(PAD + 14, y, 300, 18, "No notes for this release.", F_UI, t.t3)
            return
        tw = CW - 2 * PAD - 14
        for item in notes:
            text, hint = upd.note_parts(item)
            if hint is not None:
                text = "New easter egg added."  # never explained in the notes (CJ, Dec 16)
            lines = wrap(c, text, F_UI, tw - 2)
            shown = hint is not None and hint in self._hints_shown
            extra = wrap(c, f"Hint: {hint}", F_UI, tw - 2) if shown else []
            if y + 18 * (len(lines) + len(extra)) > bottom:
                c.text(PAD + 14, y, 300, 18, "More on GitHub…", F_UI, t.t3)
                return
            c.circle(PAD + 4, y + 9, 2, t.acc)
            for line in lines:
                c.text(PAD + 14, y, tw, 18, line, F_UI, t.t1)
                y += 18
            if hint is not None and not shown:
                key = ("egg-hint", hint)
                hx = PAD + 14 + c.measure(lines[-1], F_UI) + 6
                hw = c.measure("Hint", F_UI) + 12
                self._button(c, key, hx, y - 18, hw, 18)
                c.text(hx, y - 18, hw, 18, "Hint", F_UI, t.t1 if self.hover == key else t.t2, "c")
            for line in extra:
                c.text(PAD + 14, y, tw, 18, line, F_UI, t.t3)
                y += 18
            y += 4

    def _theme_toggle(self, c: Canvas, y: float) -> None:
        t = self.theme
        widths = [c.measure(s, F_UI) + 24 for s in ("Dark", "Light")]
        total = sum(widths) + 2
        x = RIGHT - total
        c.rect(x, y, total, 18, t.seg, radius=8)
        bx = x + 1
        for label, w in zip(("Dark", "Light"), widths, strict=True):
            key = ("theme", label.lower())
            on = self.theme.name == label.lower()
            self._hit(key, bx, y, w, 18)
            if on:
                c.rect(bx, y + 1, w, 16, t.seg_on, radius=7)
            color = t.seg_on_text if on else (t.t1 if self.hover == key else t.t2)
            c.text(bx, y, w, 18, label, F_UI, color, "c")
            bx += w

    def _size_row(self, c: Canvas, y: float) -> None:
        """Window size: [Auto]  150%  [− | +]. Auto looks selected like Dark/Light while it's on."""
        t = self.theme
        size = self.host.window_size()
        bw = 22
        x = RIGHT - (bw * 2 + 2)
        c.rect(x, y, bw * 2 + 2, 18, t.seg, radius=8)
        for i, (label, action, enabled) in enumerate((("\u2212", "smaller", size.can_smaller),
                                                      ("+", "bigger", size.can_bigger))):
            bx = x + 1 + i * (bw + 1)
            if enabled:
                self._button(c, ("size", action), bx, y, bw, 18, radius=8)
            c.text(bx, y, bw, 18, label, F_UI, t.t1 if enabled else t.t3, "c")
        c.line(x + bw + 1.5, y + 4, x + bw + 1.5, y + 14, t.line, 1)
        val = f"{size.percent}%"
        vw = c.measure("400%", F_UI) + 8
        c.text(x - vw - 4, y, vw, 18, val, F_UI, t.t1, "r")
        aw = c.measure("Auto", F_UI) + 24
        ax = x - vw - aw - 8
        c.rect(ax, y, aw, 18, t.seg, radius=8)
        if size.auto:
            c.rect(ax + 1, y + 1, aw - 2, 16, t.seg_on, radius=7)
            c.text(ax, y, aw, 18, "Auto", F_UI, t.seg_on_text, "c")
        else:
            key = ("size", "auto")
            self._hit(key, ax, y, aw, 18)
            c.text(ax, y, aw, 18, "Auto", F_UI, t.t1 if self.hover == key else t.t2, "c")

    def _switch(self, c: Canvas, key: tuple, y: float, on: bool, enabled: bool) -> None:
        t = self.theme
        x = RIGHT - 30
        if enabled:
            self._hit(key, x - 4, y - 2, 38, 22)
        alpha = 1.0 if enabled else 0.45
        c.rect(x, y, 30, 18, t.green if on else t.off, alpha=alpha, radius=9)
        kx = x + 19 if on else x + 9
        c.circle(kx + 0.5 if on else kx - 0.5, y + 9, 7, "#FFFFFF" if on else "#BBBBBB", alpha=alpha)
        if self.hover == key:
            c.frame(x - 2, y - 2, 34, 22, t.hover, radius=11)

    # ================================================================ input

    def mouse_move(self, x: float, y: float) -> None:
        self.mouse = (x, y)
        p = self.menu
        if isinstance(p, IconPanel) and p.crop_drag is not None:
            self._drag_crop(p, x, y)
            self.host.invalidate()
            return
        if self.drag is not None:
            if not self.drag.active and abs(y - self.drag.y0) > 4:
                self.drag.active = True
                self.host.set_cursor("move")
            self.drag.y = y
            if self.drag.active:
                self.host.invalidate()
                return
        key = self.hit_test(x, y)
        if self.menu is not None and key is not None and key[0] in ("menu-outside",):
            key = None
        self._set_hover(key, x)
        in_chart = (self.page == "main" and self.menu is None and CHART_X <= x <= RIGHT
                    and CHART_TOP - 6 <= y <= CHART_BASE)
        if in_chart and self._disco_t0 is None and self._sweep.feed(self.clock(), x):
            self._disco_t0 = self.clock()
            self._disco_seed = self.rng.randrange(1 << 30)
            self.host.invalidate()
        if self.menu is not None:
            if key is not None and key[0] == "ip-crop":
                self.host.set_cursor("move")
            else:
                self.host.set_cursor("ibeam" if key in (("cm-name",), ("cm-hex",), ("am-name",)) else "arrow")

    def mouse_leave(self) -> None:
        self.mouse = None
        if self.drag is None:
            self._set_hover(None, None)

    def _set_hover(self, key: tuple | None, x: float | None) -> None:
        bar = key[1] if key and key[0] == "bar" and self.menu is None else None
        if bar is not None and self.snap.buckets[bar].active_ms + self.snap.buckets[bar].idle_ms == 0:
            bar = None
        if bar != self.bar:
            self.bar = bar
            if bar is not None:
                self._bar_anim.start(self.clock())
            self._start_cat_anim()
            if self.all_apps:  # the All apps list changes to that bar's apps (or back to all)
                self._list_from = self._list_shown or self.all_rows()
                self._list_key = bar
                self._list_anim.start(self.clock())
                self.all_scroll = 0
            self.host.invalidate()
        if key != self.hover:
            self.hover = key
            if key and key[0] == "app" and self.menu is None and key[1] != self._hint_app:
                self._hint_app = key[1]
                self._maybe_hint()
            self.host.invalidate()

    def _maybe_hint(self) -> None:
        now = self.clock()
        if self._hint_end is not None and now - self._hint_end < HINT_GAP_MS:
            return
        if self._hint_t0 is None and self._hint_count < HINT_MAX:
            self._hint_count += 1
            self._hint_t0 = now

    def mouse_down(self, x: float, y: float, button: str = "left") -> None:
        self.mouse = (x, y)
        key = self.hit_test(x, y)
        if self.menu is not None:
            if key is None or key[0] == "menu-outside":
                self.close_menu()
            else:
                self._menu_click(key, button)
            self.host.invalidate()
            return
        if key is None:
            return
        kind = key[0]
        if button == "right":
            if kind == "cat":
                self.open_cat_menu(key[1], x, y)
            elif kind == "app":
                self.open_app_menu(key[1], x, y)
            return
        if kind == "seg":
            self.set_kind(key[1])
        elif kind == "prev":
            self.step(-1)
        elif kind == "next":
            self.step(1)
        elif kind == "cat":
            self.drag = Drag(key[1], y, y - self._row_top(key[1]), y)
        elif kind == "more":
            self.expanded = not self.expanded
            self.scroll = 0
        elif kind == "all-open":
            self.open_all_apps()
        elif kind == "all-close":
            self.close_all_apps()
        elif kind == "settings":
            self._open_settings()
            self._set_hover(None, None)
        elif kind == "back":
            self.page = "main"
            self._set_hover(None, None)
        elif kind == "back-settings":
            self._open_settings()
            self._set_hover(None, None)
        elif kind == "nt-open":
            self.page = "nottracked"
            self._set_hover(None, None)
        elif kind == "nt-x":
            self.data.track_again(key[1])
            self.host.not_tracked_changed()
            self.reload()
            self._set_hover(None, None)
        elif kind == "upd-check":
            self._check_now()
        elif kind in ("upd-install", "upd-cancel"):
            what = kind.removeprefix("upd-")
            if what == "install" and self.update.status != upd.READY:
                self._upd_pending = (upd.DOWNLOADING, self.clock())
            self.host.update_request(what)
            if self.page == "whatsnew":
                self._open_settings()
            self._set_hover(None, None)
        elif kind == "upd-notes":
            self.page = "whatsnew"
            self._set_hover(None, None)
        elif kind == "release-notes":
            self.page = "notes"
            self._set_hover(None, None)
        elif kind == "raw-data":
            self.host.open_data_folder()
        elif kind == "dev-open":
            self.page = "dev"
            self._set_hover(None, None)
        elif kind == "dbg-switch":
            self._toggle_debug()
        elif kind == "dbg-open":
            self.host.open_debug_log()
        elif kind == "dbg-clear":
            self.host.debug_log("clear")
        elif kind == "dbg-folder":
            self.host.show_debug_folder()
        elif kind == "egg-hint":
            self._hints_shown.add(key[1])
        elif kind == "upd-page":
            mine = len(key) > 1 and key[1] == "mine"
            rel = self.update.installed_release if mine else self.update.release
            self.host.open_url(rel.page if rel else upd.RELEASES_URL)
        elif kind == "auto-update":
            on = self.data.get_setting("auto_update") == "1"
            self.data.set_setting("auto_update", "0" if on else "1")
            self.host.update_request("settings")
        elif kind == "theme":
            self.set_theme(key[1])
        elif kind == "size":
            self.host.set_window_size(key[1])
        elif kind == "autostart":
            self.host.set_autostart(not self.host.autostart_enabled())
        elif kind == "pause":
            current = self.paused if self._pending_pause is None else self._pending_pause
            self._pending_pause = not current
            self.host.toggle_pause()
        self.host.invalidate()

    def _check_now(self) -> None:
        """Check now: asks the tracker, unless it was pressed moments ago (then that answer
        stands). Pressing it quickly a few times plays the easter egg once per window opening."""
        now = self.clock()
        self._check_presses = [p for p in self._check_presses if now - p < EGG_WINDOW_MS] + [now]
        if len(self._check_presses) >= EGG_PRESSES and not self._egg_played:
            self._egg_played = True
            self._egg_t0 = now
            self._check_presses = []
        if self._last_check is None or now - self._last_check >= CHECK_REUSE_MS:
            self._last_check = now
            self._upd_pending = (upd.CHECKING, now)
            self.host.update_request("check")

    def _row_top(self, name: str) -> float:
        names = [c.name for c in self.cats]
        return self.CAT_TOP + names.index(name) * self._row_h()

    def mouse_up(self, x: float, y: float, button: str = "left") -> None:
        p = self.menu
        if isinstance(p, IconPanel) and p.crop_drag is not None:
            p.crop_drag = None
            self.host.invalidate()
            return
        drag, self.drag = self.drag, None
        if drag is None:
            return
        self.host.set_cursor("arrow")
        if drag.active:
            self.drag = drag
            order = self.category_rows()[:-1]
            self.drag = None
            self.data.reorder_categories(order)
            self.reload()
        elif self.hit_test(x, y) == ("cat", drag.name):
            self.filter = None if self.filter == drag.name else drag.name
            self.scroll = 0
        self.mouse_move(x, y)
        self.host.invalidate()

    def wheel(self, notches: float) -> None:
        if self.all_apps and self.page == "main" and self.menu is None:
            n = len(self.all_rows())
            self.all_scroll = max(0, min(max(0, n - self.all_fit), self.all_scroll - round(notches * 2)))
            self.host.invalidate()
        elif self.expanded and self.page == "main" and self.menu is None:
            n = self._list_items()
            self.scroll = max(0, min(max(0, n - self.rows_fit), self.scroll - round(notches * 2)))
            self.host.invalidate()

    def key(self, name: str) -> None:
        """Keys by name: esc, enter, back, delete, left, right, home, end."""
        m = self.menu
        if isinstance(m, IconPanel):
            if name == "esc":
                self.close_menu()
            elif name == "enter" and m.full:
                self._apply_icon(m)
            return
        if isinstance(m, AppMenu) and m.focus:
            f = m.name_field
            if name == "enter":
                self.data.rename_app(m.exe, f.text)
                self.close_menu()
                self.reload()
            elif name == "esc":
                f.set("")
                m.focus = False
            elif name == "back":
                f.backspace()
            elif name == "delete":
                f.delete()
            elif name in ("left", "right", "home", "end"):
                getattr(f, name)()
            self.host.invalidate()
            return
        if isinstance(m, CatMenu) and m.focus:
            f = m.name_field if m.focus == "name" else m.hex_field
            if name == "enter":
                self._submit(m)
            elif name == "esc":
                f.set("" if m.focus == "name" else (m.color or ""))
                m.focus = None
                m.name_error = m.hex_error = ""
            elif name == "back":
                f.backspace()
            elif name == "delete":
                f.delete()
            elif name in ("left", "right", "home", "end"):
                getattr(f, name)()
            self.host.invalidate()
            return
        if name == "esc":
            if m is not None:
                self.close_menu()
            elif self.page == "settings":
                self.page = "main"
            elif self.page in ("whatsnew", "notes", "nottracked", "dev"):
                self._open_settings()
            elif self.all_apps:
                self.close_all_apps()
            elif self.filter:
                self.filter = None
            self.host.invalidate()
        elif m is None and self.page == "main" and name in ("left", "right"):
            ok = self.snap.has_prev if name == "left" else self.snap.has_next
            if ok:
                self.step(-1 if name == "left" else 1)

    def char(self, ch: str) -> None:
        m = self.menu
        if m is None and self.page == "settings" and ch.isprintable():
            self._password_char(ch)
            return
        if isinstance(m, AppMenu) and ch.isprintable():
            m.focus = True
            m.name_field.insert(ch)
            self.host.invalidate()
            return
        if not isinstance(m, CatMenu) or m.confirm or not ch.isprintable():
            return
        if m.focus is None:
            m.focus = "name"
        f = m.name_field if m.focus == "name" else m.hex_field
        f.insert(ch)
        if m.focus == "name":
            m.name_error = ""
        else:
            m.hex_error = ""
        self.host.invalidate()

    # ------------------------------------------------------------- actions

    def set_kind(self, kind: str) -> None:
        if kind == self.kind:
            return
        self._seg_from = 0.0 if self.kind == "day" else 1.0
        self._seg_anim.start(self.clock())
        self.kind = kind
        if kind == "week":
            self.monday = week_start(self.day)
        else:
            sunday = self.monday + timedelta(days=6)
            self.day = min(self.today, sunday) if self.monday <= self.today else sunday
        self.bar = None
        self.all_scroll = 0
        self.reload()

    def step(self, delta: int) -> None:
        if self.kind == "day":
            self.day = self.day + timedelta(days=delta)
        else:
            self.monday = self.monday + timedelta(days=7 * delta)
            if self.monday <= self.today <= self.monday + timedelta(days=6):
                self.day = self.today
            else:
                self.day = self.monday + timedelta(days=6) if delta < 0 else self.monday
        self.bar = None
        self.all_scroll = 0
        self.reload()

    def set_theme(self, name: str) -> None:
        self.theme = THEMES[name]
        self.data.set_setting("ui_theme", name)
        self.host.theme_changed(self.theme)
        self.host.invalidate()

    def open_app_menu(self, exe: str, x: float, y: float) -> None:
        app = next((a for a in self.snap.apps if a.exe == exe), None)
        current = None if app is None or app.uncategorised else app.category
        m = AppMenu(exe, current, name=app.name if app else exe,
                    ignored=exe in self.data.not_tracked().apps)
        m.h = self._app_menu_height()
        self._place(m, x, y)
        self.menu = m
        self._set_hover(None, None)
        self.host.invalidate()

    def open_cat_menu(self, name: str | None, x: float, y: float, exe: str | None = None) -> None:
        if name is None:
            free = self.data.free_colors()
            m = CatMenu(None, exe=exe, color=free[0] if free else None, deletable=False)
            m.focus = "name"
        else:
            cat = next(c for c in self.cats if c.name == name)
            m = CatMenu(name, color=cat.color, deletable=not cat.is_other)
        m.hex_field.set(m.color or "")
        m.h = self._cat_menu_height(m)
        self._place(m, x, y)
        self.menu = m
        self._set_hover(None, None)
        self.host.invalidate()

    def open_icon_panel(self, exe: str, x: float, y: float, image: ii.Rgba | None = None) -> IconPanel:
        """The icon panel for ``exe``, its top-left placed so the full-size panel fits the window."""
        app = next((a for a in self.snap.apps if a.exe == exe), None)
        p = IconPanel(exe, app.name if app else exe)
        p.x = max(4, min(x, CW - 4 - FULL_W))
        p.y = max(4, min(y, CH - 4 - FULL_H))
        saved = self.data.app_icon(exe)
        if saved is not None:
            p.has_custom = True
            p.style = saved.style if saved.style in (ii.SMOOTH, ii.PIXEL) else ii.SMOOTH
            p.rounded = saved.rounded
            if saved.source and image is None:
                try:
                    p.source = ii.decode_png(saved.source)
                except (ValueError, OSError):
                    p.source = None
                if p.source is not None:
                    p.crop = ii.clamp_crop(p.source, ii.Crop.parse(saved.crop) or ii.default_crop(p.source))
        self.menu = p
        self._set_hover(None, None)
        if image is not None:
            self._take_image(p, image)
        self.host.invalidate()
        return p

    def _take_image(self, p: IconPanel, image: ii.Rgba) -> None:
        grow = not p.full
        p.source = ii.fit_source(image)
        p.crop = ii.default_crop(p.source)
        p.error = ""
        p.over = False
        if grow:
            p.grow_t0 = self.clock()

    def _apply_icon(self, p: IconPanel) -> None:
        if not p.full:
            return
        self.data.set_app_icon(AppIcon(p.exe, ii.encode_png(p.icon()), ii.encode_png(p.source), p.crop.text(),
                                       p.style, p.rounded))
        self.host.icons_changed(p.exe)
        self.close_menu()
        self.reload()

    def _drag_crop(self, p: IconPanel, mx: float, my: float) -> None:
        handle, x0, y0, c0 = p.crop_drag
        k = p.geom[2] or 1.0
        dx, dy = (mx - x0) / k, (my - y0) / k
        W, H = p.source.width, p.source.height
        if handle == "move":
            p.crop = ii.clamp_crop(p.source, ii.Crop(round(c0.x + dx), round(c0.y + dy), c0.side))
            return
        # A corner: the opposite corner stays put and the square keeps its shape.
        right, bottom = c0.x + c0.side, c0.y + c0.side
        grow = {"se": max(dx, dy), "nw": max(-dx, -dy), "ne": max(dx, -dy), "sw": max(-dx, dy)}[handle]
        if handle == "se":
            room = min(W - c0.x, H - c0.y)
        elif handle == "nw":
            room = min(right, bottom)
        elif handle == "ne":
            room = min(W - c0.x, bottom)
        else:
            room = min(right, H - c0.y)
        side = round(max(min(8, room), min(room, c0.side + grow)))
        x = c0.x if handle in ("se", "ne") else right - side
        y = c0.y if handle in ("se", "sw") else bottom - side
        p.crop = ii.Crop(x, y, side)

    # Images from outside: the window decodes dropped files and pasted images and hands them here.

    def wants_image(self) -> bool:
        """Whether Ctrl+V should look for an image (an app menu or the icon panel is open)."""
        return isinstance(self.menu, (AppMenu, IconPanel))

    def _drop_app(self, x: float | None, y: float | None) -> str | None:
        """The app a drop at (x, y) is for."""
        m = self.menu
        if isinstance(m, (AppMenu, IconPanel)):
            return m.exe
        if m is None and self.page == "main" and x is not None:
            key = self.hit_test(x, y)
            if key is not None and key[0] == "app":
                return key[1]
        return None

    def drag_over(self, x: float, y: float) -> bool:
        """An image is being dragged over (x, y): highlight where it would go; True if it can."""
        exe = self._drop_app(x, y)
        p = self.menu
        over = isinstance(p, IconPanel)
        if over and not p.over:
            p.over = True
            self.host.invalidate()
        if not over and self.drop_row != exe:
            self.drop_row = exe
            self.host.invalidate()
        return exe is not None

    def drag_leave(self) -> None:
        if isinstance(self.menu, IconPanel):
            self.menu.over = False
        self.drop_row = None
        self.host.invalidate()

    def receive_image(self, result: ii.Rgba | str, x: float | None = None, y: float | None = None) -> bool:
        """An image dropped at (x, y), or pasted when (x, y) is None; or an error message for one we
        could not take. Returns whether it went anywhere."""
        exe = self._drop_app(x, y)
        self.drop_row = None
        if exe is None:
            return False
        p = self.menu
        if not isinstance(p, IconPanel):
            if isinstance(p, AppMenu):
                px, py = p.x, p.y
            else:
                px, py = PAD, (y if y is not None else 40) - 10
            p = self.open_icon_panel(exe, px, py)
        p.over = False
        if isinstance(result, str):
            p.error = result
        else:
            self._take_image(p, result)
        self.host.invalidate()
        return True

    def paste_text(self, text: str) -> None:
        """Ctrl+V with text on the clipboard: into the field being typed in."""
        for ch in " ".join(text.split()):
            self.char(ch)

    def close_menu(self) -> None:
        self.menu = None
        self.host.set_cursor("arrow")
        self.host.invalidate()

    def _menu_click(self, key: tuple, button: str) -> None:
        m = self.menu
        kind = key[0]
        if isinstance(m, AppMenu):
            if kind == "am-name":
                m.focus = True
            elif kind == "am-cat":
                self.data.assign_app(m.exe, key[1])
                self.close_menu()
                self.reload()
            elif kind == "am-new":
                self.open_cat_menu(None, m.x - 2, m.y - 2, exe=m.exe)
            elif kind == "am-icon":
                self.open_icon_panel(m.exe, m.x, m.y)
            elif kind == "am-dnt":
                if m.ignored:
                    self.data.track_again(m.exe)
                else:
                    self.data.dont_track(m.exe)
                self.host.not_tracked_changed()
                self.close_menu()
                self.reload()
            return
        if isinstance(m, IconPanel):
            if kind == "ip-cancel":
                self.close_menu()
            elif kind == "ip-apply":
                self._apply_icon(m)
            elif kind == "ip-reset":
                self.data.clear_app_icon(m.exe)
                self.host.icons_changed(m.exe)
                self.close_menu()
                self.reload()
            elif kind == "ip-style":
                m.style = key[1]
            elif kind == "ip-round":
                m.rounded = not m.rounded
            elif kind == "ip-crop" and self.mouse is not None:
                m.crop_drag = (key[1], self.mouse[0], self.mouse[1], m.crop)
            return
        if kind == "cm-name":
            m.focus = "name"
        elif kind == "cm-hex":
            m.focus = "hex"
            m.hex_field.end()
        elif kind == "cm-sw":
            self._pick_color(m, PALETTE[key[1]])
        elif kind == "cm-del":
            m.confirm = True
            m.focus = None
        elif kind == "cm-no":
            m.confirm = False
        elif kind == "cm-yes":
            self.data.delete_category(m.name)
            if self.filter == m.name:
                self.filter = None
            self.close_menu()
            self.reload()
        m2 = self.menu
        if isinstance(m2, CatMenu):
            m2.h = self._cat_menu_height(m2)
            m2.y = max(4, min(m2.y, CH - 4 - m2.h))

    def _pick_color(self, m: CatMenu, color: str) -> None:
        taken = {cat.color for cat in self.cats if cat.name != m.name}
        if color in taken:
            m.hex_error = "Colour in use"
            return
        m.hex_error = ""
        if m.name is not None:
            try:
                self.data.recolor_category(m.name, color)
            except EditError as err:
                m.hex_error = str(err)
                return
            self.reload()
        m.color = color
        m.hex_field.set(color)

    def _submit(self, m: CatMenu) -> None:
        if m.focus == "hex":
            try:
                color = normalise_hex(m.hex_field.text)
            except EditError as err:
                m.hex_error = str(err)
                return
            self._pick_color(m, color)
            if not m.hex_error:
                m.focus = None
            return
        text = m.name_field.text
        if m.name is None:
            if not m.color:
                m.hex_error = "Pick a colour"
                return
            try:
                self.data.create_category(text, m.color, m.exe)
            except EditError as err:
                if str(err) == "Colour in use" or str(err) == "Invalid code":
                    m.hex_error = str(err)
                else:
                    m.name_error = str(err)
                return
            self.close_menu()
            self.reload()
            return
        if not text.strip():
            m.focus = None
            return
        try:
            new = self.data.rename_category(m.name, text)
        except EditError as err:
            m.name_error = str(err)
            return
        if self.filter == m.name:
            self.filter = new
        self.close_menu()
        self.reload()
