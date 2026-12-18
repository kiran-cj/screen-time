import sqlite3
from datetime import date, datetime

from screentime.__main__ import main
from screentime.app import App
from screentime.debuglog import META_KEY, DebugLog, duration, log_path
from screentime.report import format_raw, local_day_bounds
from screentime.storage import Storage
from screentime.tracker import OpenSpan, Span, State, Via


def test_app_logs_spans_and_state_changes(tmp_path):
    app = App(Storage(tmp_path / "t.db"))
    app.debug = DebugLog(tmp_path / "debug.log")
    t = int(datetime(2026, 12, 18, 17, 0).timestamp() * 1000)
    app.start(t, "explorer.exe", locked=False)
    app.on_foreground(t + 90_000, "valorant-win64-shipping.exe")
    app.on_lock(t + 120_000)
    app.debug.close()
    text = (tmp_path / "debug.log").read_text()
    assert "STATE   stopped -> ACTIVE (startup)" in text
    assert "SPAN    saved explorer.exe 1m30s via=input (from 17:00:00.000 to 17:01:30.000)" in text
    assert "SPAN    saved valorant-win64-shipping.exe 30.0s" in text
    assert "ACTIVE -> LOCKED (lock)" in text
    app.storage.close()


def test_no_log_unless_on(tmp_path):
    app = App(Storage(tmp_path / "t.db"))
    app.start(1_000_000, "code.exe", locked=False)
    app.on_lock(1_100_000)
    assert not log_path(tmp_path / "t.db").exists()
    app.storage.close()


def test_log_rotates(tmp_path):
    log = DebugLog(tmp_path / "d.log", max_bytes=200)
    for _ in range(10):
        log.write(1_000_000, "CHECK", "x" * 40)
    log.close()
    assert (tmp_path / "d.log.1").exists()
    assert (tmp_path / "d.log").stat().st_size <= 200


def test_duration():
    assert duration(1_500) == "1.5s"
    assert duration(90_000) == "1m30s"
    assert duration(3_725_000) == "1h02m05s"


def test_raw_report_lists_spans_and_states_in_order(tmp_path):
    db = tmp_path / "r.db"
    st = Storage(db)
    day = date(2026, 12, 18)
    start, _ = local_day_bounds(day)
    h = 3_600_000
    st.add_span(Span(start + 17 * h, start + 18 * h, "explorer.exe"))
    st.add_span(Span(start + 16 * h, start + 17 * h, "code.exe"))
    from screentime.tracker import Reason, StateChange

    st.add_state(StateChange(start + 16 * h, State.STOPPED, State.ACTIVE, Reason.STARTUP))
    st.flush(start + 18 * h + 60_000, OpenSpan(start + 18 * h, "chrome.exe", Via.INPUT), State.ACTIVE)
    st.close()
    conn = sqlite3.connect(db)
    text = format_raw(conn, day)
    conn.close()
    lines = text.splitlines()[2:]
    assert lines[0].startswith("16:00:00.000  state stopped -> ACTIVE (startup)")
    assert "code.exe" in lines[1] and "1h00m00s" in lines[1]
    assert lines[2].startswith("17:00:00.000 - 18:00:00.000") and "explorer.exe" in lines[2]
    assert "chrome.exe" in lines[3] and "still open" in lines[3]


def test_debug_command_saves_the_setting(tmp_path, capsys):
    db = tmp_path / "c.db"
    assert main(["--db", str(db), "debug", "on"]) == 0
    assert "Debug log on" in capsys.readouterr().out
    st = Storage(db)
    assert st.get_meta(META_KEY) == "1"
    st.close()
    assert main(["debug", "off", "--db", str(db)]) == 0
    st = Storage(db)
    assert st.get_meta(META_KEY) == "0"
    st.close()
