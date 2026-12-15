"""Glue between the platform layer, the tracker and storage.

Decides *when* to write: every commit interval, and straight away on lock, suspend, pause and
exit (spec section 12). Like the tracker, it never calls Windows itself, so it is tested on any OS.
"""

from __future__ import annotations

import time

from .config import Settings
from .storage import Storage
from .tracker import State, Tracker


def now_ms() -> int:
    return time.time_ns() // 1_000_000


class App:
    def __init__(self, storage: Storage, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.storage = storage
        self.tracker = Tracker(storage.add_span, storage.add_state, self.settings)
        self.paused = False
        self._last_flush = 0

    # ----------------------------------------------------------------- events

    def start(self, now: int, foreground_exe: str | None, locked: bool) -> None:
        self.storage.recover(self.settings.min_span_ms)
        self.storage.set_meta("paused", "0")
        self.tracker.start(now, foreground_exe, locked)
        self.flush(now)

    def on_foreground(self, now: int, exe: str | None) -> None:
        self.tracker.foreground_changed(now, exe)

    def on_lock(self, now: int) -> None:
        self.tracker.lock(now)
        self.flush(now)

    def on_unlock(self, now: int) -> None:
        self.tracker.unlock(now)

    def on_suspend(self, now: int) -> None:
        self.tracker.suspend(now)
        self.flush(now)

    def on_resume(self, now: int, locked: bool) -> None:
        self.tracker.resume(now, locked)

    def on_timer(self, now: int, last_input: int, watching: bool = False) -> None:
        self.tracker.idle_check(now, last_input, watching)
        if now - self._last_flush >= self.settings.commit_interval_ms:
            self.flush(now)

    def pause(self, now: int) -> None:
        """Stop tracking until :meth:`unpause`. Logged as a normal stop and start."""
        if not self.paused:
            self.paused = True
            self.tracker.shutdown(now)
            self.flush(now)
            self.storage.set_meta("paused", "1")

    def unpause(self, now: int, foreground_exe: str | None, locked: bool) -> None:
        if self.paused:
            self.paused = False
            self.tracker.start(now, foreground_exe, locked)
            self.flush(now)
            self.storage.set_meta("paused", "0")

    def stop(self, now: int) -> None:
        self.tracker.shutdown(now)
        self.flush(now)
        self.storage.close()

    # ---------------------------------------------------------------- helpers

    def flush(self, now: int) -> None:
        self.storage.flush(now, self.tracker.open_span, self.tracker.state)
        self._last_flush = now

    @property
    def needs_fast_timer(self) -> bool:
        """Idle checks only matter in ACTIVE and IDLE; otherwise a slow heartbeat is enough."""
        return not self.paused and self.tracker.state in (State.ACTIVE, State.IDLE)
