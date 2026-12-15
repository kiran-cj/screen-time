from datetime import date

import pytest

from screentime import appnames
from screentime.appnames import choose_name, usable
from screentime.report import build_report, local_day_bounds
from screentime.storage import Storage
from screentime.tracker import Span, State
from screentime.uidata import UiData

DAY = date(2026, 12, 15)
START = local_day_bounds(DAY)[0]
HOUR = 3_600_000


@pytest.fixture
def store(tmp_path):
    s = Storage(tmp_path / "n.db")
    yield s
    s.close()


def test_usable_rejects_generic_and_exe_like_names():
    assert usable("WhatsApp", "whatsapp.root.exe") == "WhatsApp"
    assert usable("WhatsApp.Root", "whatsapp.root.exe") is None
    assert usable("notepad", "notepad.exe") is None
    assert usable("Notepad", "notepad.exe") == "Notepad"
    assert usable("Microsoft® Windows® Operating System", "svchost.exe") is None
    assert usable("  ", "a.exe") is None
    assert usable("Obsidian™", "obsidian.exe") == "Obsidian"
    assert len(usable("x" * 80, "a.exe")) == appnames.MAX_NAME


def test_choose_name_order():
    assert choose_name("zoom.exe", "Zoom Meetings", "Zoom", None) == "Zoom Meetings"
    assert choose_name("app.exe", "", "Product", "Package") == "Product"
    assert choose_name("whatsapp.root.exe", "WhatsApp.Root", None, "WhatsApp") == "WhatsApp"
    assert choose_name("tool.exe", None, None, None) is None


def test_whatsapp_store_exe_is_in_the_built_in_list(store):
    assert appnames.display_name(store.conn, "whatsapp.root.exe") == "WhatsApp"
    cat = store.conn.execute("SELECT category FROM categories WHERE exe = 'whatsapp.root.exe'").fetchone()
    assert cat == ("Social",)


def test_name_priority_custom_then_built_in_then_automatic(store):
    ui = UiData(store.conn)
    store.note_app_path("tool.exe", r"C:\\Tools\\tool.exe", "Handy Tool")
    store.note_app_path("chrome.exe", r"C:\\Chrome\\chrome.exe", "Chrome Browser")
    store.flush(START, None, State.STOPPED)
    names = appnames.names(store.conn)
    assert names["tool.exe"] == "Handy Tool"  # automatic
    assert names["chrome.exe"] == "Google Chrome"  # built-in list beats automatic
    assert ui.rename_app("chrome.exe", "  My   Browser ") == "My Browser"
    assert ui.rename_app("chrome.exe", "") == "Google Chrome"
    # Assigning a category to an unknown app keeps its automatic name.
    ui.assign_app("tool.exe", "Development")
    assert appnames.display_name(store.conn, "tool.exe") == "Handy Tool"
    assert appnames.display_name(store.conn, "never.exe") == "never.exe"


def test_apps_needing_names(store):
    ui = UiData(store.conn)
    store.note_app_path("a.exe", r"C:\\a.exe")
    store.note_app_path("b.exe", r"C:\\b.exe", "")
    store.flush(START, None, State.STOPPED)
    assert ui.apps_needing_names() == [("a.exe", r"C:\\a.exe")]
    ui.set_auto_name("a.exe", "Alpha")
    assert ui.apps_needing_names() == []


def test_report_and_window_use_the_same_name(store):
    ui = UiData(store.conn)
    store.add_span(Span(START + 9 * HOUR, START + 10 * HOUR, "tool.exe"))
    store.note_app_path("tool.exe", r"C:\\tool.exe", "Handy Tool")
    store.flush(START + 11 * HOUR, None, State.STOPPED)
    ui.rename_app("tool.exe", "Tool")
    assert [a.name for a in build_report(store.conn, DAY).apps] == ["Tool"]
    assert [a.name for a in ui.day_view(DAY, START + 11 * HOUR, today=DAY).apps] == ["Tool"]


def test_report_on_a_database_without_the_names_table(tmp_path):
    import sqlite3

    conn = sqlite3.connect(tmp_path / "old.db")
    conn.execute("CREATE TABLE categories (exe TEXT, display_name TEXT, category TEXT)")
    conn.execute("INSERT INTO categories VALUES ('code.exe', 'Visual Studio Code', 'Development')")
    assert appnames.names(conn) == {"code.exe": "Visual Studio Code"}
