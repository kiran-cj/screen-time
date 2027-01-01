"""The window's contents, driven through mouse and keyboard calls, painted on a recording canvas."""

from datetime import date, datetime

import pytest

from screentime.demo import FakeHost, make_demo_db
from screentime.gfx import Canvas
from screentime.storage import Storage
from screentime.uidata import PALETTE, UiData, format_minutes
from screentime.view import DISCO_MS, HINT_FIRST_MS, HINT_GAP_MS, HINT_TEXT, AppMenu, CatMenu, ScreenTimeView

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


def test_bar_tag_shows_idle_greyed_under_the_time(env):
    view, _, clock = env
    b = next(i for i, b in enumerate(view.snap.buckets) if b.idle_ms >= 60_000)
    view.mouse_move(*center(view, ("bar", b)))
    clock[0] += 1000
    texts = paint(view)
    idle = view.snap.buckets[b].idle_ms
    assert f"{format_minutes(idle)} idle" in texts
    click(view, ("seg", "week"))
    view.mouse_move(*center(view, ("bar", 0)))
    clock[0] += 1000
    texts = paint(view)
    day = view.snap.buckets[0]
    assert f"Mon 14 Dec · {format_minutes(day.active_ms)}" in texts
    assert f"{format_minutes(day.idle_ms)} idle" in texts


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
    clock[0] += HINT_FIRST_MS
    for exe in apps * 2:
        view.mouse_move(*center(view, ("app", exe)))
        clock[0] += 100
        if HINT_TEXT in paint(view):
            shown += 1
        clock[0] += 3000
        view.tick()
        clock[0] += HINT_GAP_MS
    assert view._hint_count == 3 and shown == 3


def test_footer_hint_waits_between_showings(env):
    view, _, clock = env
    a, b = (x.exe for x in view.snap.apps[:2])
    view.mouse_move(*center(view, ("app", a)))
    clock[0] += 100
    assert HINT_TEXT not in paint(view)  # too soon after the window opened
    clock[0] += HINT_FIRST_MS
    view.mouse_move(*center(view, ("app", b)))
    clock[0] += 100
    assert HINT_TEXT in paint(view)
    clock[0] += 3000  # 2.5 s on screen plus the slides
    view.tick()
    view.mouse_move(*center(view, ("app", a)))
    clock[0] += 100
    assert HINT_TEXT not in paint(view)
    clock[0] += HINT_GAP_MS
    view.mouse_move(*center(view, ("app", b)))
    clock[0] += 100
    assert HINT_TEXT in paint(view)


def test_settings_page(env):
    from screentime import __version__

    view, host, _ = env
    click(view, ("settings",))
    texts = paint(view)
    assert "Start with Windows" in texts and not any(t.startswith("Data: ") for t in texts)
    assert f"v{__version__}" in texts and "Release notes" in texts and "Raw data" in texts
    click(view, ("raw-data",))
    assert host.opened == ["data-folder"]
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
    # CJ, Dec 16: the version shows only in the footer; the Updates row shows the status.
    assert f"Version {__version__}" not in texts and texts.count(f"v{__version__}") == 1
    assert "Not checked yet" in texts and "Check now" in texts and "What's new" not in texts
    click(view, ("upd-check",))
    assert host.update_requests == ["check"] and "Checking…" in paint(view)
    view.update_changed(UpdateState(status="available", latest=RELEASE, checked_ms=1))
    texts = paint(view)
    assert "9.9.9 is available" in texts and "Out 15 Dec · 10.2 MB" in texts
    assert "What's new" in texts and "Install" in texts
    view.update_changed(UpdateState(status="downloading", latest=RELEASE, done=4_300_000, total=10_200_000))
    assert "4.3 of 10.2 MB" in paint(view)
    click(view, ("upd-cancel",))
    view.update_changed(UpdateState(status="ready", latest=RELEASE))
    assert "9.9.9 is ready" in paint(view) and "Screen Time will restart" in paint(view)
    click(view, ("upd-install",))
    assert host.update_requests == ["check", "cancel", "install"]
    view.update_changed(UpdateState(status="error", error="Couldn't reach GitHub · no internet?"))
    assert "Try again" in paint(view)
    host.running = False
    assert "Start Screen Time to check" in paint(view)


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
    click(view, ("upd-page", "new"))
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


# ------------------------------------------------------------------ custom icons


def _picture(w=120, h=80):
    from screentime.iconimage import Rgba

    data = bytearray()
    for y in range(h):
        for x in range(w):
            data += bytes((x * 2 % 256, y * 3 % 256, 90, 255))
    return Rgba(w, h, bytes(data))


def _open_panel(view):
    exe = view.snap.apps[0].exe
    click(view, ("app", exe), "right")
    click(view, ("am-icon",))
    return exe


def test_icon_panel_starts_small_and_grows_when_an_image_arrives(env):
    from screentime.view import COMPACT_W, FULL_H, FULL_W, GROW_MS, IconPanel

    view, host, clock = env
    exe = _open_panel(view)
    p = view.menu
    assert isinstance(p, IconPanel) and p.exe == exe and not p.full
    texts = paint(view)
    assert "Drop an image" in texts and "Up to 20 MB" in texts and "Apply" not in texts
    # The panel is placed so the grown one still fits in the window.
    from screentime.view import CH, CW
    assert p.x + FULL_W <= CW - 4 and p.y + FULL_H <= CH - 4
    x0, y0 = p.x, p.y

    assert view.receive_image("Image too large")
    assert "Image too large" in paint(view) and not p.full

    assert view.receive_image(_picture())
    assert p.full and p.error == "" and view.animating()
    clock[0] += GROW_MS / 2
    texts = paint(view)
    assert "Apply" not in texts  # still growing
    assert (p.x, p.y) == (x0, y0)  # the top-left corner stays put
    clock[0] += GROW_MS
    view.tick()
    texts = paint(view)
    assert "Apply" in texts and "Smooth" in texts and "Rounded corners" in texts
    assert "Reset to original" not in texts  # nothing to go back to yet
    assert COMPACT_W < FULL_W


def test_apply_saves_the_icon_and_it_can_be_reset(env):
    from screentime import iconimage as ii

    view, host, clock = env
    exe = _open_panel(view)
    view.receive_image(_picture())
    clock[0] += 1000
    click(view, ("ip-style", "pixel"))
    click(view, ("ip-round",))
    click(view, ("ip-apply",))
    assert view.menu is None and host.icons_reset == [exe]
    saved = view.data.app_icon(exe)
    assert saved.style == "pixel" and saved.rounded
    icon = ii.decode_png(saved.icon)
    assert icon.width == ii.ICON_PX and icon.pixel(0, 0)[3] == 0  # rounded corner

    # Opening it again shows the saved choices at full size, with Reset to original.
    _open_panel(view)
    p = view.menu
    assert p.full and p.style == "pixel" and p.rounded and p.crop == ii.Crop.parse(saved.crop)
    assert "Reset to original" in paint(view)
    click(view, ("ip-reset",))
    assert view.data.app_icon(exe) is None and view.menu is None


def test_crop_square_moves_and_resizes_inside_the_image(env):
    from screentime import iconimage as ii

    view, _, clock = env
    _open_panel(view)
    view.receive_image(_picture(120, 80))
    clock[0] += 1000
    p = view.menu
    assert p.crop == ii.Crop(20, 0, 80)
    x, y = center(view, ("ip-crop", "se"))
    view.mouse_down(x, y)
    view.mouse_move(x - 30, y - 30)
    view.mouse_up(x - 30, y - 30)
    assert p.crop.x == 20 and p.crop.y == 0 and p.crop.side < 80
    small = p.crop.side
    x, y = center(view, ("ip-crop", "move"))
    view.mouse_down(x, y)
    view.mouse_move(x + 500, y + 500)  # far past the edge: stops at the corner
    view.mouse_up(x + 500, y + 500)
    assert p.crop == ii.Crop(120 - small, 80 - small, small)


def test_esc_and_cancel_close_the_panel_without_saving(env):
    view, _, clock = env
    exe = _open_panel(view)
    view.receive_image(_picture())
    view.key("esc")
    assert view.menu is None and view.data.app_icon(exe) is None
    _open_panel(view)
    click(view, ("ip-cancel",))
    assert view.menu is None


def test_dropping_an_image_on_an_app_row(env):
    from screentime.view import IconPanel

    view, _, _ = env
    exe = view.snap.apps[1].exe
    x, y = center(view, ("app", exe))
    assert view.drag_over(x, y) and view.drop_row == exe
    assert not view.drag_over(5, 5)  # not on an app
    view.drag_leave()
    assert view.drop_row is None
    assert view.receive_image(_picture(), x, y)
    assert isinstance(view.menu, IconPanel) and view.menu.exe == exe and view.menu.full
    assert not view.receive_image(_picture(), None, None) or view.menu.exe == exe


def test_paste_goes_to_the_open_menu(env):
    view, _, _ = env
    assert not view.wants_image()
    exe = view.snap.apps[0].exe
    click(view, ("app", exe), "right")
    assert view.wants_image()
    view.paste_text("  My   App ")
    assert view.menu.name_field.text == "My App"
    assert view.receive_image(_picture())  # an image pasted with the app menu open
    assert view.menu.exe == exe and view.menu.full


def test_whats_new_stays_until_installed_and_never_downloads(env):
    """CJ, Dec 16: What's new disappeared after Back once a download started; it must stay until
    the new version is installed, and opening it must not ask the tracker for anything."""
    from screentime.updates import UpdateState

    view, host, _ = env
    click(view, ("settings",))
    for status in ("available", "downloading", "ready", "error"):
        view.update_changed(UpdateState(status=status, latest=RELEASE, done=1, total=10_200_000))
        assert "What's new" in paint(view), status
        click(view, ("upd-notes",))
        assert view.page == "whatsnew"
        click(view, ("back-settings",))
        assert view.page == "settings" and "What's new" in paint(view), status
    assert host.update_requests == []
    view.update_changed(UpdateState(status="installing", latest=RELEASE))
    assert "What's new" not in paint(view)
    view.update_changed(UpdateState(status="uptodate", checked_ms=1))
    assert "What's new" not in paint(view)


def test_apps_under_two_minutes_are_left_out_of_the_lists(env):
    """CJ, Dec 16: apps with under 2 minutes in the day or week shown are hidden from the lists."""
    from dataclasses import replace

    from screentime.view import MIN_APP_MS

    view, _, _ = env
    first, second = view.snap.apps[0], view.snap.apps[1]
    view.snap.apps[0] = replace(first, ms=MIN_APP_MS - 1, name="Blink")
    view.snap.apps[1] = replace(second, ms=MIN_APP_MS, name="Two Minutes")
    shown = [a.exe for a in view.visible_apps()]
    assert first.exe not in shown and second.exe in shown
    texts = paint(view)
    assert "Two Minutes" in texts and "Blink" not in texts
    view.filter = first.category  # a category's own list leaves it out too
    assert first.exe not in [a.exe for a in view.visible_apps()]


def _with_short_apps(view):
    """Make the last three apps of the day short, so the lists leave them out."""
    from dataclasses import replace

    from screentime.view import MIN_APP_MS

    for k, secs in ((-1, 42), (-2, 95), (-3, 110)):
        view.snap.apps[k] = replace(view.snap.apps[k], ms=secs * 1000)
    assert view.hidden_apps() == 3
    return MIN_APP_MS


def test_view_all_row_ends_most_used_and_brings_up_all_apps(env):
    """CJ, Dec 16: "··· +N apps" and "View all" end MOST USED; All apps slides up over Categories."""
    from screentime.view import PANEL_MS

    view, _, clock = env
    _with_short_apps(view)
    click(view, ("more",))
    view.wheel(-50)
    texts = paint(view)
    assert "+3 apps" in texts and "View all" in texts
    click(view, ("all-open",))
    assert view.all_apps
    clock[0] += PANEL_MS
    texts = paint(view)
    assert f"ALL APPS · {len(view.snap.apps)}" in texts
    assert "42s" in texts and "1m 35s" in texts  # under 2 minutes, in seconds
    # Its rows are the apps' own: right-click edits them as anywhere else.
    exe = view.snap.apps[-1].exe
    click(view, ("app", exe), "right")
    assert isinstance(view.menu, AppMenu) and view.menu.exe == exe
    view.key("esc")
    assert view.menu is None and view.all_apps
    view.key("esc")
    assert not view.all_apps
    clock[0] += PANEL_MS
    texts = paint(view)
    assert "CATEGORIES" in texts and not any(t.startswith("ALL APPS") for t in texts)


def test_view_all_row_needs_left_out_apps(env):
    view, _, _ = env
    click(view, ("more",))
    view.wheel(-50)
    assert view.hidden_apps() == 0
    assert "View all" not in paint(view)


def test_hovering_a_bar_shows_only_its_apps_in_all_apps(env):
    """CJ, Dec 16: with All apps up, a hovered bar narrows the list to that hour's (or day's) apps."""
    from screentime.view import LIST_MS, PANEL_MS

    view, _, clock = env
    view.open_all_apps()
    clock[0] += PANEL_MS
    paint(view)
    view.mouse_move(*center(view, ("bar", 10)))
    bucket = view.snap.buckets[10]
    rows = view.all_rows()
    assert {a.exe for a, _ in rows} == set(bucket.by_app)
    assert [ms for _, ms in rows] == sorted(bucket.by_app.values(), reverse=True)
    assert view.animating()
    clock[0] += LIST_MS
    texts = paint(view)
    assert f"ALL APPS · 10:00 · {len(rows)}" in texts
    click(view, ("all-close",))
    assert not view.all_apps


def test_app_menu_icon_lights_up_under_the_mouse(env):
    """D3: a fill and an amber pencil badge only while the mouse is on the icon."""
    view, _, _ = env
    exe = view.snap.apps[0].exe
    click(view, ("app", exe), "right")
    calls = []

    class Circles(RecordingCanvas):
        def circle(self, *a, **k):
            calls.append(a)

    view.paint(Circles())
    assert not calls
    view.mouse_move(*center(view, ("am-icon",)))
    view.paint(Circles())
    assert calls


def test_installed_line_then_checked(env):
    """CJ, Dec 16: after an update, "Installed 12m ago" (minutes for the first hour, then hours);
    after 24 hours the usual "Checked … ago"."""
    from screentime.updates import UpdateState

    view, host, _ = env
    click(view, ("settings",))
    now = host.now_ms()
    cases = ((now - 12 * 60_000, "Installed 12m ago"), (now - 190 * 60_000, "Installed 3h ago"),
             (now - 25 * 3600_000, "Checked 2m ago"))
    for installed, line in cases:
        view.update_changed(UpdateState(status="uptodate", checked_ms=now - 120_000, installed_ms=installed))
        texts = paint(view)
        assert "Latest version" in texts and line in texts and "What's new" not in texts, line


def test_check_now_reuses_a_recent_answer_and_plays_the_easter_egg_once(env):
    from screentime.view import CHECK_REUSE_MS, EGG_TEXT

    view, host, clock = env
    click(view, ("settings",))
    assert EGG_TEXT not in paint(view)
    for _ in range(3):
        click(view, ("upd-check",))
        clock[0] += 500
        view.update_changed(view.update)  # the tracker answered
    assert host.update_requests == ["check"]  # no GitHub spam
    assert view._egg_t0 is not None
    clock[0] += 400
    assert EGG_TEXT in paint(view)
    clock[0] += 5000
    view.tick()
    assert EGG_TEXT not in paint(view) and "Raw data" in paint(view)
    clock[0] += CHECK_REUSE_MS
    for _ in range(3):
        click(view, ("upd-check",))
        clock[0] += 300
        view.update_changed(view.update)
    assert host.update_requests == ["check", "check"] and view._egg_t0 is None  # once per opening


def test_release_notes_page_and_easter_egg_hint(env):
    """The footer's Release notes shows the running version's own notes. Easter eggs only say
    "New easter egg added." until Hint is pressed (CJ, Dec 16)."""
    from screentime import __version__
    from screentime.updates import UpdateState

    view, host, _ = env
    click(view, ("settings",))
    click(view, ("release-notes",))
    texts = paint(view)
    assert view.page == "notes" and "Release notes" in texts
    assert "Notes for this version show up after the next check." in texts
    mine = dict(RELEASE, version=__version__, notes=[
        "Settings shows when the app updated.", "New easter egg added. <!-- egg: press Check now a lot -->"])
    view.update_changed(UpdateState(status="uptodate", checked_ms=1, installed=mine))
    texts = paint(view)
    assert f"VERSION {__version__}" in texts and "New easter egg added." in texts and "Hint" in texts
    assert not any("press Check now" in t for t in texts)
    click(view, ("egg-hint", "press Check now a lot"))
    texts = paint(view)
    assert "Hint: press Check now a lot" in texts and "Hint" not in texts
    click(view, ("upd-page", "mine"))
    assert host.opened == [RELEASE["page"]]
    view.key("esc")
    assert view.page == "settings"


def test_do_not_track_from_the_app_menu(env):
    view, host, _ = env
    exe = view.snap.apps[0].exe
    click(view, ("app", exe), "right")
    click(view, ("am-dnt",))
    assert view.menu is None
    assert exe in view.data.not_tracked().apps
    assert host.not_tracked_changes == 1
    click(view, ("app", exe), "right")
    assert view.menu.ignored  # ticked now; choosing it again tracks the app again
    click(view, ("am-dnt",))
    assert exe not in view.data.not_tracked().apps


def test_not_tracked_page_lists_and_removes(env):
    from screentime import notrack

    view, host, _ = env
    click(view, ("settings",))
    texts = paint(view)
    assert "Not tracked" in texts
    assert f"{len(notrack.GROUPS)} apps  ›" in texts
    click(view, ("nt-open",))
    assert view.page == "nottracked"
    texts = paint(view)
    assert "Windows Search" in texts and "Right-click an app and choose Do Not Track." in texts
    assert ("nt-x", "search") not in [k for k, _ in view._hits]  # × only on hover
    view.mouse_move(*center(view, ("nt-row", "search")))
    paint(view)
    click(view, ("nt-x", "search"))
    assert "search" in view.data.not_tracked().off
    assert host.not_tracked_changes == 1
    assert "Windows Search" not in paint(view)
    view.key("esc")
    assert view.page == "settings"


# ------------------------------------------------------------------ developer settings

def _type(view, text):
    for ch in text:
        view.char(ch)


def test_password_shows_developer_settings_and_decodes_in(env):
    view, host, clock = env
    click(view, ("settings",))
    assert "Developer settings" not in paint(view)
    _type(view, "DevMode")  # capitals count the same
    assert view.dev_unlocked
    texts = paint(view)
    assert "Developer settings" not in texts and "Open ›" not in texts  # still decoding
    clock[0] += 800
    view.tick()
    texts = paint(view)
    assert "Developer settings" in texts and "Open ›" in texts
    click(view, ("back",))
    click(view, ("settings",))
    assert "Developer settings" in paint(view)  # stays until the window closes


def test_wrong_key_ends_the_check_until_settings_opens_again(env):
    view, _, _ = env
    click(view, ("settings",))
    _type(view, "devx")
    _type(view, "devmode")  # too late: the 4th key was wrong
    assert not view.dev_unlocked
    view.key("esc")
    click(view, ("settings",))
    _type(view, "devmode")
    assert view.dev_unlocked


def test_keys_elsewhere_do_not_count(env):
    view, _, _ = env
    _type(view, "devmode")  # main page
    assert not view.dev_unlocked


def test_developer_settings_switch_and_links(env, tmp_path):
    view, host, clock = env
    click(view, ("settings",))
    _type(view, "devmode")
    clock[0] += 800
    view.tick()
    click(view, ("dev-open",))
    assert view.page == "dev"
    texts = paint(view)
    assert "Off · saves every tracking event to a file" in texts
    keys = [k for k, _ in view._hits]
    assert ("dbg-folder",) in keys  # Show in folder always works
    assert ("dbg-open",) not in keys and ("dbg-clear",) not in keys  # no log yet
    click(view, ("dbg-folder",))
    assert host.opened[-1] == "debug-folder"

    click(view, ("dbg-switch",))
    assert host.debug_requests == ["on"]
    assert view.data.get_setting("debug_log") == "1"
    host.debug_size = 1_234_567
    texts = paint(view)
    assert any(t.startswith("On since ") and "1.2 MB · screentime-debug.log" in t for t in texts)
    click(view, ("dbg-open",))
    assert host.opened[-1] == "debug-log"
    click(view, ("dbg-clear",))
    assert host.debug_requests == ["on", "clear"]
    click(view, ("dbg-switch",))
    assert host.debug_requests[-1] == "off" and view.data.get_setting("debug_log") == "0"
    view.key("esc")
    assert view.page == "settings"
