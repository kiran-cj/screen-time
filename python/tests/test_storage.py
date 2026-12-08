import json

import pytest
from conftest import s, utc_midnight

from screentime.storage import Storage
from screentime.tracker import OpenSpan, Reason, Span, State, StateChange, Via


@pytest.fixture
def db(tmp_path):
    store = Storage(tmp_path / "test.db")
    yield store
    store.close()


def rows(db, sql):
    return db.conn.execute(sql).fetchall()


def test_schema_and_seed(db):
    assert db.get_meta("schema_version") == "1"
    assert db.get_meta("implementation") == "python"
    assert rows(db, "SELECT category FROM categories WHERE exe = 'code.exe'") == [("Development",)]


def test_seed_runs_once(tmp_path):
    a = Storage(tmp_path / "x.db")
    a.conn.execute("DELETE FROM categories WHERE exe = 'code.exe'")
    a.close()
    b = Storage(tmp_path / "x.db")
    assert rows(b, "SELECT * FROM categories WHERE exe = 'code.exe'") == []
    b.close()


def test_nothing_written_until_flush(db):
    db.add_span(Span(s(0), s(10), "code.exe"))
    assert rows(db, "SELECT COUNT(*) FROM spans") == [(0,)]
    db.flush(s(10), None, State.ACTIVE)
    assert rows(db, "SELECT exe, span_type, via FROM spans") == [("code.exe", "screen", "input")]
    assert db.pending == 0


def test_flush_checkpoints_open_span(db):
    db.add_state(StateChange(s(0), State.STOPPED, State.ACTIVE, Reason.STARTUP))
    db.flush(s(300), OpenSpan(s(0), "code.exe", Via.INPUT), State.ACTIVE)
    assert db.get_meta("last_seen") == str(s(300))
    assert json.loads(db.get_meta("open_span"))["exe"] == "code.exe"
    db.flush(s(400), None, State.LOCKED)
    assert db.get_meta("open_span") is None


def test_recover_after_crash(tmp_path):
    a = Storage(tmp_path / "c.db")
    a.flush(s(300), OpenSpan(s(0), "code.exe", Via.INPUT), State.ACTIVE)
    a.close()  # crash: no shutdown

    b = Storage(tmp_path / "c.db")
    assert b.recover(min_span_ms=1000, next_midnight=utc_midnight) is True
    assert rows(b, "SELECT exe, start_utc, end_utc FROM spans") == [("code.exe", s(0), s(300))]
    assert rows(b, "SELECT from_state, to_state, reason, at_utc FROM state_log") == [
        ("ACTIVE", "stopped", "shutdown", s(300))
    ]
    assert b.recover(min_span_ms=1000) is False  # idempotent
    b.close()


def test_no_recovery_after_clean_shutdown(db):
    db.flush(s(300), None, State.STOPPED)
    assert db.recover(min_span_ms=1000) is False


def test_end_to_end_with_tracker(db):
    from screentime.config import Settings
    from screentime.tracker import Tracker

    t = Tracker(db.add_span, db.add_state, Settings(), next_midnight=utc_midnight)
    t.start(s(0), "code.exe", locked=False)
    t.foreground_changed(s(120), "chrome.exe")
    t.lock(s(200))
    db.flush(s(200), t.open_span, t.state)
    assert rows(db, "SELECT exe, end_utc - start_utc FROM spans ORDER BY start_utc") == [
        ("code.exe", 120_000),
        ("chrome.exe", 80_000),
    ]
    assert rows(db, "SELECT COUNT(*) FROM state_log") == [(2,)]


def test_new_seed_version_adds_new_defaults(tmp_path):
    a = Storage(tmp_path / "v.db")
    a.conn.execute("DELETE FROM categories WHERE exe = 'claude.exe'")
    a.conn.execute("UPDATE categories SET category = 'Work' WHERE exe = 'code.exe'")
    a.conn.execute("UPDATE meta SET value = '1' WHERE key = 'categories_seeded'")  # older seed
    a.close()
    b = Storage(tmp_path / "v.db")
    assert rows(b, "SELECT category FROM categories WHERE exe = 'claude.exe'") == [("Productivity",)]
    assert rows(b, "SELECT category FROM categories WHERE exe = 'code.exe'") == [("Work",)]
    b.close()
