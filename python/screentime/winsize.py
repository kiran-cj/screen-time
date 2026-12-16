"""How big the window is drawn: Auto (sized to the screen) or a size you chose, kept per monitor.

Everything is a *scale*: device pixels per logical pixel, so 1.0 is the 380 x 496 design size
and 1.5 is what Windows' own 150% display scaling gives. The window redraws everything at that
scale (fonts, shapes, icons), so a bigger window has the same layout, never extra empty space.

* **Auto** picks the largest 25% step at which the window is at most about half the screen's
  height and 40% of its width (the smaller of the two, so portrait and ultrawide screens behave),
  never below Windows' own scaling for that monitor and never bigger than fits on it.
* **Your size** (Settings − / +, Ctrl + scroll, Ctrl + = / Ctrl + -) is saved for the monitor it
  was set on; other monitors stay on Auto. Clicking Auto (or Ctrl + 0) forgets it.

Platform-free: ``window.py`` measures the monitor and passes a :class:`Screen`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

STEP = 0.25
MIN_SCALE = 1.0
MAX_SCALE = 4.0
AUTO_HEIGHT = 0.5
"""Auto keeps the window's content at most this share of the screen's usable height..."""
AUTO_WIDTH = 0.4
"""...and this share of its usable width."""
SETTING_PREFIX = "ui_size:"


class Settings(Protocol):
    def get_setting(self, key: str, default: str | None = None) -> str | None: ...
    def set_setting(self, key: str, value: str) -> None: ...


@dataclass(frozen=True)
class Screen:
    """The monitor the window is on, in device pixels."""

    key: str
    """Which monitor, as saved with your size (device name and resolution)."""
    work_w: int
    work_h: int
    """The usable area: the monitor less the taskbar."""
    dpi_scale: float
    """Windows' display scaling for this monitor, e.g. 1.5 for 150%."""
    frame_w: int = 0
    frame_h: int = 0
    """What the border and title bar add to the content, at this monitor's DPI."""


@dataclass(frozen=True)
class SizeInfo:
    """What the Settings row shows."""

    auto: bool
    percent: int
    can_smaller: bool
    can_bigger: bool


def _snap_down(v: float) -> float:
    return math.floor(v / STEP + 1e-9) * STEP


def fit_scale(screen: Screen, cw: float, ch: float) -> float:
    """The largest step at which the whole window (frame included) fits in the usable area."""
    s = min((screen.work_w - screen.frame_w) / cw, (screen.work_h - screen.frame_h) / ch)
    return min(MAX_SCALE, _snap_down(s))


def auto_scale(screen: Screen, cw: float, ch: float) -> float:
    want = _snap_down(min(AUTO_HEIGHT * screen.work_h / ch, AUTO_WIDTH * screen.work_w / cw))
    fit = fit_scale(screen, cw, ch)
    # Windows' own scaling is the floor, even on a screen too small for it (as before Auto).
    return max(screen.dpi_scale, min(want, fit))


def _limits(screen: Screen, cw: float, ch: float) -> tuple[float, float]:
    lo = min(MIN_SCALE, screen.dpi_scale)
    return lo, max(lo, fit_scale(screen, cw, ch))


def _saved(settings: Settings, screen: Screen) -> float | None:
    raw = settings.get_setting(SETTING_PREFIX + screen.key)
    try:
        value = float(raw) if raw else None
    except ValueError:
        return None
    return value if value and math.isfinite(value) else None


def current_scale(settings: Settings, screen: Screen, cw: float, ch: float) -> float:
    saved = _saved(settings, screen)
    if saved is None:
        return auto_scale(screen, cw, ch)
    lo, hi = _limits(screen, cw, ch)
    return min(hi, max(lo, saved))


def _next(scale: float, direction: int, lo: float, hi: float) -> float | None:
    if direction > 0:
        target = _snap_down(scale) + STEP
        target = min(hi, target)
        return target if target > scale + 1e-9 else None
    target = math.ceil(scale / STEP - 1e-9) * STEP - STEP
    target = max(lo, target)
    return target if target < scale - 1e-9 else None


def info(settings: Settings, screen: Screen, cw: float, ch: float) -> SizeInfo:
    scale = current_scale(settings, screen, cw, ch)
    lo, hi = _limits(screen, cw, ch)
    return SizeInfo(auto=_saved(settings, screen) is None, percent=round(scale * 100),
                    can_smaller=_next(scale, -1, lo, hi) is not None,
                    can_bigger=_next(scale, 1, lo, hi) is not None)


def change(settings: Settings, screen: Screen, cw: float, ch: float, action: str) -> bool:
    """``bigger``, ``smaller`` or ``auto``. Returns whether anything changed (size or Auto)."""
    before = current_scale(settings, screen, cw, ch)
    if action == "auto":
        if _saved(settings, screen) is None:
            return False
        settings.set_setting(SETTING_PREFIX + screen.key, "")
    elif action in ("bigger", "smaller"):
        lo, hi = _limits(screen, cw, ch)
        target = _next(before, 1 if action == "bigger" else -1, lo, hi)
        if target is None:
            return False
        settings.set_setting(SETTING_PREFIX + screen.key, f"{target:g}")
    else:
        raise ValueError(action)
    return True
