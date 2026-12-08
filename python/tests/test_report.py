from datetime import date

import pytest

from screentime.report import build_report, format_duration, format_report, local_day_bounds
from screentime.storage import Storage
from screentime.tracker import OpenSpan, Span, State, Via

DAY = date(2026, 12, 8)
START, END = local_day_bounds(DAY)
MIN = 60_000


@pytest.fixture
def db(tmp_path):
    store = Storage(tmp_path / "r.db")
    yield store
    store.close()


def add(db, *spans, open_span=None, state=State.STOPPED):
    for sp in spans:
        db.add_span(sp)
    db.flush(START + 600 * MIN, open_span, state)


def test_totals_categories_and_uncategorised(db):
    add(
        db,
        Span(START + 60 * MIN, START + 120 * MIN, "code.exe"),
        Span(START + 120 * MIN, START + 150 * MIN, "chrome.exe", via="media"),
        Span(START + 150 * MIN, START + 160 * MIN, "mystery.exe"),
        Span(START + 150 * MIN, START + 200 * MIN, "spotify.exe", "background_audio", None),
        Span(START - 30 * MIN, START - 10 * MIN, "code.exe"),  # previous day
    )
    r = build_report(db.conn, DAY)
    assert r.screen_ms == 100 * MIN
    assert r.media_ms == 30 * MIN
    assert r.background_audio_ms == 50 * MIN
    assert r.by_category[0] == ("Development", 60 * MIN)
    assert r.uncategorised == ["mystery.exe"]
    text = format_report(r)
    assert "1 h 40 m" in text and "Visual Studio Code" in text and "mystery.exe" in text


def test_open_span_counts_up_to_last_checkpoint(db):
    add(db, open_span=OpenSpan(START + 590 * MIN, "code.exe", Via.INPUT), state=State.ACTIVE)
    assert build_report(db.conn, DAY).screen_ms == 10 * MIN


def test_format_duration():
    assert format_duration(0) == "0 m"
    assert format_duration(400) == "1 s"
    assert format_duration(45_000) == "45 s"
    assert format_duration(59 * MIN) == "59 m"
    assert format_duration(125 * MIN) == "2 h 05 m"
