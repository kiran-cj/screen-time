import pytest
from conftest import s

from screentime.app import App
from screentime.config import Settings
from screentime.storage import Storage
from screentime.tracker import State


@pytest.fixture
def app(tmp_path):
    a = App(Storage(tmp_path / "app.db"), Settings())
    yield a
    if a.storage.conn:
        try:
            a.storage.close()
        except Exception:
            pass


def count(app, table):
    return app.storage.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_commits_are_batched(app):
    app.start(s(0), "code.exe", locked=False)
    for i in range(1, 20):
        app.on_foreground(s(i * 5), "chrome.exe" if i % 2 else "code.exe")
    assert count(app, "spans") == 0  # still buffered
    app.on_timer(s(301), last_input=s(300))  # commit interval passed
    assert count(app, "spans") == 19


def test_lock_commits_immediately(app):
    app.start(s(0), "code.exe", locked=False)
    app.on_lock(s(60))
    assert count(app, "spans") == 1


def test_pause_stops_tracking(app):
    app.start(s(0), "code.exe", locked=False)
    app.pause(s(60))
    assert app.tracker.state is State.STOPPED
    assert not app.needs_fast_timer
    app.unpause(s(120), "code.exe", locked=False)
    assert app.tracker.state is State.ACTIVE
    reasons = [r for (r,) in app.storage.conn.execute("SELECT reason FROM state_log ORDER BY id")]
    assert reasons == ["startup", "shutdown", "startup"]


def test_timer_slows_down_when_locked(app):
    app.start(s(0), "code.exe", locked=False)
    assert app.needs_fast_timer
    app.on_lock(s(10))
    assert not app.needs_fast_timer


def test_restart_after_crash_recovers(tmp_path):
    first = App(Storage(tmp_path / "r.db"))
    first.start(s(0), "code.exe", locked=False)
    first.on_timer(s(300), last_input=s(299))  # checkpoint at 300 s
    first.storage.close()  # crash

    second = App(Storage(tmp_path / "r.db"))
    second.start(s(1000), "chrome.exe", locked=False)
    rows = second.storage.conn.execute("SELECT exe, start_utc, end_utc FROM spans").fetchall()
    assert rows == [("code.exe", s(0), s(300))]
    second.stop(s(1010))


def test_not_tracked_pieces_go_to_the_app_before(app):
    from screentime.notrack import Focus

    app.start(s(0), "discord.exe", locked=False)
    app.on_foreground(s(10), Focus("searchhost.exe", "Windows.UI.Core.CoreWindow"))
    app.on_foreground(s(18), Focus("explorer.exe", "CabinetWClass"))  # File Explorer is tracked
    app.stop(s(30))
    from screentime.storage import Storage
    rows = Storage(app.storage.path).conn.execute(
        "SELECT exe, start_utc, end_utc FROM spans ORDER BY start_utc").fetchall()
    assert rows == [("discord.exe", s(0), s(18)), ("explorer.exe", s(18), s(30))]


def test_list_changes_apply_after_reload(app):
    from screentime import notrack

    app.start(s(0), "code.exe", locked=False)
    notrack.add_app(app.storage.conn, "discord.exe")
    app.reload_not_tracked()
    app.on_foreground(s(10), "discord.exe")
    assert app.tracker.open_span.exe == "code.exe"


def test_first_start_cleans_past_days_once(tmp_path):
    from screentime import notrack

    db = tmp_path / "old.db"
    old = Storage(db)
    old.conn.execute("INSERT INTO spans (start_utc, end_utc, exe, span_type, via) "
                     "VALUES (?, ?, 'searchhost.exe', 'screen', 'input')", (s(0), s(5)))
    old.close()
    a = App(Storage(db), Settings())
    a.start(s(100), "code.exe", locked=False)
    assert count(a, "spans") == 0
    assert notrack.backup_path(db).exists()
    a.stop(s(110))
