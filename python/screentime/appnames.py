"""Readable app names: which one to show, and which automatic candidates to trust.

The name shown for an app is, in order: the name the user typed in the window, the name from the
built-in list (``categories.display_name``, unless it is just the exe), the name the app gives
itself (``app_names.auto_name``), and finally the exe file name.

No Windows calls here; ``appnames_win`` reads the candidates from the files.
"""

from __future__ import annotations

import re
import sqlite3

MAX_NAME = 40

_GENERIC = re.compile(
    r"operating system|^application$|^app$|^launcher$|^host$|^setup$|^main$|^electron$|^unknown",
    re.IGNORECASE,
)


def exe_stem(exe: str) -> str:
    return exe[:-4] if exe.lower().endswith(".exe") else exe


def _clean(text: str | None) -> str:
    if not text:
        return ""
    text = " ".join(text.replace("®", "").replace("™", "").split())
    return text[:MAX_NAME].strip()


def usable(candidate: str | None, exe: str) -> str | None:
    """``candidate`` tidied up, or None if it is empty, generic, or no better than the exe name.

    ``Notepad`` for notepad.exe is kept (it reads better); ``WhatsApp.Root`` for
    whatsapp.root.exe and ``notepad`` for notepad.exe are not."""
    text = _clean(candidate)
    if not text or _GENERIC.search(text):
        return None
    stem = exe_stem(exe).lower()
    if text.lower() in (exe.lower(), stem) and (text == text.lower() or re.search(r"[._]", text)):
        return None
    return text


def choose_name(exe: str, description: str | None = None, product: str | None = None,
                package: str | None = None) -> str | None:
    """The best automatic name: file description, then product name, then Store package name."""
    for candidate in (description, product, package):
        name = usable(candidate, exe)
        if name:
            return name
    return None


def names(conn: sqlite3.Connection) -> dict[str, str]:
    """The name to show for every exe that has one stored; others show their exe name."""
    out: dict[str, str] = {}
    try:
        stored = list(conn.execute("SELECT exe, auto_name, custom_name FROM app_names"))
    except sqlite3.OperationalError:  # a read-only report on a database the tracker hasn't upgraded yet
        stored = []
    for exe, auto, _ in stored:
        if auto:
            out[exe] = auto
    for exe, display in conn.execute("SELECT exe, display_name FROM categories"):
        if display and display.lower() != exe.lower():
            out[exe] = display
    for exe, _, custom in stored:
        if custom:
            out[exe] = custom
    return out


def display_name(conn: sqlite3.Connection, exe: str) -> str:
    return names(conn).get(exe, exe)
