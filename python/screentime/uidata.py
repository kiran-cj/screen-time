"""Data for the Screen Time window: per-hour and per-day totals, averages, and category edits.

Plain SQLite and arithmetic, no Windows calls, so it is tested on any OS. The window process
opens its own connection to the tracker's database (WAL mode lets both work at once).

Terms used here:

* *active* time is screen time from spans (background audio is left out, as in the report).
* *idle* time is time the tracker spent in the IDLE state. It is drawn as a cap on each bar and
  has its own row, but it is never part of a total.
* Days are local days, as in :mod:`screentime.report`.
"""

from __future__ import annotations

import json
import re
import sqlite3
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from . import appnames, notrack

MIN_MS = 60_000
HOUR_MS = 60 * MIN_MS
AVERAGE_MIN_DAYS = 7
"""Averages appear once there are this many earlier days with data."""
AVERAGE_WINDOW_DAYS = 28
"""Averages use at most this many earlier days with data."""

IDLE_NAME = "Idle"
PALETTE = ["#E5534B", "#E0823D", "#D9B740", "#8CC152", "#3FB8B0",
           "#4AA3DF", "#6C7AE0", "#B06BD6", "#D65C9E", "#A1887F"]
"""The ten preset colours offered for categories."""

_HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")


class EditError(ValueError):
    """A category edit was refused; ``str(err)`` is the short message the window shows."""


# ---------------------------------------------------------------------------- values

@dataclass(frozen=True)
class Category:
    name: str
    color: str
    sort: int
    is_other: bool = False


@dataclass(frozen=True)
class AppIcon:
    """A custom icon (see the app_icons table)."""

    exe: str
    icon: bytes
    """64 px PNG."""
    source: bytes | None
    crop: str | None
    style: str
    rounded: bool


@dataclass
class AppRow:
    exe: str
    name: str
    category: str
    """Category name; uncategorised apps get the Other category's name."""
    ms: int
    uncategorised: bool = False


@dataclass
class Bucket:
    """One bar: an hour in Day view, a day in Week view."""

    start: datetime
    active_ms: int = 0
    idle_ms: int = 0
    by_category: dict[str, int] = field(default_factory=dict)
    by_app: dict[str, int] = field(default_factory=dict)
    """Active time per exe within this bar."""


@dataclass
class View:
    kind: str
    """``"day"`` or ``"week"``."""
    start: date
    buckets: list[Bucket]
    total_ms: int
    idle_ms: int
    by_category: dict[str, int]
    apps: list[AppRow]
    average_ms: int | None
    """Daily average from earlier days; None until there are enough of them."""
    compare_pct: int | None
    """Day: against the daily average. Week: time per day so far against the week before's."""
    per_day_ms: int | None = None
    """Week only: this week's total divided by the days it covers so far."""
    has_prev: bool = False
    has_next: bool = False

    @property
    def scale_ms(self) -> int | None:
        """Full length of a category line: the daily (or weekly) average, if there is one."""
        if self.average_ms is None:
            return None
        return self.average_ms * (7 if self.kind == "week" else 1)


# ---------------------------------------------------------------------------- helpers

def day_start(day: date) -> datetime:
    return datetime.combine(day, time())


def to_ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def week_start(day: date) -> date:
    """Weeks start on Monday."""
    return day - timedelta(days=day.weekday())


def normalise_hex(text: str) -> str:
    """``'3fb8b0'`` or ``'#3FB8B0'`` -> ``'#3FB8B0'``; raises :class:`EditError` otherwise."""
    match = _HEX.match(text.strip())
    if not match:
        raise EditError("Invalid code")
    return "#" + match.group(1).upper()


def format_app_time(ms: int, short_ms: int = 2 * MIN_MS) -> str:
    """Like :func:`format_minutes`, but under ``short_ms`` with seconds: ``1m 35s``, ``42s``."""
    if ms >= short_ms:
        return format_minutes(ms)
    seconds = round(ms / 1000)
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes}m {seconds}s" if minutes else f"{seconds}s"


def format_minutes(ms: int) -> str:
    """``2h 5m``, ``45m``, ``0m``: no leading zero on the minutes."""
    minutes = round(ms / MIN_MS)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


# ---------------------------------------------------------------------------- data

class UiData:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.conn.execute("PRAGMA busy_timeout = 2000")

    # ------------------------------------------------------------ categories

    def categories(self) -> list[Category]:
        """All categories in display order. Adds a definition for any category name that apps
        use but that has none yet (from older databases), with a free colour."""
        self._adopt_unknown_categories()
        rows = self.conn.execute(
            "SELECT name, color, sort, is_other FROM category_defs ORDER BY sort, name"
        ).fetchall()
        return [Category(n, c, s, bool(o)) for n, c, s, o in rows]

    def other(self) -> Category:
        for cat in self.categories():
            if cat.is_other:
                return cat
        raise RuntimeError("category_defs has no Other row")

    def free_colors(self) -> list[str]:
        used = {c for (c,) in self.conn.execute("SELECT color FROM category_defs")}
        return [c for c in PALETTE if c not in used]

    def _adopt_unknown_categories(self) -> None:
        unknown = [n for (n,) in self.conn.execute(
            "SELECT DISTINCT category FROM categories "
            "WHERE category NOT IN (SELECT name FROM category_defs)")]
        if not unknown:
            return
        with _Tx(self.conn):
            top = self.conn.execute("SELECT COALESCE(MAX(sort), 0) FROM category_defs").fetchone()[0]
            for i, name in enumerate(unknown, 1):
                colors = self.free_colors()
                color = colors[0] if colors else self._fallback_color()
                self.conn.execute(
                    "INSERT INTO category_defs (name, color, sort) VALUES (?, ?, ?)", (name, color, top + i))

    def _fallback_color(self) -> str:
        used = {c for (c,) in self.conn.execute("SELECT color FROM category_defs")}
        value = 0x404040
        while f"#{value:06X}" in used:
            value += 0x010101
        return f"#{value:06X}"

    def _check_name(self, name: str, current: str | None = None) -> str:
        name = " ".join(name.split())
        if not name:
            raise EditError("Name needed")
        if name.lower() == IDLE_NAME.lower():
            raise EditError("Name in use")
        clash = self.conn.execute(
            "SELECT name FROM category_defs WHERE lower(name) = lower(?)", (name,)).fetchone()
        if clash and clash[0] != current:
            raise EditError("Name in use")
        return name

    def _check_color(self, text: str, current: str | None = None) -> str:
        color = normalise_hex(text)
        owner = self.conn.execute("SELECT name FROM category_defs WHERE color = ?", (color,)).fetchone()
        if owner and owner[0] != current:
            raise EditError("Colour in use")
        return color

    def rename_category(self, old: str, new: str) -> str:
        new = self._check_name(new, current=old)
        if new == old:
            return new
        with _Tx(self.conn):
            self.conn.execute("UPDATE category_defs SET name = ? WHERE name = ?", (new, old))
            self.conn.execute("UPDATE categories SET category = ? WHERE category = ?", (new, old))
        return new

    def recolor_category(self, name: str, color: str) -> str:
        color = self._check_color(color, current=name)
        self.conn.execute("UPDATE category_defs SET color = ? WHERE name = ?", (color, name))
        return color

    def create_category(self, name: str, color: str, exe: str | None = None) -> Category:
        """Add a category just above Other and, if given, move ``exe`` into it."""
        name = self._check_name(name)
        color = self._check_color(color)
        with _Tx(self.conn):
            other_sort = self.conn.execute(
                "SELECT sort FROM category_defs WHERE is_other = 1").fetchone()[0]
            self.conn.execute("UPDATE category_defs SET sort = sort + 1 WHERE sort >= ?", (other_sort,))
            self.conn.execute(
                "INSERT INTO category_defs (name, color, sort) VALUES (?, ?, ?)", (name, color, other_sort))
            if exe:
                self._assign(exe, name)
        return Category(name, color, other_sort)

    def delete_category(self, name: str) -> None:
        """Delete a category; its apps move to Other. Other itself cannot be deleted."""
        row = self.conn.execute("SELECT is_other FROM category_defs WHERE name = ?", (name,)).fetchone()
        if row is None:
            return
        if row[0]:
            raise EditError("Other can't be deleted")
        other = self.other().name
        with _Tx(self.conn):
            self.conn.execute("UPDATE categories SET category = ? WHERE category = ?", (other, name))
            self.conn.execute("DELETE FROM category_defs WHERE name = ?", (name,))

    def reorder_categories(self, names: list[str]) -> None:
        known = [c.name for c in self.categories()]
        order = [n for n in names if n in known] + [n for n in known if n not in names]
        with _Tx(self.conn):
            for i, name in enumerate(order, 1):
                self.conn.execute("UPDATE category_defs SET sort = ? WHERE name = ?", (i, name))

    def assign_app(self, exe: str, category: str) -> None:
        with _Tx(self.conn):
            self._assign(exe, category)

    def _assign(self, exe: str, category: str) -> None:
        exists = self.conn.execute("SELECT 1 FROM category_defs WHERE name = ?", (category,)).fetchone()
        if not exists:
            raise EditError("No such category")
        self.conn.execute(
            "INSERT INTO categories (exe, display_name, category) VALUES (?, ?, ?) "
            "ON CONFLICT(exe) DO UPDATE SET category = excluded.category",
            (exe, exe, category),
        )

    # ----------------------------------------------------------- not tracked

    def not_tracked(self) -> notrack.NotTracked:
        return notrack.load(self.conn)

    def dont_track(self, exe: str) -> None:
        """Do Not Track from the app menu: the app joins the Not tracked list from now on."""
        notrack.add_app(self.conn, exe)

    def track_again(self, key: str) -> None:
        """The × on a Not tracked row: a built-in group key or an app's exe."""
        notrack.remove(self.conn, key)

    def app_names(self) -> dict[str, str]:
        return appnames.names(self.conn)

    def rename_app(self, exe: str, name: str) -> str:
        """Show ``exe`` as ``name`` everywhere; an empty name goes back to the automatic one.
        Returns the name now shown."""
        name = " ".join(name.split())[: appnames.MAX_NAME]
        self.conn.execute(
            "INSERT INTO app_names (exe, custom_name) VALUES (?, ?) "
            "ON CONFLICT(exe) DO UPDATE SET custom_name = excluded.custom_name",
            (exe, name or None))
        return appnames.display_name(self.conn, exe)

    def apps_needing_names(self) -> list[tuple[str, str]]:
        """(exe, path) of apps with a known path but no automatic name read yet."""
        return list(self.conn.execute(
            "SELECT p.exe, p.path FROM app_paths p LEFT JOIN app_names n ON n.exe = p.exe "
            "WHERE n.auto_name IS NULL"))

    def set_auto_name(self, exe: str, name: str) -> None:
        self.conn.execute(
            "INSERT INTO app_names (exe, auto_name) VALUES (?, ?) "
            "ON CONFLICT(exe) DO UPDATE SET auto_name = excluded.auto_name", (exe, name))

    def app_path(self, exe: str) -> str | None:
        row = self.conn.execute("SELECT path FROM app_paths WHERE exe = ?", (exe,)).fetchone()
        return row[0] if row else None

    # ---------------------------------------------------------- custom icons

    def app_icon(self, exe: str) -> AppIcon | None:
        """The custom icon set for ``exe`` in the window, if any."""
        try:
            row = self.conn.execute(
                "SELECT icon, source, crop, style, rounded FROM app_icons WHERE exe = ?", (exe,)).fetchone()
        except sqlite3.OperationalError:  # an older database without the table
            return None
        if row is None:
            return None
        return AppIcon(exe, bytes(row[0]), bytes(row[1]) if row[1] is not None else None, row[2], row[3],
                       bool(row[4]))

    def custom_icon_exes(self) -> set[str]:
        try:
            return {r[0] for r in self.conn.execute("SELECT exe FROM app_icons")}
        except sqlite3.OperationalError:
            return set()

    def set_app_icon(self, icon: AppIcon) -> None:
        self.conn.execute(
            "INSERT INTO app_icons (exe, icon, source, crop, style, rounded) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(exe) DO UPDATE SET icon = excluded.icon, source = excluded.source, "
            "crop = excluded.crop, style = excluded.style, rounded = excluded.rounded",
            (icon.exe, icon.icon, icon.source, icon.crop, icon.style, int(icon.rounded)))

    def clear_app_icon(self, exe: str) -> None:
        """Back to the app's own icon."""
        self.conn.execute("DELETE FROM app_icons WHERE exe = ?", (exe,))

    # ------------------------------------------------------------- settings

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    @property
    def paused(self) -> bool:
        return self.get_setting("paused") == "1"

    # ----------------------------------------------------------------- views

    def first_day(self) -> date | None:
        row = self.conn.execute("SELECT MIN(start_utc) FROM spans WHERE span_type = 'screen'").fetchone()
        if row[0] is None:
            return None
        return datetime.fromtimestamp(row[0] / 1000).date()

    def day_view(self, day: date, now_ms: int, today: date | None = None) -> View:
        today = today or date.today()
        start = day_start(day)
        bounds = [start + timedelta(hours=h) for h in range(25)]
        buckets, apps = self._fill(bounds, now_ms)
        total = sum(b.active_ms for b in buckets)
        average = self.daily_average(day, now_ms)
        compare = _pct(total, average)
        first = self.first_day()
        return View("day", day, buckets, total, sum(b.idle_ms for b in buckets),
                    _merge(buckets), apps, average, compare,
                    has_prev=first is not None and day > first, has_next=day < today)

    def week_view(self, monday: date, now_ms: int, today: date | None = None) -> View:
        today = today or date.today()
        monday = week_start(monday)
        bounds = [day_start(monday + timedelta(days=d)) for d in range(8)]
        buckets, apps = self._fill(bounds, now_ms)
        total = sum(b.active_ms for b in buckets)
        prev_bounds = [day_start(monday - timedelta(days=7)), bounds[0]]
        prev_total = self._fill(prev_bounds, now_ms)[0][0].active_ms
        days_covered = max(1, min(7, (today - monday).days + 1))
        first = self.first_day()
        return View("week", monday, buckets, total, sum(b.idle_ms for b in buckets),
                    _merge(buckets), apps, self.daily_average(monday, now_ms),
                    _pct(total * 7 // days_covered, prev_total) if prev_total else None,
                    per_day_ms=total // days_covered,
                    has_prev=first is not None and monday > week_start(first),
                    has_next=monday + timedelta(days=7) <= today)

    def daily_average(self, before: date, now_ms: int) -> int | None:
        """Mean screen time over earlier days that have any, once there are enough of them."""
        since = before - timedelta(days=AVERAGE_WINDOW_DAYS * 3)
        bounds = [day_start(since + timedelta(days=d)) for d in range((before - since).days + 1)]
        totals = [b.active_ms for b in self._fill(bounds, now_ms)[0] if b.active_ms > 0]
        totals = totals[-AVERAGE_WINDOW_DAYS:]
        if len(totals) < AVERAGE_MIN_DAYS:
            return None
        return sum(totals) // len(totals)

    # ------------------------------------------------------------- internals

    def _fill(self, bounds: list[datetime], now_ms: int) -> tuple[list[Bucket], list[AppRow]]:
        """Split spans and idle periods into the buckets between consecutive ``bounds``."""
        edges = [to_ms(b) for b in bounds]
        buckets = [Bucket(b) for b in bounds[:-1]]
        lo, hi = edges[0], edges[-1]
        names, cats = self._app_categories()
        other = self.other().name
        per_app: dict[str, int] = {}

        for s, e, exe in self._screen_rows(lo, hi):
            cat = cats.get(exe, other)
            for i, ms in _overlaps(edges, s, e):
                bucket = buckets[i]
                bucket.active_ms += ms
                bucket.by_category[cat] = bucket.by_category.get(cat, 0) + ms
                bucket.by_app[exe] = bucket.by_app.get(exe, 0) + ms
                per_app[exe] = per_app.get(exe, 0) + ms

        for s, e in self._idle_periods(lo, hi, now_ms):
            for i, ms in _overlaps(edges, s, e):
                buckets[i].idle_ms += ms

        apps = [AppRow(exe, names.get(exe, exe), cats.get(exe, other), ms, exe not in cats)
                for exe, ms in per_app.items()]
        apps.sort(key=lambda a: (-a.ms, a.name.lower()))
        return buckets, apps

    def _app_categories(self) -> tuple[dict[str, str], dict[str, str]]:
        names, cats = appnames.names(self.conn), {}
        known = {c.name for c in self.categories()}
        for exe, cat in self.conn.execute("SELECT exe, category FROM categories"):
            if cat in known:
                cats[exe] = cat
        return names, cats

    def _screen_rows(self, lo: int, hi: int) -> list[tuple[int, int, str]]:
        rows = list(self.conn.execute(
            "SELECT start_utc, end_utc, exe FROM spans "
            "WHERE span_type = 'screen' AND start_utc < ? AND end_utc > ?", (hi, lo)))
        meta = dict(self.conn.execute(
            "SELECT key, value FROM meta WHERE key IN ('open_span', 'last_seen')"))
        if "open_span" in meta and "last_seen" in meta:
            span = json.loads(meta["open_span"])
            rows.append((span["start_utc"], int(meta["last_seen"]), span["exe"]))
        return rows

    def _idle_periods(self, lo: int, hi: int, now_ms: int) -> list[tuple[int, int]]:
        """Periods spent in IDLE, from the state log. A period still open ends at ``now_ms``."""
        before = self.conn.execute(
            "SELECT at_utc, to_state FROM state_log WHERE at_utc < ? ORDER BY at_utc DESC, id DESC LIMIT 1",
            (lo,)).fetchone()
        rows = self.conn.execute(
            "SELECT at_utc, to_state FROM state_log WHERE at_utc >= ? AND at_utc < ? ORDER BY at_utc, id",
            (lo, hi)).fetchall()
        periods = []
        idle_since = lo if before and before[1] == "IDLE" else None
        for at, state in rows:
            if state == "IDLE":
                if idle_since is None:
                    idle_since = at
            elif idle_since is not None:
                periods.append((idle_since, at))
                idle_since = None
        if idle_since is not None and self.get_setting("state") == "IDLE":
            periods.append((idle_since, min(hi, now_ms)))
        return periods


def _overlaps(edges: list[int], s: int, e: int):
    """(bucket index, overlap ms) for each bucket that ``[s, e)`` touches."""
    i = max(0, bisect_right(edges, s) - 1)
    while i < len(edges) - 1 and edges[i] < e:
        ms = min(e, edges[i + 1]) - max(s, edges[i])
        if ms > 0:
            yield i, ms
        i += 1


def _merge(buckets: list[Bucket]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for b in buckets:
        for cat, ms in b.by_category.items():
            totals[cat] = totals.get(cat, 0) + ms
    return totals


def _pct(value: int, base: int | None) -> int | None:
    if not base:
        return None
    return round((value - base) * 100 / base)


class _Tx:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.outer = conn.in_transaction

    def __enter__(self) -> None:
        if not self.outer:
            self.conn.execute("BEGIN IMMEDIATE")

    def __exit__(self, exc_type, exc, tb) -> None:
        if not self.outer:
            self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
