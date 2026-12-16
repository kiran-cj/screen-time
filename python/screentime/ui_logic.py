"""Pure helpers for the Screen Time window: colours, themes, easing, text effects, gestures.

Nothing here touches Windows, so all of it is tested on any OS.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta

# ---------------------------------------------------------------------------- colours


def hex_rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def rgb_hex(r: float, g: float, b: float) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, round(v))) for v in (r, g, b))


def mix(a: str, b: str, t: float) -> str:
    """``a`` moved ``t`` of the way towards ``b``."""
    ra, ga, ba = hex_rgb(a)
    rb, gb, bb = hex_rgb(b)
    return rgb_hex(ra + (rb - ra) * t, ga + (gb - ga) * t, ba + (bb - ba) * t)


def toned(color: str) -> str:
    """The quieter version of a category colour used by the light theme."""
    r, g, b = hex_rgb(mix(color, "#8F8F8F", 0.35))
    return rgb_hex(r * 0.88, g * 0.88, b * 0.88)


@dataclass(frozen=True)
class Theme:
    name: str
    bg: str
    line: str
    """Faint separators and grid lines (already blended with the background)."""
    t1: str
    t2: str
    t3: str
    acc: str
    off: str
    """Empty tracks, hover and selection backgrounds."""
    bar: str
    idle: str
    hover: str
    """The thin outline that appears around a control under the mouse."""
    pop: str
    seg: str
    seg_on: str
    seg_on_text: str
    caption: str
    shadow: float
    red: str = "#E5534B"
    green: str = "#5FBF74"
    yellow: str = "#E3B341"

    def cat(self, color: str) -> str:
        """A category colour as this theme shows it."""
        return color if self.name == "dark" else toned(color)

    @property
    def disabled(self) -> str:
        return mix(self.t3, self.bg, 0.5)


DARK = Theme(
    name="dark", bg="#2B2B2B", line=mix("#2B2B2B", "#E6E6E6", 0.07), t1="#E6E6E6", t2="#A3A3A3",
    t3="#6B6B6B", acc="#F2B84B", off="#3D3D3D", bar="#9B9B9B", idle="#5E5E5E",
    hover=mix("#2B2B2B", "#E6E6E6", 0.22), pop="#363636", seg="#1E1E1E", seg_on="#4A4A4A",
    seg_on_text="#F2F2F2", caption="#1F1F1F", shadow=0.35,
)
LIGHT = Theme(
    name="light", bg="#E4E3DF", line=mix("#E4E3DF", "#282828", 0.09), t1="#2E2E2E", t2="#5F5F5F",
    t3="#8C8C8C", acc="#9A6A12", off="#D3D1CC", bar="#8F8D88", idle="#B3B1AC",
    hover=mix("#E4E3DF", "#282828", 0.28), pop="#F0EFEB", seg="#CFCDC8", seg_on="#FBFAF7",
    seg_on_text="#222222", caption="#D4D2CD", shadow=0.12,
)
THEMES = {"dark": DARK, "light": LIGHT}


# ---------------------------------------------------------------------------- motion


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else hi if v > hi else v


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def ease_out(t: float) -> float:
    t = clamp(t)
    return 1 - (1 - t) ** 3


def ease_in_out(t: float) -> float:
    t = clamp(t)
    return 4 * t * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


class Anim:
    """A value that moves from 0 to 1 over ``duration`` ms after :meth:`start`."""

    def __init__(self, duration: float) -> None:
        self.duration = duration
        self.t0: float | None = None

    def start(self, now: float) -> None:
        self.t0 = now

    def stop(self) -> None:
        self.t0 = None

    def progress(self, now: float) -> float:
        if self.t0 is None:
            return 1.0
        return clamp((now - self.t0) / self.duration)

    def running(self, now: float) -> bool:
        return self.t0 is not None and now - self.t0 < self.duration


# ---------------------------------------------------------------------------- text effects


def decipher(target: str, progress: float, seed: int) -> str:
    """``target`` with its digits still scrambled, settling left to right as progress -> 1.

    Letters, spaces and punctuation stay put, so ``2h 5m`` never jumps around while it settles.
    """
    if progress >= 1:
        return target
    rng = random.Random(seed)
    digits = [i for i, ch in enumerate(target) if ch.isdigit()]
    out = list(target)
    for k, i in enumerate(digits):
        settle_at = (k + 1) / (len(digits) + 1)
        if progress < settle_at:
            out[i] = str(rng.randrange(10))
        else:
            rng.randrange(10)  # keep later digits stable from frame to frame
    return "".join(out)


def scramble(target: str, seed: int) -> str:
    """Every digit replaced by a random one (the disco)."""
    return decipher(target, 0.0, seed)


# ---------------------------------------------------------------------------- gestures


class SweepDetector:
    """Spots the mouse sweeping back and forth over the chart for ``hold_ms``.

    A sweep is a change of direction after at least ``min_travel`` px of movement. Sweeps must
    keep coming, no more than ``max_gap_ms`` apart, for the whole ``hold_ms``.
    """

    def __init__(self, hold_ms: float = 5000, max_gap_ms: float = 900, min_travel: float = 30) -> None:
        self.hold_ms = hold_ms
        self.max_gap_ms = max_gap_ms
        self.min_travel = min_travel
        self.reset()

    def reset(self) -> None:
        self._x: float | None = None
        self._dir = 0
        self._travel = 0.0
        self._run_start: float | None = None
        self._last_turn: float | None = None

    def feed(self, t: float, x: float) -> bool:
        """Record a mouse position; True when the gesture is complete (then it starts over)."""
        if self._last_turn is not None and t - self._last_turn > self.max_gap_ms:
            self._run_start = None
            self._last_turn = None
        if self._x is None:
            self._x = x
            return False
        dx = x - self._x
        self._x = x
        if dx == 0:
            return False
        d = 1 if dx > 0 else -1
        if d == self._dir:
            self._travel += abs(dx)
            return False
        turned = self._dir != 0 and self._travel >= self.min_travel
        self._dir = d
        self._travel = abs(dx)
        if not turned:
            return False
        if self._run_start is None:
            self._run_start = t
        self._last_turn = t
        if t - self._run_start >= self.hold_ms:
            self.reset()
            return True
        return False


# ---------------------------------------------------------------------------- text field


class TextField:
    """A one-line edit buffer with a caret: what the category name and Hex boxes need."""

    def __init__(self, text: str = "", max_len: int = 24) -> None:
        self.text = text
        self.caret = len(text)
        self.max_len = max_len

    def set(self, text: str) -> None:
        self.text = text[: self.max_len]
        self.caret = len(self.text)

    def insert(self, chars: str) -> None:
        chars = "".join(ch for ch in chars if ch.isprintable())
        room = self.max_len - len(self.text)
        chars = chars[:room]
        self.text = self.text[: self.caret] + chars + self.text[self.caret:]
        self.caret += len(chars)

    def backspace(self) -> None:
        if self.caret:
            self.text = self.text[: self.caret - 1] + self.text[self.caret:]
            self.caret -= 1

    def delete(self) -> None:
        self.text = self.text[: self.caret] + self.text[self.caret + 1:]

    def left(self) -> None:
        self.caret = max(0, self.caret - 1)

    def right(self) -> None:
        self.caret = min(len(self.text), self.caret + 1)

    def home(self) -> None:
        self.caret = 0

    def end(self) -> None:
        self.caret = len(self.text)


# ---------------------------------------------------------------------------- icon


ICON_ACCENT = (0xF2, 0xB8, 0x4B)
"""The checker icon's colour (tray, window and ScreenTime.exe)."""


def checker_pixels(size: int) -> list[bool]:
    """Which pixels are lit: a 3 x 3 checker with the corners and centre filled."""
    margin = max(1, size // 8)
    cell = (size - 2 * margin) / 3
    lit = []
    for y in range(size):
        for x in range(size):
            cx, cy = (x - margin) / cell, (y - margin) / cell
            inside = 0 <= cx < 3 and 0 <= cy < 3
            lit.append(inside and (int(cx) + int(cy)) % 2 == 0)
    return lit


# ---------------------------------------------------------------------------- labels


def day_label(day: date, today: date) -> str:
    """``Today, Tue 15 Dec``, ``Yesterday, Mon 14 Dec``, ``Sun 13 Dec`` (plus the year if old)."""
    text = f"{day:%a} {day.day} {day:%b}"
    if day.year != today.year:
        text += f" {day.year}"
    if day == today:
        return "Today, " + text
    if day == today - timedelta(days=1):
        return "Yesterday, " + text
    return text


def week_label(monday: date, today: date) -> str:
    """``8 – 14 Dec``, ``29 Dec – 4 Jan``; ``This week, ...`` for the current one."""
    sunday = monday + timedelta(days=6)
    if monday.month == sunday.month:
        text = f"{monday.day} – {sunday.day} {sunday:%b}"
    else:
        text = f"{monday.day} {monday:%b} – {sunday.day} {sunday:%b}"
    if sunday.year != today.year:
        text += f" {sunday.year}"
    if monday <= today <= sunday:
        return "This week, " + text
    return text


def nice_hours(max_ms: int) -> int:
    """Top of the week chart in hours: an even number that fits the tallest bar."""
    hours = max_ms / 3_600_000
    top = 2
    while top < hours:
        top += 2
    return top


class TrackerWatch:
    """Whether the tracker the window was opened alongside has gone (CJ, Dec 16): when it is
    killed (End task, a crash), the window closes too. A window opened with no tracker running
    stays open and shows "Tracker not running" until one starts and stops again."""

    def __init__(self) -> None:
        self.seen = False

    def lost(self, running: bool) -> bool:
        """Feed it whether the tracker is running now; True once a tracker that was seen is gone."""
        if running:
            self.seen = True
            return False
        return self.seen
