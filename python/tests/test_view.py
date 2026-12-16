"""The window's contents, driven through mouse and keyboard calls, painted on a recording canvas."""

from datetime import date, datetime

import pytest

from screentime.demo import FakeHost, make_demo_db
from screentime.gfx import Canvas
from screentime.storage import Storage
from screentime.uidata import PALETTE, UiData
from screentime.view import DISCO_MS, HINT_TEXT, AppMenu, CatMenu, ScreenTimeView

TODAY = date(2026, 12, 15)
NOW = datetime(2026, 12, 15, 16, 2)


class RecordingCanvas(Canvas):
    """Keeps the text it was asked to draw; measures every character as 6 px."""

    def __init__(self):
        self.texts = []
        self.clips = 0

    def rect(self, *a, **k): pass
    def frame(self, *a, **k): pass
    def circle(self, *a, **k): pass
    def ring(self, *a, **k): pass
    def line(self, *a, **k): pass
    def polygon(self, *a, **k): pass
    def polyline(self, *a, **k): pass

    def text(self, x, y, w, h, s, font, color, align="l"):
        self.texts.append(s)

    def measure(self, s, font):
        return 6.0 * len(s)

    def push_clip(self, *a):
        self.clips += 1

    def pop_clip(self):
        self.clips -= 1


@pytest.fixture(scope="module")
def demo_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("demo") / "demo.db"
    make_demo_db(path, TODAY, NOW)
    return path


@pytest.fixture
def env(demo_db, tmp_path):
    copy = tmp_path / "v.db"
    copy.write_bytes(demo_db.read_bytes())
    store = Storage(copy)
    clock = [0.0]
    host = FakeHost(NOW)
    view = ScreenTimeView(UiData(store.conn), host, clock=lambda: clock[0], today=lambda: TODAY, seed=1)
    view.reload()
    yield view, host, clock
    store.close()


def paint(view):
    canvas = RecordingCanvas()
    view.paint(canvas)
    assert canvas.clips == 0
    return canvas.texts


def center(view, key):
    paint(view)
    for k, (x, y, w, h) in view._hits:
        if k == key:
            return x + w / 2, y + h / 2
    raise AssertionError(f"{key} not drawn")


def click(view, key, button="left"):
    x, y = center(view, key)
    view.mouse_down(x, y, button)
    if button == "left":
        view.mouse_up(x, y, button)


def test_day_view_paints_the_sections(env):
    view, host, _ = env
    texts = paint(view)
    assert "Today, Tue 15 Dec" in texts
    assert "CATEGORIES" in texts and "MOST USED" in texts and "Idle" in texts
    assert any(t.endswith("from your daily average (" + t.split("(")[-1]) for t in texts if "%" in t)
    assert "Settings" in texts


def test_hover_bar_shows_tag_and_hour_values(env):
    view, _, clock = env
    view.mouse_move(*center(view, ("bar", 10)))
    assert view.bar == 10
    clock[0] += 1000
    texts = paint(view)
    assert any(t.startswith("10:00 · ") for t in texts)
    values, idle, scale = view.category_values()
    assert scale == 3_600_000 and sum(values.values()) == view.snap.buckets[10].active_ms
    view.mouse_leave()
    assert view.bar is None


def test_week_navigation_and_keyboard(env):
    view, _, _ = env
    click(view, ("seg", "week"))
    assert view.kind == "week" and len(view.snap.buckets) == 7
    assert not view.snap.has_next
    view.key("left")
    assert view.monday == date(2026, 12, 7)
    click(view, ("seg", "day"))
    assert view.day == date(2026, 12, 13)  # the Sunday of the week shown
    click(view, ("next",))
    assert view.day == date(2026, 12, 14)


def test_app_menu_assigns_a_category(env):
    view, _, _ = env
    exe = view.snap.apps[0].exe
    click(view, ("app", exe), "right")
    assert isinstance(view.menu, AppMenu)
    assert view.snap.apps[0].name in paint(view) and "Category" not in paint(view)
    click(view, ("am-cat", "Social"))
    assert view.menu is None
    assert next(a for a in view.snap.apps if a.exe == exe).category == "Social"


def test_rename_an_app_by_typing_in_its_menu(env):
    view, host, _ = env
    exe = "chrome.exe"
    click(view, ("app", exe), "right")
    assert "Google Chrome" in paint(view)
    view.mouse_move(*center(view, ("am-name",)))
    assert host.cursor == "ibeam"
    for ch in "Chrome":  # typing replaces the shown name, nothing to clear first
        view.char(ch)
    assert "Chrome" in paint(view) and view.menu.focus
    view.key("enter")
    assert view.menu is None
    assert next(a for a in view.snap.apps if a.exe == exe).name == "Chrome"
    # Esc while typing keeps the name.
    click(view, ("app", exe), "right")
    view.char("X")
    view.key("esc")
    assert view.menu is not None and not view.menu.focus
    view.key("esc")
    # An empty name goes back to the automatic or built-in one.
    click(view, ("app", exe), "right")
    click(view, ("am-name",))
    view.key("enter")
    assert next(a for a in view.snap.apps if a.exe == exe).name == "Google Chrome"


def test_new_category_from_app_menu(env):
    view, _, _ = env
    exe = view.snap.apps[1].exe
    click(view, ("app", exe), "right")
    click(view, ("am-new",))
    m = view.menu
    assert isinstance(m, CatMenu) and m.name is None and m.color == view.data.free_colors()[0]
    for ch in "Learning":
        view.char(ch)
    view.key("enter")
    assert view.menu is None
    names = [c.name for c in view.cats]
    assert names[-2:] == ["Learning", "Other"]
    assert next(a for a in view.snap.apps if a.exe == exe).category == "Learning"


def test_category_menu_rename_recolour_and_errors(env):
    view, _, _ = env
    click(view, ("cat", "Social"), "right")
    assert isinstance(view.menu, CatMenu) and view.menu.name == "Social"
    # A colour another category uses is refused.
    dev_color = next(c.color for c in view.cats if c.name == "Development")
    click(view, ("cm-hex",))
    for _ in range(7):
        view.key("back")
    for ch in dev_color:
        view.char(ch)
    view.key("enter")
    assert view.menu.hex_error == "Colour in use"
    view.key("back")
    view.key("back")
    for ch in "zz":
        view.char(ch)
    view.key("enter")
    assert view.menu.hex_error == "Invalid code"
    view.key("esc")
    # A free swatch recolours at once.
    free = view.data.free_colors()[0]
    click(view, ("cm-sw", PALETTE.index(free)))
    assert next(c.color for c in view.cats if c.name == "Social") == free
    # Typing goes to the name; Enter renames.
    for ch in "Chat":
        view.char(ch)
    view.key("enter")
    assert view.menu is None
    assert "Chat" in [c.name for c in view.cats] and "Social" not in [c.name for c in view.cats]


def test_delete_asks_first_and_other_cannot_be_deleted(env):
    view, _, _ = env
    click(view, ("cat", "Other"), "right")
    assert not view.menu.deletable
    view.key("esc")
    assert view.menu is None
    click(view, ("cat", "Entertainment"), "right")
    click(view, ("cm-del",))
    texts = paint(view)
    assert "Delete Entertainment?" in texts and "Its apps move to Other" in texts
    click(view, ("cm-yes",))
    assert "Entertainment" not in [c.name for c in view.cats]


def test_drag_reorders_and_click_filters(env):
    view, host, _ = env
    x, y = center(view, ("cat", "Social"))
    view.mouse_down(x, y)
    view.mouse_move(x, y - 45)
    assert view.drag.active and host.cursor == "move"
    view.mouse_up(x, y - 45)
    names = [c.name for c in view.cats]
    assert names.index("Social") < names.index("Productivity")
    click(view, ("cat", "Development"))
    assert view.filter == "Development"
    assert all(a.category == "Development" for a in view.visible_apps())
    assert "MOST USED · DEVELOPMENT" in paint(view)
    click(view, ("cat", "Development"))
    assert view.filter is None


def test_show_more_scrolls_in_place(env):
    view, _, _ = env
    paint(view)
    assert len(view.snap.apps) > view.rows_fit
    click(view, ("more",))
    assert view.expanded and "Show less" in paint(view)
    view.wheel(-1)
    assert view.scroll > 0
    click(view, ("more",))
    assert not view.expanded and view.scroll == 0


def test_footer_hint_shows_at_most_three_times(env):
    view, _, clock = env
    apps = [a.exe for a in view.snap.apps[:4]]
    shown = 0
    for exe in apps * 2:
        view.mouse_move(*center(view, ("app", exe)))
        clock[0] += 100
        if HINT_TEXT in paint(view):
            shown += 1
        clock[0] += 5000
        view.tick()
    assert view._hint_count == 3 and shown == 3


def test_settings_page(env):
    view, host, _ = env
    click(view, ("settings",))
    texts = paint(view)
    assert "Start with Windows" in texts and any(t.startswith("Data: ") for t in texts)
    click(view, ("pause",))
    assert host.pause_requests == 1
    click(view, ("autostart",))
    assert host.autostart is False
    click(view, ("theme", "light"))
    assert view.theme.name == "light" and view.data.get_setting("ui_theme") == "light"
    view.key("esc")
    assert view.page == "main"


RELEASE = {"version": "9.9.9", "published": "2026-12-15", "page": "https://github.com/r/tag/v9.9.9",
           "notes": ["Apps show their real names.", "Rename any app from its menu."],
           "exe_url": "https://x/exe", "exe_size": 10_200_000, "sha256": ""}


def test_updates_section_follows_the_tracker(env):
    from screentime import __version__
    from screentime.updates import UpdateState

    view, host, clock = env
    click(view, ("settings",))
    texts = paint(view)
    assert f"Version {__version__}" in texts and "Last checked: never" in texts
    click(view, ("upd-check",))
    assert host.update_requests == ["check"] and "Checking…" in paint(view)
    view.update_changed(UpdateState(status="available", latest=RELEASE, checked_ms=1))
    texts = paint(view)
    assert "9.9.9 is out (15 Dec) · 10.2 MB" in texts and "What's new" in texts and "Install" in texts
    view.update_changed(UpdateState(status="downloading", latest=RELEASE, done=4_300_000, total=10_200_000))
    assert "4.3 of 10.2 MB" in paint(view)
    click(view, ("upd-cancel",))
    view.update_changed(UpdateState(status="ready", latest=RELEASE))
    assert "9.9.9 is downloaded · Screen Time will restart" in paint(view)
    click(view, ("upd-install",))
    assert host.update_requests == ["check", "cancel", "install"]
    view.update_changed(UpdateState(status="error", error="Couldn't reach GitHub · no internet?"))
    assert "Try again" in paint(view)
    host.running = False
    assert "Start Screen Time to check for updates" in paint(view)


def test_update_automatically_switch(env):
    view, host, _ = env
    click(view, ("settings",))
    click(view, ("auto-update",))
    assert view.data.get_setting("auto_update") == "1" and host.update_requests == ["settings"]
    click(view, ("auto-update",))
    assert view.data.get_setting("auto_update") == "0"


def test_whats_new_page_and_settings_dot(env):
    from screentime.updates import UpdateState

    view, host, _ = env
    assert "Settings" in paint(view) and not view.update_dot()
    view.update_changed(UpdateState(status="available", latest=RELEASE))
    assert view.update_dot()
    click(view, ("settings",))
    click(view, ("upd-notes",))
    texts = paint(view)
    assert view.page == "whatsnew" and "VERSION 9.9.9" in texts and "Apps show their real names." in texts
    assert "Install 9.9.9" in texts
    click(view, ("upd-page",))
    assert host.opened == ["https://github.com/r/tag/v9.9.9"]
    view.key("esc")
    assert view.page == "settings"
    host.installable = False  # running from source: GitHub instead of Install
    texts = paint(view)
    assert "Open on GitHub" in texts and "Install" not in texts


def test_status_line(env):
    view, host, _ = env
    view.updated_at = NOW
    assert view.status()[1] == "Updated 16:02"
    view.set_idle(True)
    assert view.status()[1] == "Idle · paused at 16:02"
    view.paused = True
    assert view.status()[1] == "Paused"
    host.running = False
    assert view.status()[1] == "Tracker not running"


def test_disco_after_sweeping_the_bars(env):
    view, _, clock = env
    x0, y = center(view, ("bar", 8))
    x = x0
    direction = 1
    while not view.disco() and clock[0] < 8000:
        for _ in range(4):
            clock[0] += 50
            x += 15 * direction
            view.mouse_move(x, y)
        direction = -direction
    assert view.disco() and clock[0] >= 5000
    paint(view)
    clock[0] += DISCO_MS + 10
    view.tick()
    assert not view.disco()


def test_first_week_text(tmp_path):
    path = tmp_path / "new.db"
    make_demo_db(path, TODAY, NOW, days=2)
    store = Storage(path)
    view = ScreenTimeView(UiData(store.conn), FakeHost(NOW), today=lambda: TODAY)
    view.reload()
    assert view.compare_text() == (None, "First week · averages start after 7 days")
    store.close()


def test_pillow_render(env, tmp_path):
    pytest.importorskip("PIL")
    from screentime.demo import render

    view, _, _ = env
    render(view, tmp_path / "day.png", scale=1)
    assert (tmp_path / "day.png").stat().st_size > 1000


def test_window_size_row(env):
    view, host, _ = env
    click(view, ("settings",))
    texts = paint(view)
    assert "Window size" in texts and "Auto" in texts and "100%" in texts
    keys = [k for k, _ in view._hits]
    assert ("size", "auto") not in keys and ("size", "smaller") not in keys  # Auto on; 100% is the floor
    click(view, ("size", "bigger"))
    assert "125%" in paint(view) and ("size", "auto") in [k for k, _ in view._hits]
    click(view, ("size", "smaller"))
    click(view, ("size", "auto"))
    assert host.window_size().auto and host.window_size().percent == 100
