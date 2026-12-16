from datetime import date

from screentime.ui_logic import (
    DARK,
    LIGHT,
    SweepDetector,
    TextField,
    checker_pixels,
    day_label,
    decipher,
    mix,
    nice_hours,
    scramble,
    toned,
    week_label,
)


def test_mix_and_toned_colours():
    assert mix("#000000", "#FFFFFF", 0.5) == "#808080"
    assert toned("#5B9CF0") != "#5B9CF0"
    assert DARK.cat("#5B9CF0") == "#5B9CF0"
    assert LIGHT.cat("#5B9CF0") == toned("#5B9CF0")


def test_decipher_settles_left_to_right_and_keeps_letters():
    target = "2h 15m"
    assert decipher(target, 1.0, 1) == target
    early = decipher(target, 0.0, 1)
    assert len(early) == len(target) and early[1] == "h" and early[-1] == "m"
    # Same seed, same frame: stable output.
    assert decipher(target, 0.3, 5) == decipher(target, 0.3, 5)
    # Late in the animation the first digits have settled.
    assert decipher(target, 0.8, 1)[0] == "2"
    assert scramble("no digits", 3) == "no digits"


def test_sweep_needs_five_seconds_of_back_and_forth():
    d = SweepDetector(hold_ms=5000, max_gap_ms=900, min_travel=30)
    t, x, fired = 0, 100, False
    direction = 1
    while t < 7000 and not fired:
        for _ in range(4):
            t += 50
            x += 15 * direction
            fired = fired or d.feed(t, x)
        direction = -direction
    assert fired and 5000 <= t <= 6000


def test_sweep_resets_after_a_pause_and_ignores_jitter():
    d = SweepDetector(hold_ms=1000, max_gap_ms=300, min_travel=30)
    assert not any(d.feed(t, 100 + (t // 10) % 2) for t in range(0, 3000, 10))  # 1 px jitter
    d.reset()
    t, x = 0, 0
    for k in range(6):  # sweeps for 0.6 s
        for _ in range(4):
            t += 25
            x += 10 if k % 2 == 0 else -10
            assert not d.feed(t, x)
    t += 1000  # a long gap breaks the run
    fired = False
    for k in range(8):
        for _ in range(4):
            t += 25
            x += 10 if k % 2 == 0 else -10
            fired = fired or d.feed(t, x)
    assert not fired


def test_text_field_editing():
    f = TextField(max_len=7)
    f.insert("#3FB8")
    f.left()
    f.backspace()
    assert (f.text, f.caret) == ("#3F8", 3)
    f.home()
    f.delete()
    f.end()
    f.insert("B0XYZ\n")
    assert f.text == "3F8B0XY"
    f.set("abc")
    assert f.caret == 3


def test_labels():
    today = date(2026, 12, 15)
    assert day_label(today, today) == "Today, Tue 15 Dec"
    assert day_label(date(2026, 12, 14), today) == "Yesterday, Mon 14 Dec"
    assert day_label(date(2025, 12, 31), today) == "Wed 31 Dec 2025"
    assert week_label(date(2026, 12, 7), today) == "7 – 13 Dec"
    assert week_label(date(2026, 12, 14), today) == "This week, 14 – 20 Dec"
    assert week_label(date(2026, 12, 28), today) == "28 Dec – 3 Jan 2027"
    assert nice_hours(0) == 2 and nice_hours(9 * 3_600_000) == 10


def test_checker_icon_lights_corners_and_centre():
    lit = checker_pixels(18)
    assert lit[3 * 18 + 3]  # top-left cell
    assert not lit[3 * 18 + 9]  # top-middle cell
    assert lit[9 * 18 + 9]  # centre


def test_tracker_watch_closes_the_window_only_after_a_tracker_it_saw_is_gone():
    from screentime.ui_logic import TrackerWatch

    w = TrackerWatch()
    assert not w.lost(False)  # opened with no tracker: stay open
    assert not w.lost(True)
    assert not w.lost(True)
    assert w.lost(False)  # the tracker was ended: close
