"""Settings and their defaults (spec section 12).

All durations are in milliseconds, matching how timestamps are stored.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SECOND = 1_000
MINUTE = 60 * SECOND
HOUR = 60 * MINUTE


@dataclass(frozen=True)
class Settings:
    idle_threshold_ms: int = 3 * MINUTE
    """No input for this long and the tracker considers going idle."""

    idle_check_interval_ms: int = 30 * SECOND
    """How often the last-input time is checked. The only routine timer."""

    watch_cap_ms: int = 3 * HOUR
    """Longest stretch with no input that can still count as watching."""

    ignore_cap_ms: int = 1 * MINUTE
    """Longest stretch in a not-tracked Windows piece (Search, Start...) still counted for the app
    used before it."""

    min_span_ms: int = 1 * SECOND
    """Spans shorter than this are dropped (Alt+Tab flicker)."""

    commit_interval_ms: int = 5 * MINUTE
    """Finished spans are batched and committed this often."""

    last_seen_interval_ms: int = 5 * MINUTE
    """How often ``last_seen`` is refreshed for crash recovery."""


def default_db_path() -> Path:
    """``%LOCALAPPDATA%\\ScreenTime\\screentime.db``, or ``~/.screentime`` elsewhere."""
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) / "ScreenTime" if base else Path.home() / ".screentime"
    return root / "screentime.db"
