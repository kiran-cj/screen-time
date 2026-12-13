"""Smoke tests that only run on Windows (CI runs them on windows-latest)."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


def test_modules_import_and_basic_queries():
    from screentime import platform_win, tray  # noqa: F401
    from screentime.app import now_ms

    now = now_ms()
    assert platform_win.last_input_utc(now) <= now
    assert isinstance(platform_win.session_locked(), bool)
    platform_win.foreground_exe()  # may be None on a headless runner


def test_cli_report_without_data(tmp_path, capsys):
    from screentime.__main__ import main

    assert main(["--db", str(tmp_path / "none.db"), "report"]) == 0
    assert "No data yet" in capsys.readouterr().out


def test_autostart_command_uses_this_interpreter():
    import sys

    from screentime import autostart

    assert autostart.launch_code() in autostart.command()
    assert isinstance(autostart.is_enabled(), bool)
    assert sys.executable.rsplit("\\", 1)[0] in autostart.command()
