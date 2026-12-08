"""Daily report (spec sections 8 and 10).

Runs only when asked for, separately from the always-on tracker. Days are local days; storage is
UTC. Categories are joined at report time, so recategorising an app changes past reports too.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

UNCATEGORISED = "Uncategorised"


@dataclass
class AppUsage:
    exe: str
    name: str
    category: str
    ms: int


@dataclass
class DailyReport:
    day: date
    screen_ms: int = 0
    media_ms: int = 0
    background_audio_ms: int = 0
    apps: list[AppUsage] = field(default_factory=list)

    @property
    def by_category(self) -> list[tuple[str, int]]:
        totals: dict[str, int] = {}
        for app in self.apps:
            totals[app.category] = totals.get(app.category, 0) + app.ms
        return sorted(totals.items(), key=lambda kv: -kv[1])

    @property
    def uncategorised(self) -> list[str]:
        return sorted(a.exe for a in self.apps if a.category == UNCATEGORISED)


def local_day_bounds(day: date) -> tuple[int, int]:
    start = datetime.combine(day, time())
    end = datetime.combine(day + timedelta(days=1), time())
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


def build_report(conn: sqlite3.Connection, day: date) -> DailyReport:
    start, end = local_day_bounds(day)
    rows = list(conn.execute(
        "SELECT start_utc, end_utc, exe, span_type, via FROM spans "
        "WHERE start_utc < ? AND end_utc > ?",
        (end, start),
    ))
    rows += _open_span_rows(conn)

    categories = {
        exe: (name, cat)
        for exe, name, cat in conn.execute("SELECT exe, display_name, category FROM categories")
    }
    report = DailyReport(day)
    per_app: dict[str, int] = {}
    for s, e, exe, span_type, via in rows:
        ms = min(e, end) - max(s, start)
        if ms <= 0:
            continue
        if span_type == "background_audio":
            report.background_audio_ms += ms
            continue
        report.screen_ms += ms
        if via == "media":
            report.media_ms += ms
        per_app[exe] = per_app.get(exe, 0) + ms

    for exe, ms in per_app.items():
        name, cat = categories.get(exe, (exe, UNCATEGORISED))
        report.apps.append(AppUsage(exe, name, cat, ms))
    report.apps.sort(key=lambda a: -a.ms)
    return report


def _open_span_rows(conn: sqlite3.Connection) -> list[tuple]:
    """The span still open in a running tracker, up to its last checkpoint."""
    meta = dict(conn.execute("SELECT key, value FROM meta WHERE key IN ('open_span', 'last_seen')"))
    if "open_span" not in meta or "last_seen" not in meta:
        return []
    span = json.loads(meta["open_span"])
    return [(span["start_utc"], int(meta["last_seen"]), span["exe"], "screen", span["via"])]


def format_duration(ms: int) -> str:
    if 0 < ms < 60_000:
        return f"{max(1, round(ms / 1000))} s"
    minutes = round(ms / 60_000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} m" if hours else f"{minutes} m"


def format_report(report: DailyReport, bar_width: int = 20) -> str:
    lines = [f"Screen time for {report.day:%A %d %B %Y}: {format_duration(report.screen_ms)}"]
    if report.media_ms:
        lines.append(f"  of which watching with no input: {format_duration(report.media_ms)}")
    lines.append("")

    def bars(items: list[tuple[str, int]]) -> None:
        top = max((ms for _, ms in items), default=0) or 1
        width = max((len(label) for label, _ in items), default=0)
        for label, ms in items:
            bar = "#" * max(1, round(bar_width * ms / top))
            lines.append(f"  {label:<{width}}  {format_duration(ms):>9}  {bar}")

    if report.apps:
        lines.append("By category")
        bars(report.by_category)
        lines.append("")
        lines.append("By app")
        bars([(a.name, a.ms) for a in report.apps])
        lines.append("")
    lines.append(f"Background audio (not in the total): {format_duration(report.background_audio_ms)}")
    if report.uncategorised:
        lines.append("")
        lines.append("Apps without a category: " + ", ".join(report.uncategorised))
    return "\n".join(lines)
