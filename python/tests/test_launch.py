"""How the app starts copies of itself, from source and as ScreenTime.exe."""

import struct
import sys
from pathlib import Path

from screentime import autostart, launch, storage

PACKAGING = Path(__file__).resolve().parents[1] / "packaging"


def test_from_source_runs_the_package(monkeypatch):
    monkeypatch.delattr(sys, "frozen", raising=False)
    cmd = launch.self_command(["window"])
    assert cmd[1:] == ["-m", "screentime", "window"]
    env = launch.child_env()
    assert str(launch.package_root()) in env["PYTHONPATH"]
    assert "PYINSTALLER_RESET_ENVIRONMENT" not in env


def test_report_from_pythonw_uses_python(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "executable", str(tmp_path / "pythonw.exe"))
    assert launch.interpreter(console=True) == tmp_path / "python.exe"


def test_frozen_runs_the_exe_itself(monkeypatch, tmp_path):
    exe = tmp_path / "Screen Time" / "ScreenTime.exe"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "_MEI123"), raising=False)
    monkeypatch.delenv("SCREENTIME_SCHEMA_DIR", raising=False)

    assert launch.self_command(["report", "--wait"], console=True) == [str(exe), "report", "--wait"]
    assert launch.child_env()["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert autostart.command() == f'"{exe}"'
    assert storage.schema_dir() == tmp_path / "_MEI123" / "schema"


def test_exe_icon_is_a_valid_ico(monkeypatch):
    monkeypatch.syspath_prepend(str(PACKAGING))
    from make_icon import SIZES, ico

    data = ico()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind, count) == (0, 1, len(SIZES))
    for i in range(count):
        *_, length, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
        assert data[offset:offset + 8] == b"\x89PNG\r\n\x1a\n"
        assert offset + length <= len(data)
