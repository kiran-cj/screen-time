"""Debug log: every raw event the tracker sees, one line each, for working out why an app was
tracked wrongly (for example a game whose time went to File Explorer).

Off by default. The "Write debug log" switch in the window's hidden Developer settings turns it on
or off: the window saves the choice in the database (so it survives a restart) and tells a running
tracker, which starts or stops writing at once. The log is ``screentime-debug.log`` beside the
database, in local time. Never logged: window titles, keys typed, document names.

Platform-free, so it is tested on any OS.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

META_KEY = "debug_log"
SINCE_KEY = "debug_log_since"
"""UTC ms when the log was last switched on, for "On since 19:20"."""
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

    def clear(self) -> None:
        """Empty the log (Developer settings' Clear). It starts again with the next line."""
        self.close()
        try:
            open(self.path, "w").close()  # noqa: SIM115
        except OSError:
            pass

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None
