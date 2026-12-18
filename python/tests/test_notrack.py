"""The not-tracked list: matching focused windows, the table, and the one-time cleanup."""

import sqlite3

from conftest import s

from screentime import notrack
from screentime.notrack import Focus, NotTracked
from screentime.storage import Storage

MIN = 60_000


def test_builtin_pieces_are_ignored_on_any_windows_version():
    nt = NotTracked()
    for exe in ("SearchHost.exe", "SearchApp.exe", "SearchUI.exe", "StartMenuExperienceHost.exe",
                "TextInputHost.exe", "Widgets.exe", "CredentialUIBroker.exe", "ScreenClippingHost.exe"):
        assert nt.ignores(Focus(exe)), exe


def test_explorer_only_its_taskbar_and_switchers():
    nt = NotTracked()
    assert nt.ignores(Focus("explorer.exe", "Shell_TrayWnd"))
    assert nt.ignores(Focus("explorer.exe", "XamlExplorerHostIslandWindow"))
    assert nt.ignores(Focus("explorer.exe", "MultitaskingViewFrame"))
    assert not nt.ignores(Focus("explorer.exe", "CabinetWClass"))  # File Explorer
    assert not nt.ignores(Focus("explorer.exe", "Progman"))  # the desktop stays tracked
    assert not nt.ignores(Focus("explorer.exe", "WorkerW"))


def test_menus_tool_and_invisible_windows_of_any_app():
    nt = NotTracked()
    assert nt.ignores(Focus("lghub.exe", "#32768"))
    assert nt.ignores(Focus("vgtray.exe", "SomeTrayWindow", tool=True))
    assert nt.ignores(Focus("whatever.exe", "Hidden", visible=False))
    assert not nt.ignores(Focus("lghub.exe", "Chrome_WidgetWin_1"))


def test_real_apps_and_unknown_exes_stay_tracked():
    nt = NotTracked()
    for exe in ("snippingtool.exe", "systemsettings.exe", "taskmgr.exe", "applicationframehost.exe",
                "screentime.exe", "valorant-win64-shipping.exe"):
        assert not nt.ignores(Focus(exe)), exe
    assert not nt.ignores(Focus(None, "#32768"))  # unreadable exe: never carried


def test_groups_can_be_switched_off_and_apps_added(tmp_path):
    store = Storage(tmp_path / "t.db")
    conn = store.conn
    assert notrack.load(conn).count == len(notrack.GROUPS)
    notrack.remove(conn, "widgets")
    notrack.add_app(conn, "Discord.exe")
    nt = notrack.load(conn)
    assert not nt.ignores(Focus("widgets.exe"))
    assert nt.ignores(Focus("discord.exe"))
    assert nt.count == len(notrack.GROUPS)  # one off, one added
    notrack.remove(conn, "discord.exe")
    assert not notrack.load(conn).ignores(Focus("discord.exe"))


def _spans(conn):
    return [r for r in conn.execute("SELECT exe, start_utc, end_utc FROM spans ORDER BY start_utc")]


def _add(conn, exe, a, b):
    conn.execute("INSERT INTO spans (start_utc, end_utc, exe, span_type, via) "
                 "VALUES (?, ?, ?, 'screen', 'input')",
                 (s(a), s(b), exe))


def test_cleanup_hands_touching_time_to_the_app_before(tmp_path):
    store = Storage(tmp_path / "t.db")
    c = store.conn
    _add(c, "discord.exe", 0, 60)
    _add(c, "searchhost.exe", 60, 68)
    _add(c, "chrome.exe", 68, 100)
    _add(c, "startmenuexperiencehost.exe", 200, 210)  # nothing right before it: dropped
    _add(c, "code.exe", 300, 310)
    _add(c, "searchhost.exe", 310, 350)
    _add(c, "startmenuexperiencehost.exe", 350, 400)  # the run passes the 1-minute cap at 370
    _add(c, "searchhost.exe", 400, 410)  # past the cap: dropped
    result = notrack.run_cleanup(c, tmp_path / "t.db", MIN)
    assert result == (3, 2)
    assert _spans(c) == [
        ("discord.exe", s(0), s(60)), ("discord.exe", s(60), s(68)), ("chrome.exe", s(68), s(100)),
        ("code.exe", s(300), s(310)), ("code.exe", s(310), s(350)), ("code.exe", s(350), s(370)),
    ]
    assert notrack.backup_path(tmp_path / "t.db").exists()
    assert notrack.run_cleanup(c, tmp_path / "t.db", MIN) is None  # only once
    assert notrack.run_cleanup(c, tmp_path / "t.db", MIN, force=True) == (0, 0)


def test_backup_holds_the_old_spans(tmp_path):
    db = tmp_path / "t.db"
    store = Storage(db)
    _add(store.conn, "searchhost.exe", 0, 10)
    notrack.run_cleanup(store.conn, db, MIN)
    old = sqlite3.connect(str(notrack.backup_path(db)))
    assert old.execute("SELECT exe FROM spans").fetchall() == [("searchhost.exe",)]
