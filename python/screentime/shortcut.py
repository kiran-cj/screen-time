"""A "Screen Time" entry in the Start menu, so Windows search finds the app by its name.

Windows search lists ScreenTime.exe by its file name until the app has a Start menu shortcut
(CJ, Dec 16 2026). ScreenTime.exe makes one on start, and remakes it when the exe has moved. It
runs ``ScreenTime.exe run --open-window``: the tracker plus the window, or only the window when
the tracker is already running. From source there is no exe to point at, so nothing is made.

The shortcut is written by PowerShell through the WScript.Shell COM object, which keeps this
free of a COM binding; it runs once, on a background thread, and only when something changed.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
from pathlib import Path

log = logging.getLogger(__name__)

NAME = "Screen Time"
ARGS = "run --open-window"
CREATE_NO_WINDOW = 0x08000000

SCRIPT = (
    "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:ST_LNK); "
    "$s.TargetPath = $env:ST_TARGET; $s.Arguments = $env:ST_ARGS; "
    "$s.WorkingDirectory = $env:ST_DIR; $s.IconLocation = $env:ST_TARGET + ',0'; "
    "$s.Description = $env:ST_NAME; $s.Save()"
)


def link_path(appdata: str | None = None) -> Path | None:
    """%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Screen Time.lnk"""
    base = appdata if appdata is not None else os.environ.get("APPDATA")
    if not base:
        return None
    return Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{NAME}.lnk"


def marker_path(db: Path) -> Path:
    """Beside the database: the exe the shortcut was last made for."""
    return db.with_name("start-menu.txt")


def needs_update(link: Path, marker: Path, exe: Path) -> bool:
    """True when the shortcut is missing or was made for an exe somewhere else."""
    if not link.exists():
        return True
    try:
        return marker.read_text(encoding="utf-8").strip() != str(exe)
    except OSError:
        return True


def command(link: Path, exe: Path) -> tuple[list[str], dict[str, str]]:
    """The PowerShell call that writes the shortcut, and its environment (paths go through
    environment variables, so no quoting can break the script)."""
    env = dict(os.environ)
    env.update(ST_LNK=str(link), ST_TARGET=str(exe), ST_ARGS=ARGS, ST_DIR=str(exe.parent), ST_NAME=NAME)
    args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-Command", SCRIPT]
    return args, env


def ensure(exe: Path, db: Path, run=subprocess.run) -> threading.Thread | None:
    """Make or fix the shortcut on a background thread; None when it is already right."""
    link = link_path()
    marker = marker_path(db)
    if link is None or not needs_update(link, marker, exe):
        return None

    def work() -> None:
        args, env = command(link, exe)
        try:
            link.parent.mkdir(parents=True, exist_ok=True)
            done = run(args, env=env, creationflags=CREATE_NO_WINDOW, capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning("Could not make the Start menu shortcut: %s", exc)
            return
        if done.returncode != 0 or not link.exists():
            log.warning("Could not make the Start menu shortcut: %s",
                        (done.stderr or b"").decode(errors="replace").strip()[:300])
            return
        try:
            marker.write_text(str(exe), encoding="utf-8")
        except OSError:
            log.warning("Could not write %s", marker)

    thread = threading.Thread(target=work, name="screentime-shortcut", daemon=True)
    thread.start()
    return thread
