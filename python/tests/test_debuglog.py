from datetime import datetime

from screentime.app import App
from screentime.debuglog import DebugLog, duration, log_path
from screentime.notrack import Focus
from screentime.storage import Storage


def _t(h, m, s=0):
    return int(datetime(2026, 12, 18, h, m, s).timestamp() * 1000)


def test_app_logs_switches_spans_and_state_changes(tmp_path):
    app = App(Storage(tmp_path / "t.db"))
    app.debug = DebugLog(tmp_path / "debug.log")
    app.start(_t(17, 0), "explorer.exe", locked=False)
    app.on_foreground(_t(17, 1, 30), "valorant-win64-shipping.exe")
    app.on_lock(_t(17, 2))
    app.debug.close()
    text = (tmp_path / "debug.log").read_text()
    assert "STATE   stopped -> ACTIVE (startup)" in text
    assert "FG        tracking explorer.exe via=input -> valorant-win64-shipping.exe via=input" in text
    assert "SPAN    saved explorer.exe 1m30s via=input (17:00:00 to 17:01:30)" in text
    assert "SPAN    saved valorant-win64-shipping.exe 30.0s" in text
    assert "ACTIVE -> LOCKED (lock)" in text
    app.storage.close()


def test_not_tracked_pieces_are_logged_as_carry(tmp_path):
    app = App(Storage(tmp_path / "t.db"))
    app.debug = DebugLog(tmp_path / "debug.log")
    app.start(_t(17, 0), "code.exe", locked=False)
    app.on_foreground(_t(17, 1), Focus("searchhost.exe"))
    app.debug.close()
    text = (tmp_path / "debug.log").read_text()
    assert "CARRY   searchhost.exe is Not tracked: time stays with code.exe via=input (up to 60s)" in text
    app.storage.close()


def test_no_log_unless_on(tmp_path):
    app = App(Storage(tmp_path / "t.db"))
    app.start(1_000_000, "code.exe", locked=False)
    app.on_lock(1_100_000)
    assert not log_path(tmp_path / "t.db").exists()
    app.storage.close()


def test_log_rolls_over_to_one_older_file(tmp_path):
    log = DebugLog(tmp_path / "d.log", max_bytes=200)
    for _ in range(20):
        log.write(1_000_000, "CHECK", "x" * 40)
    log.close()
    assert (tmp_path / "d.log.1").exists()
    assert not (tmp_path / "d.log.2").exists()
    assert (tmp_path / "d.log").stat().st_size <= 200


def test_clear_empties_the_log_and_writing_carries_on(tmp_path):
    log = DebugLog(tmp_path / "d.log")
    log.write(1_000_000, "CHECK", "before")
    log.clear()
    assert (tmp_path / "d.log").read_text() == ""
    log.write(1_000_000, "CHECK", "after")
    log.close()
    assert "after" in (tmp_path / "d.log").read_text()


def test_duration():
    assert duration(1_500) == "1.5s"
    assert duration(90_000) == "1m30s"
    assert duration(3_725_000) == "1h02m05s"
