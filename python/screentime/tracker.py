"""The tracker state machine (spec sections 3 to 7).

Pure logic with no Windows calls. The platform layer calls one method per event, passing the
current time in UTC milliseconds. The tracker keeps the current state and the open span, and
reports finished spans and state changes through two callbacks.

Design notes:

* Spans are only emitted once they finish. The open span is exposed as :attr:`Tracker.open_span`
  so storage can checkpoint it for crash recovery.
* Midnight splitting happens when a span is emitted, so no timer is needed at midnight.
* A foreground change counts as user activity: it resets the idle clock just like input does.
* Not-tracked Windows pieces (Search, Start, flyouts...) arrive through :meth:`Tracker.ignored_focus`.
  They never get a span and never count as activity: the app used before keeps its span, for at most
  ``ignore_cap_ms``, and a new span starts once an app that is tracked takes focus again.
"""

from __future__ import annotations

import enum
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from .config import Settings


class State(str, enum.Enum):
    ACTIVE = "ACTIVE"
    IDLE = "IDLE"
    LOCKED = "LOCKED"
    SUSPENDED = "SUSPENDED"
    STOPPED = "stopped"


class Reason(str, enum.Enum):
    STARTUP = "startup"
    IDLE_TIMEOUT = "idle_timeout"
    WATCH_CAP = "watch_cap"
    INPUT_RESUMED = "input_resumed"
    LOCK = "lock"
    UNLOCK = "unlock"
    SUSPEND = "suspend"
    RESUME = "resume"
    SHUTDOWN = "shutdown"


class Via(str, enum.Enum):
    INPUT = "input"
    MEDIA = "media"


SCREEN = "screen"
BACKGROUND_AUDIO = "background_audio"

LOCK_SCREEN_EXE = "lockapp.exe"


@dataclass(frozen=True)
class Span:
    start_utc: int
    end_utc: int
    exe: str
    span_type: str = SCREEN
    via: str | None = Via.INPUT.value

    @property
    def duration_ms(self) -> int:
        return self.end_utc - self.start_utc


@dataclass(frozen=True)
class StateChange:
    at_utc: int
    from_state: State
    to_state: State
    reason: Reason


@dataclass(frozen=True)
class OpenSpan:
    start_utc: int
    exe: str
    via: Via


def next_local_midnight(ms: int) -> int:
    """The first local midnight strictly after ``ms``, in UTC milliseconds."""
    local = datetime.fromtimestamp(ms / 1000)
    midnight = datetime.combine(local.date() + timedelta(days=1), time())
    return int(midnight.timestamp() * 1000)


def split_at_midnight(span: Span, next_midnight: Callable[[int], int]) -> list[Span]:
    """Split ``span`` at every local midnight it crosses (spec section 7)."""
    pieces = []
    start = span.start_utc
    while True:
        cut = next_midnight(start)
        if cut >= span.end_utc:
            pieces.append(Span(start, span.end_utc, span.exe, span.span_type, span.via))
            return pieces
        pieces.append(Span(start, cut, span.exe, span.span_type, span.via))
        start = cut


SpanSink = Callable[[Span], None]
StateSink = Callable[[StateChange], None]


class Tracker:
    """Turns events into screen-time spans and state-log entries."""

    def __init__(
        self,
        on_span: SpanSink,
        on_state: StateSink,
        settings: Settings | None = None,
        next_midnight: Callable[[int], int] = next_local_midnight,
    ) -> None:
        self._on_span = on_span
        self._on_state = on_state
        self.settings = settings or Settings()
        self._next_midnight = next_midnight

        self.state = State.STOPPED
        self.open_span: OpenSpan | None = None
        self.foreground_exe: str | None = None
        self._last_activity = 0
        self._last_watch_confirmed = 0
        self._state_since = 0
        self._ignored_since: int | None = None
        """When focus moved to a not-tracked piece, while it is still there; None otherwise."""

    # ------------------------------------------------------------------ events

    def start(self, now: int, foreground_exe: str | None, locked: bool, ignored: bool = False) -> None:
        """The tracker starts. Crash recovery must already have run (spec section 5).

        ``ignored`` means the focused window is a not-tracked piece: there is no app before it, so no
        span opens until a tracked app takes focus."""
        self.foreground_exe = None if ignored else _normalise(foreground_exe)
        self._ignored_since = now if ignored else None
        self._last_activity = now
        if locked:
            self._transition(now, State.LOCKED, Reason.STARTUP)
        else:
            self._transition(now, State.ACTIVE, Reason.STARTUP)
            self._open(now, Via.INPUT)

    def foreground_changed(self, now: int, exe: str | None) -> None:
        exe = _normalise(exe)
        if exe == LOCK_SCREEN_EXE:
            return  # The lock event drives the LOCKED state, not the lock screen app.
        self._apply_cap(now)
        self._ignored_since = None
        self.foreground_exe = exe
        if self.state in (State.LOCKED, State.SUSPENDED, State.STOPPED):
            return
        self._last_activity = max(self._last_activity, now)
        if self.state is State.IDLE:
            self._transition(now, State.ACTIVE, Reason.INPUT_RESUMED)
            self._open(now, Via.INPUT)
        elif self.open_span is None or self.open_span.exe != exe or self.open_span.via is Via.MEDIA:
            self._close(now)
            self._open(now, Via.INPUT)

    @property
    def carrying(self) -> bool:
        """A not-tracked piece has focus and the app before it keeps the time."""
        return self._ignored_since is not None

    def ignored_focus(self, now: int) -> None:
        """A not-tracked piece took focus. Nothing changes now: the open span carries on, and the
        cap is checked by :meth:`idle_check` and the next real focus change."""
        if self._ignored_since is None:
            self._ignored_since = now

    def idle_check(self, now: int, last_input: int, watching: bool = False) -> None:
        """The periodic idle check (spec sections 4 and 7).

        ``last_input`` is the time of the last keyboard or mouse input, in UTC ms. It is not
        guaranteed to increase, so an older value than one already seen is ignored.
        ``watching`` is True when the foreground app has a playing Video/Unknown media session.
        """
        self._last_activity = max(self._last_activity, min(last_input, now))
        idle_for = now - self._last_activity
        threshold = self.settings.idle_threshold_ms

        if self.state is State.IDLE:
            if idle_for < threshold:
                resumed_at = max(self._last_activity, self._state_since)
                self._restart_carry(resumed_at)
                self._transition(resumed_at, State.ACTIVE, Reason.INPUT_RESUMED)
                self._open(resumed_at, Via.INPUT)
            return
        if self.state is not State.ACTIVE:
            return

        if idle_for < threshold:
            self._apply_cap(now)  # going idle instead ends the span earlier, at the last input
        if self._ignored_since is not None:
            watching = False  # the media check is about the focused app, which isn't tracked
        span = self.open_span
        if idle_for < threshold:
            if span is not None and span.via is Via.MEDIA:
                # Input came back while watching: media span ends at that input.
                at = max(self._last_activity, span.start_utc)
                self._close(at)
                self._open(at, Via.INPUT)
            return

        cap_at = self._last_activity + self.settings.watch_cap_ms
        if watching and now < cap_at:
            self._last_watch_confirmed = now
            if span is None or span.via is Via.INPUT:
                at = self._last_activity if span is None else max(self._last_activity, span.start_utc)
                self._close(at)
                self._open(at, Via.MEDIA)
            return

        # Going idle. Backdate the end to the last moment that still counted.
        if span is not None and span.via is Via.MEDIA:
            if watching:
                end, reason = cap_at, Reason.WATCH_CAP
            else:
                end, reason = min(self._last_watch_confirmed, cap_at), Reason.IDLE_TIMEOUT
        else:
            end, reason = self._last_activity, Reason.IDLE_TIMEOUT
        end = max(end, self._state_since, span.start_utc if span else 0)
        self._close(end)
        self._transition(end, State.IDLE, reason)

    def lock(self, now: int) -> None:
        if self.state in (State.ACTIVE, State.IDLE):
            self._close(now)
            self._transition(now, State.LOCKED, Reason.LOCK)

    def unlock(self, now: int) -> None:
        if self.state is State.LOCKED:
            self._last_activity = now
            self._restart_carry(now)
            self._transition(now, State.ACTIVE, Reason.UNLOCK)
            self._open(now, Via.INPUT)

    def suspend(self, now: int) -> None:
        if self.state in (State.ACTIVE, State.IDLE, State.LOCKED):
            self._close(now)
            self._transition(now, State.SUSPENDED, Reason.SUSPEND)

    def resume(self, now: int, locked: bool) -> None:
        if self.state is not State.SUSPENDED:
            return
        self._last_activity = now
        self._restart_carry(now)
        if locked:
            self._transition(now, State.LOCKED, Reason.RESUME)
        else:
            self._transition(now, State.ACTIVE, Reason.RESUME)
            self._open(now, Via.INPUT)

    def shutdown(self, now: int) -> None:
        if self.state is not State.STOPPED:
            self._close(now)
            self._transition(now, State.STOPPED, Reason.SHUTDOWN)

    # ----------------------------------------------------------------- helpers

    def _apply_cap(self, now: int) -> None:
        """End the carried span once a not-tracked piece has had focus for ``ignore_cap_ms``."""
        if self._ignored_since is None or self.open_span is None:
            return
        cap_at = self._ignored_since + self.settings.ignore_cap_ms
        if now >= cap_at:
            self._close(max(cap_at, self.open_span.start_utc))

    def _restart_carry(self, at: int) -> None:
        """Activity resumes (input, unlock, wake) while a not-tracked piece has focus: the app before
        it gets a fresh carry, measured from now."""
        if self._ignored_since is not None:
            self._ignored_since = at

    def _carry_used_up(self, at: int) -> bool:
        return (self._ignored_since is not None
                and at >= self._ignored_since + self.settings.ignore_cap_ms)

    def _open(self, at: int, via: Via) -> None:
        if self._carry_used_up(at):
            return
        if self.foreground_exe:
            self.open_span = OpenSpan(at, self.foreground_exe, via)

    def _close(self, at: int) -> None:
        span, self.open_span = self.open_span, None
        if span is None:
            return
        if self._ignored_since is not None:  # never past the carry cap
            at = min(at, max(span.start_utc, self._ignored_since + self.settings.ignore_cap_ms))
        if at - span.start_utc < self.settings.min_span_ms:
            return
        whole = Span(span.start_utc, at, span.exe, SCREEN, span.via.value)
        for piece in split_at_midnight(whole, self._next_midnight):
            if piece.duration_ms > 0:
                self._on_span(piece)

    def _transition(self, at: int, to: State, reason: Reason) -> None:
        if to is self.state:
            return
        self._on_state(StateChange(at, self.state, to, reason))
        self.state = to
        self._state_since = at


def _normalise(exe: str | None) -> str | None:
    return exe.lower() if exe else None
