"""A made-up database and offscreen renders of the window, for tests and README screenshots.

    python -m screentime.demo out_folder     writes demo.db and a few PNGs (needs Pillow)
"""

from __future__ import annotations

import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from .storage import Storage
from .tracker import Reason, Span, State, StateChange

APPS = [
    ("code.exe", 0.30), ("chrome.exe", 0.26), ("windowsterminal.exe", 0.12), ("winword.exe", 0.08),
    ("discord.exe", 0.06), ("spotify.exe", 0.04), ("obsidian.exe", 0.05), ("explorer.exe", 0.03),
    ("excel.exe", 0.03), ("vlc.exe", 0.03), ("zettlr.exe", 0.04),
]
WORK_HOURS = [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 20, 21, 22]


def _ms(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def make_demo_db(path: Path, today: date, now: datetime, days: int = 21, seed: int = 7) -> None:
    """Fill ``path`` with ``days`` days of plausible use, up to ``now`` on ``today``."""
    rng = random.Random(seed)
    store = Storage(path)
    names, weights = zip(*APPS, strict=True)
    for back in range(days, -1, -1):
        day = today - timedelta(days=back)
        weekend = day.weekday() >= 5
        for hour in WORK_HOURS:
            if weekend and rng.random() < 0.5:
                continue
            start = datetime.combine(day, datetime.min.time()) + timedelta(hours=hour)
            if start >= now:
                break
            t = start + timedelta(minutes=rng.randint(0, 12))
            end_hour = min(start + timedelta(hours=1), now)
            while t < end_hour - timedelta(minutes=2):
                length = timedelta(minutes=rng.randint(3, 22))
                stop = min(t + length, end_hour)
                if rng.random() < 0.18:
                    # An idle stretch: no screen span, logged in the state log.
                    store.add_state(StateChange(_ms(t), State.ACTIVE, State.IDLE, Reason.IDLE_TIMEOUT))
                    store.add_state(StateChange(_ms(stop), State.IDLE, State.ACTIVE, Reason.INPUT_RESUMED))
                else:
                    exe = rng.choices(names, weights)[0]
                    store.add_span(Span(_ms(t), _ms(stop), exe))
                t = stop + timedelta(minutes=rng.randint(0, 3))
    store.flush(_ms(now), None, State.ACTIVE)
    store.close()


class FakeHost:
    """A stand-in for the Win32 window."""

    def __init__(self, now: datetime, running: bool = True, db: str = "") -> None:
        self.now = now
        self.running = running
        self.autostart = True
        self.db = db or r"C:\Users\you\AppData\Local\ScreenTime\screentime.db"
        self.invalidated = 0
        self.cursor = "arrow"
        self.pause_requests = 0
        from .updates import UpdateState

        self.update = UpdateState()
        self.update_requests: list[str] = []
        self.installable = True
        self.opened: list[str] = []
        from .winsize import Screen

        self.screen = Screen("demo", 1920, 1032, 1.0, 16, 39)
        """A 1080p monitor at 100%: Auto is 100% there."""
        self.sizes: dict[str, str] = {}
        self.icons_reset: list[str] = []
        self.not_tracked_changes = 0

    def now_ms(self) -> int:
        return _ms(self.now)

    def invalidate(self) -> None:
        self.invalidated += 1

    def tracker_running(self) -> bool:
        return self.running

    def toggle_pause(self) -> None:
        self.pause_requests += 1

    def autostart_enabled(self) -> bool:
        return self.autostart

    def set_autostart(self, on: bool) -> None:
        self.autostart = on

    def db_path(self) -> str:
        return self.db

    def theme_changed(self, theme) -> None:
        pass

    def set_cursor(self, name: str) -> None:
        self.cursor = name

    def update_state(self):
        return self.update

    def update_request(self, what: str) -> None:
        self.update_requests.append(what)

    def can_install(self) -> bool:
        return self.installable

    def open_url(self, url: str) -> None:
        self.opened.append(url)

    def open_data_folder(self) -> None:
        self.opened.append("data-folder")

    def window_size(self):
        from . import winsize
        from .view import CH, CW

        return winsize.info(self, self.screen, CW, CH)

    def set_window_size(self, action: str) -> None:
        from . import winsize
        from .view import CH, CW

        winsize.change(self, self.screen, CW, CH, action)

    def icons_changed(self, exe: str) -> None:
        self.icons_reset.append(exe)

    def not_tracked_changed(self) -> None:
        self.not_tracked_changes += 1

    debug_size: int | None = None
    debug_requests: list[str] = []

    def debug_log(self, what: str) -> None:
        self.debug_requests = [*self.debug_requests, what]

    def debug_log_size(self) -> int | None:
        return self.debug_size

    def open_debug_log(self) -> None:
        self.opened.append("debug-log")

    def show_debug_folder(self) -> None:
        self.opened.append("debug-folder")

    # Where the window keeps the size you chose (the real one uses the database).
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        return self.sizes.get(key, default)

    def set_setting(self, key: str, value: str) -> None:
        self.sizes[key] = value


def demo_icons() -> dict:
    """Simple stand-in app icons drawn with Pillow."""
    from PIL import Image, ImageDraw

    def make(bg, draw_fn):
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([4, 4, 60, 60], radius=12, fill=bg)
        draw_fn(d)
        return img

    return {
        "code.exe": make("#2F78C4", lambda d: d.line([(40, 16), (22, 32), (40, 48)], fill="white", width=6)),
        "chrome.exe": make("#F1F1F1", lambda d: (d.ellipse([12, 12, 52, 52], fill="#E04A3A"),
                                                  d.ellipse([23, 23, 41, 41], fill="#3A7EE0",
                                                            outline="white", width=3))),
        "windowsterminal.exe": make("#3A3A3A", lambda d: (
            d.line([(16, 20), (28, 32), (16, 44)], fill="#DDDDDD", width=5),
            d.line([(32, 44), (48, 44)], fill="#DDDDDD", width=5))),
        "winword.exe": make("#2B5797", lambda d: d.line([(16, 20), (24, 44), (32, 26), (40, 44), (48, 20)],
                                                        fill="white", width=5)),
        "discord.exe": make("#5865F2", lambda d: d.ellipse([18, 22, 46, 44], fill="white")),
        "spotify.exe": make("#1DB954", lambda d: d.arc([16, 18, 48, 46], 200, 340, fill="black", width=5)),
        "explorer.exe": make("#E8B43A", lambda d: d.rectangle([14, 24, 50, 46], fill="#F6D27A")),
        "excel.exe": make("#1D6F42", lambda d: (d.line([(20, 20), (44, 44)], fill="white", width=6),
                                                 d.line([(44, 20), (20, 44)], fill="white", width=6))),
        "vlc.exe": make("#F07F16", lambda d: d.polygon([(32, 14), (48, 50), (16, 50)], fill="white")),
    }


def render(view, path: Path, scale: float = 2.0) -> None:
    from .gfx import PilCanvas
    from .view import CH, CW

    icons = demo_icons()
    for exe in view.data.custom_icon_exes():  # icons set in the window win, as in the real one
        from PIL import Image

        from . import iconimage

        icon = iconimage.decode_png(view.data.app_icon(exe).icon)
        icons[exe] = Image.frombytes("RGBA", (icon.width, icon.height), icon.data)
    canvas = PilCanvas(CW, CH, scale=scale, icons=icons)
    view.paint(canvas)
    canvas.save(path)


def main(argv: list[str]) -> int:
    from .uidata import UiData
    from .view import ScreenTimeView

    out = Path(argv[0] if argv else "demo-out")
    out.mkdir(parents=True, exist_ok=True)
    db = out / "demo.db"
    if db.exists():
        db.unlink()
    today = date(2026, 12, 15)
    now = datetime(2026, 12, 15, 16, 2)
    make_demo_db(db, today, now)
    store = Storage(db)
    host = FakeHost(now)
    clock = [0.0]
    view = ScreenTimeView(UiData(store.conn), host, clock=lambda: clock[0], today=lambda: today, seed=1)
    view.reload()
    render(view, out / "day.png")
    view.set_kind("week")
    clock[0] += 1000
    render(view, out / "week.png")
    store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
