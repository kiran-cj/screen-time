"""Update checks, downloads and the exe swap (screentime/updates.py), with no network."""

import hashlib
import io
import json
import threading
from datetime import datetime, timezone

import pytest

from screentime import __version__, updates
from screentime.updates import (
    AVAILABLE,
    ERROR,
    READY,
    UP_TO_DATE,
    Release,
    Updater,
    UpdateState,
)

BODY_GENERATED = """## Download

**[ScreenTime.exe](https://example)** for Windows 10 and 11.

<!-- Release notes generated using configuration in .github/release.yml at abc -->

## What's Changed
### Other changes
* Readable app names and rename from the app menu by @kiran-cj in https://github.com/kiran-cj/screen-time/pull/11

**Full Changelog**: https://github.com/kiran-cj/screen-time/compare/v0.1.1...v0.1.2"""

BODY_MARKED = """## What's new

<!-- whats-new -->
- Apps show their real names.
- Rename any app from its menu.
<!-- /whats-new -->

""" + BODY_GENERATED


def ms(*args) -> int:
    return int(datetime(*args, tzinfo=timezone.utc).timestamp() * 1000)


def api(tag="v99.0.0", body=BODY_MARKED, exe=b"new exe", **extra):
    data = {
        "tag_name": tag, "draft": False, "prerelease": False, "published_at": "2026-12-15T21:33:24Z",
        "html_url": f"https://github.com/kiran-cj/screen-time/releases/tag/{tag}", "body": body,
        "assets": [
            {"name": "screen-time.zip", "size": 1, "browser_download_url": "https://x/zip"},
            {"name": "ScreenTime.exe", "size": len(exe), "browser_download_url": "https://x/exe",
             "digest": "sha256:" + hashlib.sha256(exe).hexdigest()},
        ],
    }
    data.update(extra)
    return data


class FakeResponse(io.BytesIO):
    def __init__(self, data: bytes):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}


def opener_for(release_json, exe=b"new exe", fail=False):
    calls = []

    def opener(request, timeout):
        calls.append(request.full_url)
        if fail:
            raise OSError("offline")
        if request.full_url == updates.LIST_URL:
            listed = release_json if isinstance(release_json, list) else [release_json]
            return FakeResponse(json.dumps(listed).encode())
        return FakeResponse(exe)

    opener.calls = calls
    return opener


def test_versions():
    assert updates.is_newer("v0.1.2", "0.1.1")
    assert updates.is_newer("1.0.0", "0.9.9")
    assert not updates.is_newer("0.1.1", "0.1.1")
    assert not updates.is_newer("0.1.0", "0.1.1")
    assert not updates.is_newer("nightly", "0.1.1")


def test_whats_new_prefers_the_marked_section():
    assert updates.whats_new(BODY_MARKED) == ["Apps show their real names.", "Rename any app from its menu."]


def test_whats_new_falls_back_to_pr_titles():
    assert updates.whats_new(BODY_GENERATED) == ["Readable app names and rename from the app menu"]


def test_release_from_api():
    rel = updates.release_from_api(api())
    assert rel.version == "99.0.0" and rel.published == "2026-12-15"
    assert rel.exe_url == "https://x/exe" and rel.exe_size == 7 and len(rel.sha256) == 64
    assert updates.release_from_api(api(prerelease=True)) is None
    assert updates.release_from_api(api(draft=True)) is None
    assert updates.release_from_api(api(tag="latest")) is None


@pytest.mark.parametrize(("now", "last_check", "last_attempt", "due"), [
    (ms(2026, 12, 15, 8, 0), 0, 0, True),                                # never checked
    (ms(2026, 12, 15, 7, 59), ms(2026, 12, 14, 8, 1), 0, False),         # before today's 08:00
    (ms(2026, 12, 15, 8, 0), ms(2026, 12, 14, 8, 1), 0, True),           # 08:00 sharp
    (ms(2026, 12, 15, 21, 0), ms(2026, 12, 14, 8, 1), 0, True),          # PC was off at 08:00
    (ms(2026, 12, 15, 21, 0), ms(2026, 12, 15, 8, 0), 0, False),         # already checked today
    (ms(2026, 12, 15, 9, 0), 0, ms(2026, 12, 15, 8, 45), False),         # failed 15 min ago
    (ms(2026, 12, 15, 9, 0), 0, ms(2026, 12, 15, 8, 29), True),          # failed 31 min ago
])
def test_daily_check_at_eight_utc(now, last_check, last_attempt, due):
    assert updates.check_due(now, last_check, last_attempt) is due


def test_state_survives_and_resets_for_another_version(tmp_path):
    path = tmp_path / "update.json"
    UpdateState(status=AVAILABLE, latest={"version": "9.9.9", "published": "", "notes": [], "page": ""},
                checked_ms=5).save(path)
    assert UpdateState.load(path).status == AVAILABLE
    data = json.loads(path.read_text())
    data["current"] = "0.0.1"  # written before an update
    path.write_text(json.dumps(data))
    state = UpdateState.load(path)
    assert state.status == "idle" and state.latest is None and state.checked_ms == 5
    path.write_text("{broken")
    assert UpdateState.load(path).status == "idle"


def run(updater):
    updater._worker.join(5)


def make(tmp_path, opener, frozen=True):
    exe = tmp_path / "ScreenTime.exe"
    exe.write_bytes(b"old exe")
    events = []
    u = Updater(tmp_path / "update.json", exe if frozen else None, notify=lambda: events.append(1),
                opener=opener, clock=lambda: ms(2026, 12, 15, 9, 0))
    return u, exe, events


def test_manual_check_finds_a_newer_version(tmp_path):
    u, exe, events = make(tmp_path, opener_for(api()))
    assert u.check()
    run(u)
    assert u.state.status == AVAILABLE and u.state.release.version == "99.0.0"
    assert u.state.checked_ms == ms(2026, 12, 15, 9, 0) and u.state.attempt_ms == 0
    assert events and not updates.new_path(exe).exists()  # manual: nothing downloaded yet


def test_up_to_date(tmp_path):
    u, _, _ = make(tmp_path, opener_for(api(tag=f"v{__version__}")))
    u.check()
    run(u)
    assert u.state.status == UP_TO_DATE and u.state.latest is None


def test_offline(tmp_path):
    u, _, _ = make(tmp_path, opener_for(api(), fail=True))
    u.check(automatic=True)
    run(u)
    assert u.state.status == ERROR and "Couldn't reach GitHub" in u.state.error
    assert u.state.attempt_ms and not u.state.checked_ms


def test_automatic_check_downloads_and_waits(tmp_path):
    u, exe, _ = make(tmp_path, opener_for(api()))
    u.tick(ms(2026, 12, 15, 9, 0), auto=True)
    run(u)
    assert u.state.status == READY
    assert updates.new_path(exe).read_bytes() == b"new exe"
    assert not u.install_when_ready  # the host installs once the user is idle
    u.tick(ms(2026, 12, 15, 10, 0), auto=True)
    assert not u.busy  # checked today already


def test_auto_off_does_nothing(tmp_path):
    opener = opener_for(api())
    u, _, _ = make(tmp_path, opener)
    u.tick(ms(2026, 12, 15, 9, 0), auto=False)
    assert not u.busy and opener.calls == []


def test_install_downloads_then_asks_for_a_restart(tmp_path):
    u, exe, events = make(tmp_path, opener_for(api()))
    u.check()
    run(u)
    u.install()
    run(u)
    assert u.state.status == READY and u.install_when_ready


def test_from_source_nothing_is_downloaded(tmp_path):
    opener = opener_for(api())
    u, _, _ = make(tmp_path, opener, frozen=False)
    u.tick(ms(2026, 12, 15, 9, 0), auto=True)
    run(u)
    assert u.state.status == AVAILABLE and opener.calls == [updates.LIST_URL]
    u.install()
    assert not u.busy


def test_bad_download_is_rejected(tmp_path):
    u, exe, _ = make(tmp_path, opener_for(api(exe=b"new exe"), exe=b"tampered"))
    u.check()
    run(u)
    u.install()
    run(u)
    assert u.state.status == ERROR and "Download failed" in u.state.error
    assert not updates.new_path(exe).exists()
    assert not list(tmp_path.glob("*.part"))


def test_cancel_stops_a_download(tmp_path):
    rel = Release("9.9.9", "", [], "", "https://x/exe", 3 * updates.CHUNK)
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(updates.Cancelled):
        updates.download(rel, tmp_path / "x.new", lambda d, t: None, cancel,
                         opener=lambda req, timeout: FakeResponse(b"a" * 3 * updates.CHUNK))
    assert not list(tmp_path.iterdir())


def test_ready_survives_a_restart_only_with_its_file(tmp_path):
    u, exe, _ = make(tmp_path, opener_for(api()))
    u.tick(ms(2026, 12, 15, 9, 0), auto=True)
    run(u)
    again = Updater(tmp_path / "update.json", exe)
    assert again.state.status == READY
    updates.new_path(exe).unlink()
    assert Updater(tmp_path / "update.json", exe).state.status == AVAILABLE


def test_swap_and_clean_up(tmp_path):
    exe = tmp_path / "ScreenTime.exe"
    exe.write_bytes(b"old")
    updates.new_path(exe).write_bytes(b"new")
    updates.swap(exe)
    assert exe.read_bytes() == b"new" and updates.old_path(exe).read_bytes() == b"old"
    assert updates.clean_up(exe)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["ScreenTime.exe"]


def test_swap_puts_the_old_exe_back_when_the_new_one_is_missing(tmp_path):
    exe = tmp_path / "ScreenTime.exe"
    exe.write_bytes(b"old")
    with pytest.raises(OSError):
        updates.swap(exe)
    assert exe.read_bytes() == b"old"


def test_notes_of_skipped_versions_are_combined_newest_per_tag():
    """CJ, Dec 16: several versions behind -> one What's new list; a change revised later shows
    once, as revised (hidden feature tags)."""
    def body(*items):
        bullets = "\n".join(f"- {i}" for i in items)
        return f"## What's new\n\n<!-- whats-new -->\n{bullets}\n<!-- /whats-new -->\n"

    data = [
        api(tag="v99.0.2", body=body("Bigger icons. <!-- tag: icons -->", "Faster start.")),
        api(tag="v99.0.1", body=body("Icons in the menu. <!-- tag: icons -->",
                                     "New easter egg added. <!-- egg: press it -->")),
        api(tag="v99.0.0", body=body("Old thing you already have.")),
        api(tag="v99.0.3-beta", body=body("Odd tag")),
    ]
    latest, installed = updates.pick_releases(data, current="99.0.0")
    assert latest.version == "99.0.2"
    assert latest.notes == ["Bigger icons.", "Faster start.", "New easter egg added. <!-- egg: press it -->"]
    assert latest.own_notes == ["Bigger icons.", "Faster start."]
    assert installed.version == "99.0.0" and installed.notes == ["Old thing you already have."]
    assert updates.note_parts(latest.notes[2]) == ("New easter egg added.", "press it")
    latest, installed = updates.pick_releases(data, current="99.0.2")
    assert installed.notes == ["Bigger icons.", "Faster start."]


def test_state_after_an_update_keeps_the_new_versions_notes(tmp_path):
    path = tmp_path / "update.json"
    rel = updates.release_from_api(api(tag=f"v{__version__}"))
    rel.own_notes, rel.notes = ["Just this version."], ["Combined.", "Just this version."]
    from dataclasses import asdict
    UpdateState(status=READY, current="0.0.1", latest=asdict(rel), checked_ms=5).save(path)
    state = UpdateState.load(path)
    assert state.checked_ms == 5 and state.installed_ms > 0 and state.latest is None
    assert state.installed_release.notes == ["Just this version."]
