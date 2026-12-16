"""The "Screen Time" Start menu shortcut (Windows search shows the app by that name)."""

import sys
from pathlib import Path
from types import SimpleNamespace

from screentime import shortcut

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))


def test_link_path_is_in_the_users_start_menu():
    link = shortcut.link_path(r"C:\Users\cj\AppData\Roaming")
    assert link.name == "Screen Time.lnk"
    assert link.parent.parts[-4:] == ("Microsoft", "Windows", "Start Menu", "Programs")
    assert shortcut.link_path("") is None


def test_needs_update_when_missing_or_moved(tmp_path):
    link, marker, exe = tmp_path / "Screen Time.lnk", tmp_path / "start-menu.txt", tmp_path / "ScreenTime.exe"
    assert shortcut.needs_update(link, marker, exe)  # no shortcut yet
    link.write_bytes(b"lnk")
    assert shortcut.needs_update(link, marker, exe)  # made by someone else, or before the marker
    marker.write_text(str(exe), encoding="utf-8")
    assert not shortcut.needs_update(link, marker, exe)
    assert shortcut.needs_update(link, marker, tmp_path / "moved" / "ScreenTime.exe")


def test_command_passes_paths_through_the_environment():
    exe = Path(r"C:\Apps\it's here\ScreenTime.exe")
    args, env = shortcut.command(Path(r"C:\x\Screen Time.lnk"), exe)
    assert args[0] == "powershell.exe" and str(exe) not in " ".join(args)
    assert env["ST_TARGET"] == str(exe) and env["ST_ARGS"] == "run --open-window"
    assert env["ST_NAME"] == "Screen Time"


def test_ensure_writes_the_marker_after_powershell_succeeds(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    db, exe = tmp_path / "screentime.db", tmp_path / "ScreenTime.exe"
    calls = []

    def run(args, env, **_):
        calls.append(env["ST_LNK"])
        Path(env["ST_LNK"]).write_bytes(b"lnk")
        return SimpleNamespace(returncode=0, stderr=b"")

    shortcut.ensure(exe, db, run).join()
    assert shortcut.marker_path(db).read_text(encoding="utf-8") == str(exe)
    assert shortcut.ensure(exe, db, run) is None and len(calls) == 1  # already right: nothing runs


def test_ensure_leaves_no_marker_when_powershell_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    db = tmp_path / "screentime.db"
    fail = lambda *a, **k: SimpleNamespace(returncode=1, stderr=b"blocked")  # noqa: E731
    shortcut.ensure(tmp_path / "ScreenTime.exe", db, fail).join()
    assert not shortcut.marker_path(db).exists()


def test_exe_version_info_names_the_app():
    import build_exe

    text = build_exe.version_info("0.3.12")
    assert "StringStruct('FileDescription', 'Screen Time')" in text
    assert "StringStruct('ProductName', 'Screen Time')" in text
    assert "filevers=(0, 3, 12, 0)" in text and "StringStruct('FileVersion', '0.3.12')" in text
    from screentime import __version__

    assert build_exe.current_version() == __version__
