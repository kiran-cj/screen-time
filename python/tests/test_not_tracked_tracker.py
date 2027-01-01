"""Not-tracked Windows pieces: their time goes to the app before them, for at most a minute."""

from conftest import s

from screentime.tracker import State


def test_search_time_goes_to_the_app_before(tracker, rec):
    tracker.start(s(0), "discord.exe", locked=False)
    tracker.ignored_focus(s(60))  # Windows Search for 8 s
    tracker.foreground_changed(s(68), "chrome.exe")
    tracker.shutdown(s(100))
    assert rec.screen() == [
        ("discord.exe", s(0), s(68), "input"),
        ("chrome.exe", s(68), s(100), "input"),
    ]


def test_back_to_the_same_app_is_one_span(tracker, rec):
    tracker.start(s(0), "discord.exe", locked=False)
    tracker.ignored_focus(s(10))
    tracker.ignored_focus(s(12))  # Start, then Search: still one carry
    tracker.foreground_changed(s(20), "discord.exe")
    tracker.shutdown(s(30))
    assert rec.screen() == [("discord.exe", s(0), s(30), "input")]


def test_carry_is_capped_at_one_minute_on_the_timer(tracker, rec):
    tracker.start(s(0), "discord.exe", locked=False)
    tracker.ignored_focus(s(10))
    tracker.idle_check(s(90), last_input=s(89))  # still busy in Quick Settings
    assert tracker.open_span is None
    assert tracker.state is State.ACTIVE
    tracker.foreground_changed(s(120), "chrome.exe")
    tracker.shutdown(s(130))
    assert rec.screen() == [
        ("discord.exe", s(0), s(70), "input"),
        ("chrome.exe", s(120), s(130), "input"),
    ]


def test_cap_applies_when_the_next_app_comes_before_the_timer(tracker, rec):
    tracker.start(s(0), "discord.exe", locked=False)
    tracker.ignored_focus(s(10))
    tracker.foreground_changed(s(100), "discord.exe")
    tracker.shutdown(s(110))
    assert rec.screen() == [
        ("discord.exe", s(0), s(70), "input"),
        ("discord.exe", s(100), s(110), "input"),
    ]


def test_ignored_focus_does_not_count_as_activity(tracker, rec):
    tracker.start(s(0), "code.exe", locked=False)
    tracker.idle_check(s(240), last_input=s(50))
    assert tracker.state is State.IDLE
    tracker.ignored_focus(s(300))  # a sign-in prompt pops up on its own
    tracker.idle_check(s(330), last_input=s(50))
    assert tracker.state is State.IDLE


def test_no_app_before_after_sign_in(tracker, rec):
    tracker.start(s(0), "startmenuexperiencehost.exe", locked=False, ignored=True)
    assert tracker.open_span is None
    tracker.foreground_changed(s(5), "chrome.exe")
    tracker.shutdown(s(20))
    assert rec.screen() == [("chrome.exe", s(5), s(20), "input")]


def test_untouched_after_sign_in_is_all_idle(tracker, rec):
    # CJ's case: sign in, touch nothing for 3 minutes: no app gets any of it, all of it is idle.
    tracker.start(s(0), "explorer.exe", locked=False)  # the desktop is tracked
    tracker.idle_check(s(30), last_input=s(0))
    tracker.idle_check(s(210), last_input=s(0))
    assert tracker.state is State.IDLE
    assert rec.screen() == []
    assert rec.transitions()[-1] == ("ACTIVE", "IDLE", "idle_timeout", s(0))


def test_untouched_in_start_menu_after_sign_in_is_all_idle(tracker, rec):
    tracker.start(s(0), "startmenuexperiencehost.exe", locked=False, ignored=True)
    tracker.idle_check(s(210), last_input=s(0))
    assert tracker.state is State.IDLE
    assert rec.screen() == []


def test_input_after_idle_in_search_gives_a_fresh_carry(tracker, rec):
    tracker.start(s(0), "discord.exe", locked=False)
    tracker.ignored_focus(s(20))
    tracker.idle_check(s(240), last_input=s(20))  # went idle with Search open
    assert tracker.state is State.IDLE
    tracker.idle_check(s(600), last_input=s(590))  # typing in Search again
    tracker.foreground_changed(s(620), "chrome.exe")
    tracker.shutdown(s(630))
    assert rec.screen() == [
        ("discord.exe", s(0), s(20), "input"),
        ("discord.exe", s(590), s(620), "input"),
        ("chrome.exe", s(620), s(630), "input"),
    ]


def test_unlock_keeps_the_app_from_before_the_lock(tracker, rec):
    tracker.start(s(0), "code.exe", locked=False)
    tracker.lock(s(10))
    tracker.unlock(s(100))
    tracker.ignored_focus(s(101))  # a flyout right after unlocking
    tracker.foreground_changed(s(105), "code.exe")
    tracker.shutdown(s(110))
    assert rec.screen() == [("code.exe", s(0), s(10), "input"), ("code.exe", s(100), s(110), "input")]


def test_unreadable_app_is_never_carried(tracker, rec):
    # An exe that can't be read (the Valorant case) stays a visible gap, never a carry.
    tracker.start(s(0), "discord.exe", locked=False)
    tracker.foreground_changed(s(10), None)
    tracker.shutdown(s(100))
    assert rec.screen() == [("discord.exe", s(0), s(10), "input")]
