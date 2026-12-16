"""Checking GitHub for a newer ScreenTime.exe, downloading it and swapping it in.

The tracker (the always-on process) owns all of this. It writes what it knows to ``update.json``
beside the database; the window only reads that file and sends the tracker requests (check,
install, cancel). No Windows calls here, so it is tested on any OS.

Network use: one anonymous GET to the GitHub releases API per check, and the exe download when
installing. Nothing about the user or their data is sent.

Schedule (CJ, Dec 15 2026): with "Update automatically" on, check at 08:00 UTC every day; if the
app wasn't running then (PC off or asleep), check as soon as it starts or wakes. A found update
downloads straight away and is swapped in once the user has been idle for 3 minutes, unless they
click "Install now" first.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import __version__

log = logging.getLogger(__name__)

REPO = "kiran-cj/screen-time"
LIST_URL = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
"""Recent releases, newest first: enough to combine the notes of every version the user skipped."""
RELEASES_URL = f"https://github.com/{REPO}/releases"
ASSET_NAME = "ScreenTime.exe"
CHECK_HOUR_UTC = 8
RETRY_AFTER_MS = 30 * 60_000
"""After a failed automatic check, wait this long before trying again."""
TIMEOUT_S = 20
CHUNK = 64 * 1024

WHATS_NEW_START = "<!-- whats-new -->"
WHATS_NEW_END = "<!-- /whats-new -->"
_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
_GENERATED_ITEM = re.compile(r"^\* (.+?) by @[\w-]+ in https://\S+$")
_BULLET = re.compile(r"^\s*[-*]\s+(.+?)\s*$")
_TAG = re.compile(r"\s*<!--\s*tag:\s*([\w.-]+)\s*-->")
"""A hidden feature tag on a What's new bullet: when versions are combined, only the newest
bullet with a given tag is shown (CJ, Dec 16: a change revised later shows once, as revised)."""
_EGG = re.compile(r"\s*<!--\s*egg:\s*(.*?)\s*-->")
"""An easter egg's hint. The notes only say "New easter egg added." and the app reveals the hint
when the user presses Hint (CJ, Dec 16: notes never explain an easter egg)."""

# Statuses written to update.json.
IDLE, CHECKING, UP_TO_DATE, AVAILABLE, DOWNLOADING, READY, INSTALLING, ERROR = (
    "idle", "checking", "uptodate", "available", "downloading", "ready", "installing", "error")
BUSY = (CHECKING, DOWNLOADING, INSTALLING)


# ------------------------------------------------------------------ versions and notes

def parse_version(text: str) -> tuple[int, int, int] | None:
    m = _VERSION.match(text.strip())
    return tuple(map(int, m.groups())) if m else None  # type: ignore[return-value]


def is_newer(latest: str, current: str) -> bool:
    a, b = parse_version(latest), parse_version(current)
    return a is not None and b is not None and a > b


def whats_new(body: str) -> list[str]:
    """The user-facing bullets of a release: the marked "What's new" section, or failing that,
    the titles of the PRs in GitHub's generated notes."""
    body = body.replace("\r\n", "\n")
    start, end = body.find(WHATS_NEW_START), body.find(WHATS_NEW_END)
    if start != -1 and end > start:
        section = body[start + len(WHATS_NEW_START):end]
        items = [m.group(1) for line in section.splitlines() if (m := _BULLET.match(line))]
        if items:
            return items
    return [m.group(1) for line in body.splitlines() if (m := _GENERATED_ITEM.match(line.strip()))]


def note_tag(item: str) -> str | None:
    m = _TAG.search(item)
    return m.group(1).lower() if m else None


def note_parts(item: str) -> tuple[str, str | None]:
    """A What's new bullet as (text to show, easter-egg hint or None)."""
    m = _EGG.search(item)
    hint = m.group(1) if m else None
    text = _EGG.sub("", _TAG.sub("", item)).strip()
    return text, hint


def combine_notes(notes_newest_first: list[list[str]]) -> list[str]:
    """One list from the notes of several versions, newest first. A bullet whose feature tag
    already showed up in a newer version is dropped; the tag itself is not kept."""
    seen: set[str] = set()
    out: list[str] = []
    for notes in notes_newest_first:
        for item in notes:
            tag = note_tag(item)
            if tag:
                if tag in seen:
                    continue
                seen.add(tag)
            out.append(_TAG.sub("", item).strip())
    return out


@dataclass
class Release:
    version: str
    published: str
    """ISO date, e.g. 2026-12-15."""
    notes: list[str]
    page: str
    exe_url: str = ""
    exe_size: int = 0
    sha256: str = ""
    own_notes: list[str] | None = None
    """This version's own notes, when :attr:`notes` combines several versions."""


def release_from_api(data: dict) -> Release | None:
    """Read GitHub's /releases/latest answer. None for drafts, pre-releases and odd tags."""
    if data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name", ""))
    if parse_version(tag) is None:
        return None
    exe = next((a for a in data.get("assets") or [] if a.get("name") == ASSET_NAME), None)
    digest = str((exe or {}).get("digest") or "")
    return Release(
        version=tag.lstrip("v"),
        published=str(data.get("published_at") or "")[:10],
        notes=whats_new(str(data.get("body") or "")),
        page=str(data.get("html_url") or f"{RELEASES_URL}/tag/{tag}"),
        exe_url=str((exe or {}).get("browser_download_url") or ""),
        exe_size=int((exe or {}).get("size") or 0),
        sha256=digest.removeprefix("sha256:") if digest.startswith("sha256:") else "",
    )


# --------------------------------------------------------------------------- schedule

def last_slot(now: datetime) -> datetime:
    """The most recent 08:00 UTC at or before ``now``."""
    now = now.astimezone(timezone.utc)
    slot = now.replace(hour=CHECK_HOUR_UTC, minute=0, second=0, microsecond=0)
    return slot if slot <= now else slot - timedelta(days=1)


def check_due(now_ms: int, last_check_ms: int, last_attempt_ms: int) -> bool:
    """True when the daily automatic check should run now.

    Due once the latest 08:00 UTC has passed without a successful check since, which also covers
    a PC that was off or asleep at 08:00. A failed attempt waits :data:`RETRY_AFTER_MS`.
    """
    now = datetime.fromtimestamp(now_ms / 1000, timezone.utc)
    slot_ms = int(last_slot(now).timestamp() * 1000)
    if last_check_ms >= slot_ms:
        return False
    return now_ms - last_attempt_ms >= RETRY_AFTER_MS


# ------------------------------------------------------------------------------ state

@dataclass
class UpdateState:
    status: str = IDLE
    current: str = __version__
    latest: dict | None = None
    """A :class:`Release` as a dict, when a newer one is known."""
    checked_ms: int = 0
    """Last successful check."""
    attempt_ms: int = 0
    """Last automatic attempt, successful or not."""
    done: int = 0
    total: int = 0
    error: str = ""
    installed: dict | None = None
    """The running version's :class:`Release` (its own notes), for the Release notes page."""
    installed_ms: int = 0
    """When this version replaced an older one; 0 when unknown (e.g. the first run)."""
    extra: dict = field(default_factory=dict)

    @property
    def release(self) -> Release | None:
        return Release(**self.latest) if self.latest else None

    @property
    def installed_release(self) -> Release | None:
        if self.installed and self.installed.get("version") == self.current:
            return Release(**self.installed)
        return None

    @property
    def has_update(self) -> bool:
        return self.status in (AVAILABLE, DOWNLOADING, READY, INSTALLING) or (
            self.status == ERROR and self.latest is not None)

    @classmethod
    def read(cls, path: Path) -> UpdateState | None:
        """The file as written, or None when it is missing, unreadable or mid-replace."""
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
        except (OSError, ValueError, TypeError):
            return None

    @classmethod
    def load(cls, path: Path) -> UpdateState:
        state = cls.read(path)
        if state is None:
            return cls()
        if state.current != __version__:
            # Written by another version (we were just updated): keep the timings, note when the
            # update happened and keep the notes of the version we became, when known.
            new = cls(checked_ms=state.checked_ms, attempt_ms=state.attempt_ms,
                      installed_ms=int(time.time() * 1000))
            for known in (state.latest, state.installed):
                if known and known.get("version") == __version__:
                    rel = Release(**{k: v for k, v in known.items() if k in Release.__dataclass_fields__})
                    if rel.own_notes is not None:
                        rel.notes, rel.own_notes = rel.own_notes, None
                    new.installed = asdict(rel)
                    break
            return new
        return state

    def save(self, path: Path) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self)), encoding="utf-8")
        for attempt in range(10):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:  # Windows: the window is reading it this instant
                if attempt == 9:
                    raise
                time.sleep(0.05)


def state_path(db: Path) -> Path:
    return Path(db).with_name("update.json")


# ------------------------------------------------------------------------- network

def _request(url: str, accept: str) -> urllib.request.Request:
    return urllib.request.Request(url, headers={
        "Accept": accept,
        "User-Agent": f"ScreenTime/{__version__}",
        "X-GitHub-Api-Version": "2022-11-28",
    })


def pick_releases(data: list, current: str = __version__) -> tuple[Release | None, Release | None]:
    """From GitHub's release list: (the newest release, with the notes of every version after
    ``current`` combined; the release of ``current`` itself, or None when not listed)."""
    releases = [r for r in (release_from_api(d) for d in data if isinstance(d, dict)) if r]
    releases.sort(key=lambda r: parse_version(r.version), reverse=True)
    installed = next((r for r in releases if r.version == current), None)
    if not releases:
        return None, installed
    latest = releases[0]
    if is_newer(latest.version, current):
        skipped = [r.notes for r in releases if is_newer(r.version, current)]
        latest.own_notes = [_TAG.sub("", n).strip() for n in latest.notes]
        latest.notes = combine_notes(skipped)
    else:
        latest.notes = combine_notes([latest.notes])
    if installed is not None:
        installed.notes = combine_notes([installed.notes])
    return latest, installed


def fetch_latest(opener=urllib.request.urlopen) -> tuple[Release | None, Release | None]:
    """Ask GitHub for its recent releases: (latest, the running version's release)."""
    with opener(_request(LIST_URL, "application/vnd.github+json"), timeout=TIMEOUT_S) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return pick_releases(data if isinstance(data, list) else [])


class Cancelled(Exception):
    pass


def download(release: Release, dest: Path, progress, cancel: threading.Event,
             opener=urllib.request.urlopen) -> None:
    """Download the release's exe to ``dest``, checking its size and SHA-256 when GitHub gives
    one. ``progress(done, total)`` is called as it goes. A partial file is removed on failure."""
    part = dest.with_name(dest.name + ".part")
    digest = hashlib.sha256()
    done = 0
    try:
        with opener(_request(release.exe_url, "application/octet-stream"), timeout=TIMEOUT_S) as resp, \
                open(part, "wb") as out:
            total = release.exe_size or int(resp.headers.get("Content-Length") or 0)
            while chunk := resp.read(CHUNK):
                if cancel.is_set():
                    raise Cancelled
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                progress(done, total)
        if release.exe_size and done != release.exe_size:
            raise ValueError(f"download was {done} bytes, expected {release.exe_size}")
        if release.sha256 and digest.hexdigest() != release.sha256.lower():
            raise ValueError("download does not match the release's SHA-256")
        os.replace(part, dest)
    finally:
        if part.exists():
            part.unlink()


# ---------------------------------------------------------------------------- files

def new_path(exe: Path) -> Path:
    return exe.with_name(exe.name + ".new")


def old_path(exe: Path) -> Path:
    return exe.with_name(exe.name + ".old")


def swap(exe: Path) -> None:
    """Put the downloaded ``exe.new`` in place of ``exe``, keeping the running one as ``exe.old``.

    Windows lets a running exe be renamed but not overwritten, hence the two steps. If the second
    fails the first is undone, so the app is never left without its exe.
    """
    new, old = new_path(exe), old_path(exe)
    if old.exists():
        old.unlink()
    os.replace(exe, old)
    try:
        os.replace(new, exe)
    except OSError:
        os.replace(old, exe)
        raise


def clean_up(exe: Path) -> bool:
    """Remove what an earlier update left behind. False while the old exe is still running."""
    ok = True
    # Not exe.new: a download waiting for the user to go idle survives a restart.
    for leftover in (old_path(exe), exe.with_name(exe.name + ".new.part")):
        try:
            if leftover.exists():
                leftover.unlink()
        except OSError:
            ok = False
    return ok


# --------------------------------------------------------------------------- updater

class Updater:
    """Runs checks and downloads on a worker thread and keeps ``update.json`` current.

    ``notify()`` is called from the worker thread after each change, so the host can react on
    its own thread (the Windows host posts itself a message).
    """

    def __init__(self, state_file: Path, exe: Path | None, notify=lambda: None,
                 opener=urllib.request.urlopen, clock=None) -> None:
        self.path = state_file
        self.exe = exe
        """The running ScreenTime.exe, or None from source (where nothing can be installed)."""
        self.notify = notify
        self.opener = opener
        self.clock = clock or (lambda: int(datetime.now(timezone.utc).timestamp() * 1000))
        self.state = UpdateState.load(state_file)
        if self.state.status in BUSY:
            # A check or download that was cut short by a restart.
            self.state.status = AVAILABLE if self.state.latest else IDLE
        if self.state.status == READY and not (exe and new_path(exe).exists()):
            self.state.status = AVAILABLE
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._cancel = threading.Event()
        self.install_when_ready = False
        """Set by "Install": restart as soon as the download finishes."""
        self._save()

    @property
    def can_install(self) -> bool:
        return self.exe is not None

    @property
    def busy(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    def _save(self) -> None:
        try:
            self.state.save(self.path)
        except OSError:
            log.exception("Could not write %s", self.path)

    def _set(self, **changes) -> None:
        with self._lock:
            for k, v in changes.items():
                setattr(self.state, k, v)
            self._save()
        self.notify()

    def _start(self, target) -> bool:
        if self.busy:
            return False
        self._cancel.clear()
        self._worker = threading.Thread(target=target, name="screentime-update", daemon=True)
        self._worker.start()
        return True

    # -------------------------------------------------------------- requests

    def check(self, automatic: bool = False, then_download: bool = False) -> bool:
        """Ask GitHub for the latest release. Returns False when something is already running."""
        return self._start(lambda: self._check(automatic, then_download))

    def install(self) -> None:
        """Download if needed, then ask the host to restart into the new version."""
        if not self.can_install:
            return
        self.install_when_ready = True
        if self.state.status == READY:
            self.notify()
        elif self.state.latest:
            self._start(self._download)

    def cancel(self) -> None:
        self.install_when_ready = False
        self._cancel.set()

    def tick(self, now_ms: int, auto: bool) -> None:
        """Called from the host's timer: the daily automatic check."""
        if not auto or self.busy:
            return
        if check_due(now_ms, self.state.checked_ms, self.state.attempt_ms):
            self.check(automatic=True, then_download=self.can_install)
        elif (self.state.status == AVAILABLE and self.can_install
              and now_ms - self.state.attempt_ms >= RETRY_AFTER_MS):
            # Found earlier (by hand, or a download cut short): fetch it now.
            self.state.attempt_ms = now_ms
            self._start(self._download)

    # ---------------------------------------------------------------- worker

    def _check(self, automatic: bool, then_download: bool) -> None:
        now = self.clock()
        self._set(status=CHECKING, error="", **({"attempt_ms": now} if automatic else {}))
        try:
            release, installed = fetch_latest(self.opener)
        except Exception as exc:  # noqa: BLE001 - any failure is shown as "couldn't reach GitHub"
            log.warning("Update check failed: %s", exc)
            self._set(status=ERROR, error="Couldn't reach GitHub · no internet?")
            return
        if installed is not None:
            self._set(installed=asdict(installed))
        if release is None or not is_newer(release.version, __version__):
            self._set(status=UP_TO_DATE, latest=None, checked_ms=self.clock())
            return
        known = self.state.latest and self.state.latest.get("version") == release.version
        ready = known and self.exe is not None and new_path(self.exe).exists()
        self._set(status=READY if ready else AVAILABLE, latest=asdict(release), checked_ms=self.clock())
        if ready:
            return
        if (then_download or self.install_when_ready) and self.can_install and release.exe_url:
            self._download()

    def _download(self) -> None:
        release = self.state.release
        if release is None or self.exe is None:
            return
        if not release.exe_url:
            self._set(status=ERROR, error="This release has no ScreenTime.exe")
            return
        self._set(status=DOWNLOADING, done=0, total=release.exe_size, error="")
        last = [0]

        def progress(done: int, total: int) -> None:
            if done - last[0] >= 256 * 1024 or done == total:
                last[0] = done
                self._set(done=done, total=total)

        try:
            download(release, new_path(self.exe), progress, self._cancel, self.opener)
        except Cancelled:
            self._set(status=AVAILABLE, done=0)
            return
        except PermissionError:
            log.exception("Update download failed")
            self.install_when_ready = False
            self._set(status=ERROR, error=f"Can't write to {self.exe.parent.name}\\ · move the exe")
            return
        except Exception as exc:  # noqa: BLE001
            log.warning("Update download failed: %s", exc)
            self.install_when_ready = False
            self._set(status=ERROR, error="Download failed · try again")
            return
        self._set(status=READY, done=release.exe_size or self.state.done)

    def mark_installing(self) -> None:
        self._set(status=INSTALLING)

    def install_failed(self, message: str) -> None:
        self.install_when_ready = False
        self._set(status=ERROR, error=message)
