"""Window size: Auto from the screen, your size per monitor, steps and limits."""

import pytest

from screentime import winsize as ws
from screentime.view import CH, CW


class Settings(dict):
    def get_setting(self, key, default=None):
        return self.get(key, default)

    def set_setting(self, key, value):
        self[key] = value


def screen(w, h, dpi=1.0, key="A", frame=(16, 39)):
    return ws.Screen(key, w, h - 48, dpi, *frame)  # less a 48 px taskbar


@pytest.mark.parametrize("name, scr, want", [
    ("1080p at 100%", screen(1920, 1080), 1.0),
    ("laptop 1080p at 150%: never below Windows' scaling", screen(1920, 1080, 1.5), 1.5),
    ("1440p at 100%", screen(2560, 1440), 1.25),
    ("32in 4K at 100%", screen(3840, 2160), 2.0),
    ("4K at 150%", screen(3840, 2160, 1.5), 2.0),
    ("4K at 225%: Windows' scaling wins", screen(3840, 2160, 2.25), 2.25),
    ("portrait 1080 x 1920: width limit", screen(1080, 1920), 1.0),
    ("ultrawide 3440 x 1440: height limit", screen(3440, 1440), 1.25),
    ("8K at 100%: capped at 400%", screen(7680, 4320), 4.0),
])
def test_auto_picks_a_step_from_the_screen(name, scr, want):
    assert ws.auto_scale(scr, CW, CH) == want, name


def test_auto_never_bigger_than_fits_unless_windows_scaling_already_is():
    small = screen(1024, 600)
    assert ws.auto_scale(small, CW, CH) == 1.0
    tiny_but_scaled = screen(1280, 720, 1.5)  # Windows' 150% doesn't fit 720 px: as before Auto
    assert ws.auto_scale(tiny_but_scaled, CW, CH) == 1.5


def test_bigger_smaller_and_back_to_auto():
    s, scr = Settings(), screen(3840, 2160)
    assert ws.info(s, scr, CW, CH) == ws.SizeInfo(True, 200, True, True)
    assert ws.change(s, scr, CW, CH, "bigger")
    assert ws.info(s, scr, CW, CH) == ws.SizeInfo(False, 225, True, True)
    ws.change(s, scr, CW, CH, "smaller")
    ws.change(s, scr, CW, CH, "smaller")
    assert ws.current_scale(s, scr, CW, CH) == 1.75
    assert ws.change(s, scr, CW, CH, "auto")
    assert ws.info(s, scr, CW, CH).auto and ws.current_scale(s, scr, CW, CH) == 2.0
    assert not ws.change(s, scr, CW, CH, "auto")


def test_steps_stop_at_100_percent_and_at_what_fits():
    s, scr = Settings(), screen(1920, 1080)
    assert not ws.change(s, scr, CW, CH, "smaller")
    assert ws.info(s, scr, CW, CH).can_smaller is False
    while ws.change(s, scr, CW, CH, "bigger"):
        pass
    top = ws.current_scale(s, scr, CW, CH)
    assert top == 2.0 and CH * top + 39 <= 1080 - 48
    assert ws.info(s, scr, CW, CH).can_bigger is False


def test_off_grid_windows_scaling_steps_onto_the_grid():
    s, scr = Settings(), screen(3840, 2160, 1.1)
    s[ws.SETTING_PREFIX + "A"] = "1.1"
    ws.change(s, scr, CW, CH, "bigger")
    assert ws.current_scale(s, scr, CW, CH) == 1.25
    s[ws.SETTING_PREFIX + "A"] = "1.1"
    ws.change(s, scr, CW, CH, "smaller")
    assert ws.current_scale(s, scr, CW, CH) == 1.0


def test_your_size_is_per_monitor_and_shrinks_to_fit():
    s = Settings()
    big = screen(3840, 2160, key="DISPLAY2@3840x2160")
    laptop = screen(1920, 1080, 1.5, key="DISPLAY1@1920x1080")
    for _ in range(4):
        ws.change(s, big, CW, CH, "bigger")
    assert ws.current_scale(s, big, CW, CH) == 3.0
    assert ws.info(s, laptop, CW, CH).auto and ws.current_scale(s, laptop, CW, CH) == 1.5
    s[ws.SETTING_PREFIX + laptop.key] = "3"  # e.g. resolution kept, taskbar grew
    assert ws.current_scale(s, laptop, CW, CH) == 2.0


@pytest.mark.parametrize("raw", ["", "abc", "nan", "inf", "0"])
def test_bad_saved_values_mean_auto(raw):
    s, scr = Settings({ws.SETTING_PREFIX + "A": raw}), screen(3840, 2160)
    assert ws.info(s, scr, CW, CH).auto and ws.current_scale(s, scr, CW, CH) == 2.0
