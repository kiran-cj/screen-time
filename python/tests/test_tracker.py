from conftest import DAY, T0, s

from screentime.tracker import State


def test_startup_unlocked_opens_span(tracker, rec):
    tracker.start(s(0), "Code.exe", locked=False)
    assert tracker.state is State.ACTIVE
    assert tracker.open_span.exe == "code.exe"
    assert rec.transitions() == [("stopped", "ACTIVE", "startup", s(0))]


def test_startup_locked_has_no_span(tracker, rec):
    tracker.start(s(0), "code.exe", locked=True)
    assert tracker.state is State.LOCKED
    assert tracker.open_span is None


def test_foreground_change_closes_and_opens_spans(tracker, rec):
    tracker.start(s(0), "code.exe", locked=False)
    tracker.foreground_changed(s(60), "chrome.exe")
    tracker.foreground_changed(s(90), "code.exe")
    tracker.shutdown(s(100))
    assert rec.screen() == [
        ("code.exe", s(0), s(60), "input"),
        ("chrome.exe", s(60), s(90), "input"),
        ("code.exe", s(90), s(100), "input"),
    ]
    assert rec.transitions()[-1] == ("ACTIVE", "stopped", "shutdown", s(100))


def test_same_app_refocus_does_not_split(tracker, rec):
    tracker.start(s(0), "code.exe", locked=False)
    tracker.foreground_changed(s(10), "code.exe")
    tracker.shutdown(s(20))
    assert rec.screen() == [("code.exe", s(0), s(20), "input")]


def test_alt_tab_flicker_is_dropped(tracker, rec):
    tracker.start(s(0), "code.exe", locked=False)
    tracker.foreground_changed(s(10), "explorer.exe")
    tracker.foreground_changed(s(10.4), "chrome.exe")
    tracker.shutdown(s(20))
    assert [sp[0] for sp in rec.screen()] == ["code.exe", "chrome.exe"]


def test_idle_is_backdated_to_last_input(tracker, rec):
    tracker.start(s(0), "code.exe", locked=False)
    tracker.idle_check(s(30), last_input=s(25))
    tracker.idle_check(s(240), last_input=s(50))  # 190 s without input > 180 s threshold
    assert tracker.state is State.IDLE
    assert rec.screen() == [("code.exe", s(0), s(50), "input")]
    assert rec.transitions()[-1] == ("ACTIVE", "IDLE", "idle_timeout", s(50))


def test_input_after_idle_resumes_at_input_time(tracker, rec):
    tracker.start(s(0), "code.exe", locked=False)
    tracker.idle_check(s(240), last_input=s(50))
    tracker.idle_check(s(600), last_input=s(590))
    assert tracker.state is State.ACTIVE
    assert tracker.open_span.start_utc == s(590)
    assert rec.transitions()[-1] == ("IDLE", "ACTIVE", "input_resumed", s(590))


def test_foreground_change_ends_idle(tracker, rec):
    tracker.start(s(0), "code.exe", locked=False)
    tracker.idle_check(s(240), last_input=s(50))
    tracker.foreground_changed(s(300), "chrome.exe")
    assert tracker.state is State.ACTIVE
    assert tracker.open_span.exe == "chrome.exe"


def test_last_input_going_backwards_is_ignored(tracker, rec):
    tracker.start(s(0), "code.exe", locked=False)
    tracker.idle_check(s(100), last_input=s(95))
    tracker.idle_check(s(130), last_input=s(10))  # tick count went backwards
    assert tracker.state is State.ACTIVE


def test_foreground_change_counts_as_activity(tracker, rec):
    tracker.start(s(0), "code.exe", locked=False)
    tracker.foreground_changed(s(200), "chrome.exe")
    tracker.idle_check(s(210), last_input=s(5))
    assert tracker.state is State.ACTIVE


def test_lock_and_unlock(tracker, rec):
    tracker.start(s(0), "code.exe", locked=False)
    tracker.foreground_changed(s(5), "LockApp.exe")  # ignored: lock event drives the state
    tracker.lock(s(10))
    tracker.unlock(s(100))
    tracker.shutdown(s(110))
    assert rec.screen() == [
        ("code.exe", s(0), s(10), "input"),
        ("code.exe", s(100), s(110), "input"),
    ]
    assert [t[:3] for t in rec.transitions()] == [
        ("stopped", "ACTIVE", "startup"),
        ("ACTIVE", "LOCKED", "lock"),
        ("LOCKED", "ACTIVE", "unlock"),
        ("ACTIVE", "stopped", "shutdown"),
    ]


def test_foreground_changes_while_locked_are_remembered(tracker, rec):
    tracker.start(s(0), "code.exe", locked=True)
    tracker.foreground_changed(s(5), "chrome.exe")
    tracker.unlock(s(10))
    assert tracker.open_span.exe == "chrome.exe"


def test_suspend_and_resume_to_locked(tracker, rec):
    tracker.start(s(0), "code.exe", locked=False)
    tracker.suspend(s(60))
    tracker.resume(s(3600), locked=True)
    tracker.unlock(s(3610))
    assert rec.screen() == [("code.exe", s(0), s(60), "input")]
    assert [t[:3] for t in rec.transitions()[1:]] == [
        ("ACTIVE", "SUSPENDED", "suspend"),
        ("SUSPENDED", "LOCKED", "resume"),
        ("LOCKED", "ACTIVE", "unlock"),
    ]


def test_span_crossing_midnight_is_split():
    from conftest import utc_midnight

    from screentime.config import Settings
    from screentime.tracker import Tracker

    spans = []
    t = Tracker(spans.append, lambda c: None, Settings(), next_midnight=utc_midnight)
    midnight = (T0 // DAY + 1) * DAY
    t.start(midnight - 20 * 60_000, "code.exe", locked=False)
    t.shutdown(midnight + 20 * 60_000)
    assert [(x.start_utc, x.end_utc) for x in spans] == [
        (midnight - 20 * 60_000, midnight),
        (midnight, midnight + 20 * 60_000),
    ]


# ---------------------------------------------------------------- watching rule (spec section 4)

def test_watching_keeps_counting_as_media(tracker, rec):
    tracker.start(s(0), "chrome.exe", locked=False)
    tracker.idle_check(s(240), last_input=s(30), watching=True)
    assert tracker.state is State.ACTIVE
    assert rec.screen() == [("chrome.exe", s(0), s(30), "input")]
    assert tracker.open_span.via.value == "media"
    assert tracker.open_span.start_utc == s(30)


def test_input_while_watching_switches_back_to_input(tracker, rec):
    tracker.start(s(0), "chrome.exe", locked=False)
    tracker.idle_check(s(240), last_input=s(30), watching=True)
    tracker.idle_check(s(1000), last_input=s(990), watching=True)
    assert rec.screen()[-1] == ("chrome.exe", s(30), s(990), "media")
    assert tracker.open_span.via.value == "input"


def test_video_stopping_ends_media_at_last_confirmation(tracker, rec):
    tracker.start(s(0), "chrome.exe", locked=False)
    tracker.idle_check(s(240), last_input=s(30), watching=True)
    tracker.idle_check(s(270), last_input=s(30), watching=True)
    tracker.idle_check(s(300), last_input=s(30), watching=False)
    assert tracker.state is State.IDLE
    assert rec.screen()[-1] == ("chrome.exe", s(30), s(270), "media")
    assert rec.transitions()[-1] == ("ACTIVE", "IDLE", "idle_timeout", s(270))


def test_watch_cap_ends_autoplay(tracker, rec):
    tracker.start(s(0), "chrome.exe", locked=False)
    tracker.idle_check(s(240), last_input=s(30), watching=True)
    tracker.idle_check(s(30 + 3 * 3600 + 20), last_input=s(30), watching=True)
    assert tracker.state is State.IDLE
    assert rec.screen()[-1] == ("chrome.exe", s(30), s(30 + 3 * 3600), "media")
    assert rec.transitions()[-1] == ("ACTIVE", "IDLE", "watch_cap", s(30 + 3 * 3600))
