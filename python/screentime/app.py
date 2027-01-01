"""Glue between the platform layer, the tracker and storage.

Decides *when* to write: every commit interval, and straight away on lock, suspend, pause and
exit (spec section 12). Like the tracker, it never calls Windows itself, so it is tested on any OS.
"""

from __future__ import annotations

import logging
import time

from . import notrack
from .config import Settings
from .debuglog import DebugLog, duration, stamp
from .notrack import Focus
from .storage import Storage
from .tracker import Span, State, StateChange, Tracker

log = logging.getLogger(__name__)

Foreground = str | Focus | None
"""What took focus: an exe name, or the full :class:`Focus` from the platform layer."""


def _focus(fg: Foreground) -> Focus:
    return fg if isinstance(fg, Focus) else Focus(fg)


def now_ms() -> int:
    return time.time_ns() // 1_000_000


class App:
    def __init__(self, storage: Storage, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        self.storage = storage
        self.tracker = Tracker(self._on_span, self._on_state, self.settings)
        self.paused = False
        self._last_flush = 0
        self.not_tracked = notrack.load(storage.conn)
        self.debug: DebugLog | None = None
        """Set by the platform layer while the debug log is on (Developer settings)."""

    def _log(self, at: int, kind: str, text: str) -> None:
        if self.debug:
            self.debug.write(at, kind, text)

    def _on_span(self, span: Span) -> None:
        self.storage.add_span(span)
        if self.debug:
            carry = " (Not tracked piece in front)" if self.tracker.carrying else ""
            when = f"{stamp(span.start_utc)[11:19]} to {stamp(span.end_utc)[11:19]}"
            self._log(span.end_utc, "SPAN", f"saved {span.exe} {duration(span.duration_ms)} "
                      f"via={span.via} ({when}){carry}")

    def _on_state(self, change: StateChange) -> None:
        self.storage.add_state(change)
        self._log(change.at_utc, "STATE", f"{change.from_state.value} -> {change.to_state.value} "
                  f"({change.reason.value})")

    def tracking(self) -> str:
        """What is being tracked right now, for the debug log."""
        span = self.tracker.open_span
        return f"{span.exe} via={span.via.value}" if span else "nothing"

    # ----------------------------------------------------------------- events

    def start(self, now: int, foreground: Foreground, locked: bool) -> None:
        self.storage.recover(self.settings.min_span_ms)
        self._clean_past_days()
        self.storage.set_meta("paused", "0")
        f = _focus(foreground)
        self.tracker.start(now, f.exe, locked, ignored=self.not_tracked.ignores(f))
        self.flush(now)

    def on_foreground(self, now: int, foreground: Foreground) -> None:
        f = _focus(foreground)
        before = self.tracking() if self.debug else ""
        if self.not_tracked.ignores(f):
            self.tracker.ignored_focus(now)
            self._log(now, "CARRY", f"{f.exe or 'NONE'} is Not tracked: time stays with {before} "
                      f"(up to {self.settings.ignore_cap_ms // 1000}s)")
        else:
            self.tracker.foreground_changed(now, f.exe)
            self._log(now, "FG", f"  tracking {before} -> {self.tracking()}")

    def reload_not_tracked(self) -> None:
        """The window changed the Not tracked list: use it from the next focus change on."""
        self.not_tracked = notrack.load(self.storage.conn)

    def _clean_past_days(self) -> None:
        """Once, on the first start with the Not tracked list: hand old Search/Start/... spans to the
        app before them (backup made first). A failure here must never stop tracking."""
        if str(self.storage.path) == ":memory:":
            return
        try:
            notrack.run_cleanup(self.storage.conn, self.storage.path, self.settings.ignore_cap_ms)
        except Exception as exc:
            log.exception("cleaning past days for Not tracked failed")
            self._log(now_ms(), "ERROR", f"cleaning past days for Not tracked failed: {exc!r}")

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

    def unpause(self, now: int, foreground: Foreground, locked: bool) -> None:
        if self.paused:
            self.paused = False
            f = _focus(foreground)
            self.tracker.start(now, f.exe, locked, ignored=self.not_tracked.ignores(f))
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
