import sqlite3
from datetime import date, timedelta

import pytest

from screentime.report import local_day_bounds
from screentime.storage import Storage
from screentime.tracker import Reason, Span, State, StateChange
from screentime.uidata import EditError, UiData, format_app_time, format_minutes, normalise_hex, week_start

DAY = date(2026, 12, 15)  # a Tuesday
START, END = local_day_bounds(DAY)
MIN = 60_000
HOUR = 60 * MIN


@pytest.fixture
def store(tmp_path):
    s = Storage(tmp_path / "ui.db")
    yield s
    s.close()


@pytest.fixture
def ui(store):
    return UiData(store.conn)


def add_spans(store, *spans, states=(), state=State.STOPPED, now=None):
    for sp in spans:
        store.add_span(sp)
    for ch in states:
        store.add_state(ch)
    store.flush(now or END, None, state)


def at(day: date, hour: float) -> int:
    return local_day_bounds(day)[0] + int(hour * HOUR)


def test_defaults_are_ordered_with_unique_colours(ui):
    cats = ui.categories()
    assert [c.name for c in cats][:3] == ["Development", "Browsing", "Productivity"]
    assert cats[-1].is_other and cats[-1].name == "Other"
    assert len({c.color for c in cats}) == len(cats)


def test_day_view_hours_categories_and_apps(store, ui):
    add_spans(
        store,
        Span(at(DAY, 9), at(DAY, 9.5), "code.exe"),
        Span(at(DAY, 9.5), at(DAY, 10.25), "chrome.exe"),
        Span(at(DAY, 10.25), at(DAY, 10.5), "mystery.exe"),
        Span(at(DAY, 11), at(DAY, 12), "spotify.exe", "background_audio", None),
    )
    v = ui.day_view(DAY, END, today=DAY)
    assert len(v.buckets) == 24
    assert v.buckets[9].active_ms == HOUR
    assert v.buckets[9].by_category == {"Development": 30 * MIN, "Browsing": 30 * MIN}
    assert v.buckets[10].by_category == {"Browsing": 15 * MIN, "Other": 15 * MIN}
    assert v.buckets[9].by_app == {"code.exe": 30 * MIN, "chrome.exe": 30 * MIN}
    assert v.buckets[10].by_app == {"chrome.exe": 15 * MIN, "mystery.exe": 15 * MIN}
    assert v.buckets[11].active_ms == 0  # background audio never counts
    assert v.total_ms == 90 * MIN
    assert [a.exe for a in v.apps] == ["chrome.exe", "code.exe", "mystery.exe"]
    assert v.apps[-1].uncategorised and v.apps[-1].category == "Other"
    assert v.average_ms is None and v.compare_pct is None
    assert not v.has_next


def test_idle_comes_from_state_log_and_is_not_in_total(store, ui):
    add_spans(
        store,
        Span(at(DAY, 14), at(DAY, 14.5), "code.exe"),
        states=[
            StateChange(at(DAY, 14.5), State.ACTIVE, State.IDLE, Reason.IDLE_TIMEOUT),
            StateChange(at(DAY, 14.75), State.IDLE, State.ACTIVE, Reason.INPUT_RESUMED),
        ],
    )
    v = ui.day_view(DAY, END, today=DAY)
    assert v.buckets[14].idle_ms == 15 * MIN
    assert v.idle_ms == 15 * MIN
    assert v.total_ms == 30 * MIN


def test_open_idle_period_runs_to_now(store, ui):
    add_spans(store, states=[StateChange(at(DAY, 16), State.ACTIVE, State.IDLE, Reason.IDLE_TIMEOUT)],
              state=State.IDLE, now=at(DAY, 16.1))
    v = ui.day_view(DAY, at(DAY, 16.5), today=DAY)
    assert v.buckets[16].idle_ms == 30 * MIN


def test_average_needs_seven_earlier_days(store, ui):
    for back in range(1, 7):
        d = DAY - timedelta(days=back)
        store.add_span(Span(at(d, 9), at(d, 11), "code.exe"))
    store.flush(END, None, State.STOPPED)
    assert ui.day_view(DAY, END, today=DAY).average_ms is None
    d = DAY - timedelta(days=7)
    add_spans(store, Span(at(d, 9), at(d, 13), "code.exe"))
    add_spans(store, Span(at(DAY, 9), at(DAY, 10), "code.exe"))
    v = ui.day_view(DAY, END, today=DAY)
    assert v.average_ms == (6 * 2 * HOUR + 4 * HOUR) // 7
    assert v.compare_pct == round((HOUR - v.average_ms) * 100 / v.average_ms)
    assert v.scale_ms == v.average_ms
    assert v.has_prev


def test_week_view_compares_with_last_week(store, ui):
    monday = week_start(DAY)
    prev = monday - timedelta(days=7)
    add_spans(store, Span(at(prev, 9), at(prev, 11), "code.exe"),
              Span(at(monday, 9), at(monday, 12), "code.exe"))
    v = ui.week_view(monday, END, today=DAY)
    assert len(v.buckets) == 7 and v.buckets[0].active_ms == 3 * HOUR
    # 1.5 h a day so far against 2 h over the whole week before.
    assert v.compare_pct == round((3 * HOUR / 2 - 2 * HOUR / 7) * 100 / (2 * HOUR / 7))
    assert v.per_day_ms == 3 * HOUR // 2  # Monday and Tuesday so far
    assert v.has_prev and not v.has_next


def test_rename_updates_apps_too(ui):
    ui.rename_category("Social", "Chat")
    assert "Chat" in [c.name for c in ui.categories()]
    assert ui.conn.execute("SELECT category FROM categories WHERE exe='discord.exe'").fetchone() == ("Chat",)
    with pytest.raises(EditError, match="Name in use"):
        ui.rename_category("Chat", "development")
    with pytest.raises(EditError, match="Name in use"):
        ui.rename_category("Chat", "Idle")


def test_colours_are_validated_and_unique(ui):
    assert ui.recolor_category("Development", "3fb8b0") == "#3FB8B0"
    with pytest.raises(EditError, match="Invalid code"):
        ui.recolor_category("Development", "#3FB8G0")
    with pytest.raises(EditError, match="Colour in use"):
        ui.recolor_category("Browsing", "#3fb8b0")


def test_create_assign_delete(store, ui):
    add_spans(store, Span(at(DAY, 9), at(DAY, 10), "anki.exe"))
    cat = ui.create_category("Learning", ui.free_colors()[0], exe="anki.exe")
    names = [c.name for c in ui.categories()]
    assert names.index("Learning") == len(names) - 2  # just above Other
    assert ui.day_view(DAY, END, today=DAY).by_category == {"Learning": HOUR}
    assert cat.color not in ui.free_colors()
    ui.delete_category("Learning")
    assert ui.day_view(DAY, END, today=DAY).by_category == {"Other": HOUR}
    with pytest.raises(EditError):
        ui.delete_category("Other")


def test_reorder(ui):
    names = [c.name for c in ui.categories()]
    ui.reorder_categories(["Entertainment"] + [n for n in names if n != "Entertainment"])
    assert ui.categories()[0].name == "Entertainment"


def test_unknown_category_names_get_a_definition(ui):
    ui.conn.execute("INSERT INTO categories VALUES ('x.exe', 'X', 'Gaming')")
    cat = {c.name: c for c in ui.categories()}["Gaming"]
    assert cat.color.startswith("#")


def test_schema_v1_database_is_upgraded(tmp_path):
    path = tmp_path / "old.db"
    Storage(path).close()
    conn = sqlite3.connect(path)
    conn.execute("UPDATE meta SET value='1' WHERE key='schema_version'")
    conn.execute("DROP TABLE category_defs")
    conn.commit()
    conn.close()
    s = Storage(path)
    assert s.get_meta("schema_version") == "5"
    s.close()


def test_helpers():
    assert format_minutes(64 * MIN) == "1h 4m"
    assert format_minutes(0) == "0m"
    assert format_app_time(95_000) == "1m 35s" and format_app_time(42_000) == "42s"
    assert format_app_time(2 * MIN) == "2m" and format_app_time(64 * MIN) == "1h 4m"
    assert normalise_hex(" #a1b2c3 ") == "#A1B2C3"
    with pytest.raises(EditError):
        normalise_hex("#12345")


def test_custom_icons_saved_replaced_and_cleared(tmp_path):
    import sqlite3

    from screentime.uidata import AppIcon

    s = Storage(tmp_path / "i.db")
    data = UiData(s.conn)
    assert data.app_icon("code.exe") is None
    data.set_app_icon(AppIcon("code.exe", b"png1", b"src", "0,0,10", "smooth", False))
    data.set_app_icon(AppIcon("code.exe", b"png2", None, None, "pixel", True))
    got = data.app_icon("code.exe")
    assert (got.icon, got.source, got.style, got.rounded) == (b"png2", None, "pixel", True)
    assert data.custom_icon_exes() == {"code.exe"}
    data.clear_app_icon("code.exe")
    assert data.app_icon("code.exe") is None
    s.close()
    # A database from before custom icons (no table) simply has none.
    bare = UiData(sqlite3.connect(":memory:"))
    assert bare.app_icon("code.exe") is None and bare.custom_icon_exes() == set()
