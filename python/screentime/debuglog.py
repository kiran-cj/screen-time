"""Debug log: every raw event the tracker sees, one line each, for working out why an app was
tracked wrongly (for example a game whose time went to File Explorer).

Off by default. ``screentime debug on`` turns it on (saved in the database, so it survives a
restart) and ``screentime debug off`` turns it off; a running tracker picks the change up at once.
The log is ``screentime-debug.log`` beside the database, local times, and never window titles.

Platform-free, so it is tested on any OS.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

META_KEY = "debug_log"
MAX_BYTES = 20 * 1024 * 1024
"""When the log passes this it moves to ``screentime-debug.log.1`` (replacing an older one)."""


def log_path(db: Path) -> Path:
    return db.with_name("screentime-debug.log")


def stamp(ms: int) -> str:
    """Local time to the millisecond, e.g. ``2026-12-18 17:31:02.123``."""
    return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def duration(ms: int) -> str:
    s = ms // 1000
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s" if m else f"{ms / 1000:.1f}s"


class DebugLog:
    def __init__(self, path: Path, max_bytes: int = MAX_BYTES) -> None:
        self.path = Path(path)
        self.max_bytes = max_bytes
        self._file = None

    def write(self, now: int, kind: str, text: str) -> None:
        try:
            if self._file is None:
                self._file = open(self.path, "a", encoding="utf-8")  # noqa: SIM115 - kept open
            self._file.write(f"{stamp(now)}  {kind:<7} {text}\n")
            self._file.flush()
            if self._file.tell() > self.max_bytes:
                self._rotate()
        except OSError:
            pass  # a debug log must never stop the tracker

    def _rotate(self) -> None:
        self.close()
        os.replace(self.path, self.path.with_name(self.path.name + ".1"))

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None
