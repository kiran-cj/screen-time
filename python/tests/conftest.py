"""Shared helpers: a tracker wired to lists, and a UTC 'local' midnight so tests are TZ-independent."""

from __future__ import annotations

import pytest

from screentime.config import Settings
from screentime.tracker import Tracker

DAY = 24 * 60 * 60 * 1000
T0 = 1_765_000_000_000 - (1_765_000_000_000 % DAY) + 9 * 60 * 60 * 1000  # 09:00 UTC on some day


def utc_midnight(ms: int) -> int:
    return (ms // DAY + 1) * DAY


def s(seconds: float) -> int:
    """Milliseconds after T0."""
    return T0 + int(seconds * 1000)


class Recorder:
    def __init__(self) -> None:
        self.spans = []
        self.states = []

    def screen(self):
        return [(sp.exe, sp.start_utc, sp.end_utc, sp.via) for sp in self.spans]

    def transitions(self):
        return [(c.from_state.value, c.to_state.value, c.reason.value, c.at_utc) for c in self.states]


@pytest.fixture
def rec() -> Recorder:
    return Recorder()


@pytest.fixture
def tracker(rec: Recorder) -> Tracker:
    return Tracker(rec.spans.append, rec.states.append, Settings(), next_midnight=utc_midnight)
