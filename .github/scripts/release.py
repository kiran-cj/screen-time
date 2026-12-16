"""Helpers for the release workflow: pick the next version and stamp it into a build.

    python .github/scripts/release.py bump <labels-json>     prints patch, minor, major or nothing
    python .github/scripts/release.py next <patch|minor|major> prints the next version, e.g. 0.2.0
    python .github/scripts/release.py stamp <version> <dir>  writes the version into <dir>'s package
    python .github/scripts/release.py notes                  prints the "What's new" block for the
                                                             release notes, from $PR_BODY or $MANUAL_NOTES

Git tags (v1.2.3) are the source of truth for released versions. The first release uses the
version already in screentime/__init__.py.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ORDER = ["patch", "minor", "major"]
INIT = Path("python/screentime/__init__.py")
VERSION_LINE = re.compile(r'^__version__ = "[^"]*"$', re.M)
TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def bump_from_labels(labels: list[str]) -> str | None:
    """The largest release:* label on a PR, or None when it should not be released."""
    found = [name.removeprefix("release:") for name in labels if name.startswith("release:")]
    found = [b for b in found if b in ORDER]
    return max(found, key=ORDER.index) if found else None


def next_version(tags: list[str], bump: str, current: str) -> str:
    versions = sorted(tuple(map(int, m.groups())) for t in tags if (m := TAG.match(t.strip())))
    if not versions:
        return current
    major, minor, patch = versions[-1]
    if bump == "major":
        return f"{major + 1}.0.0"
    if bump == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def current_version(root: Path = Path(".")) -> str:
    m = re.search(r'^__version__ = "([^"]*)"$', (root / INIT).read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit(f"No __version__ in {INIT}")
    return m.group(1)


def stamp(version: str, root: Path) -> None:
    path = root / INIT
    text, n = VERSION_LINE.subn(f'__version__ = "{version}"', path.read_text(encoding="utf-8"))
    if n != 1:
        raise SystemExit(f"Expected one __version__ line in {path}, found {n}")
    path.write_text(text, encoding="utf-8")


WHATS_NEW_HEADING = re.compile(r"^#{1,6}\s*what'?s new\s*$", re.I)
HEADING = re.compile(r"^#{1,6}\s")
BULLET = re.compile(r"^\s*[-*]\s+(.+?)\s*$")
COMMENT = re.compile(r"<!--.*?-->", re.S)


def whats_new_from_pr(body: str) -> list[str]:
    """The bullets under a PR body's "What's new" heading (template comments ignored)."""
    items, inside = [], False
    for line in COMMENT.sub("", body.replace("\r\n", "\n")).splitlines():
        if WHATS_NEW_HEADING.match(line.strip()):
            inside = True
        elif HEADING.match(line.strip()):
            inside = False
        elif inside and (m := BULLET.match(line)):
            items.append(m.group(1))
    return items


def whats_new_from_input(text: str) -> list[str]:
    """The manual run's one-line box: items separated by semicolons."""
    return [part.strip(" -*") for part in text.split(";") if part.strip(" -*")]


FEATURE_TAG = re.compile(r"\s*\[tag:\s*([\w.-]+)\s*\]\s*$", re.I)
EASTER_EGG = re.compile(r"^easter egg:\s*(.+)$", re.I)


def release_item(item: str) -> str:
    """A PR's What's new bullet as it goes into the release notes.

    - "Easter egg: <hint>" becomes "New easter egg added." with the hint hidden in a comment:
      the notes never explain an easter egg, the app reveals the hint on request (CJ, Dec 16).
    - A trailing "[tag: name]" becomes a hidden feature tag. When the app combines the notes of
      several versions, only the newest bullet per tag shows, so a change revised later shows once.
    """
    tag = ""
    if m := FEATURE_TAG.search(item):
        tag = f" <!-- tag: {m.group(1).lower()} -->"
        item = item[:m.start()].rstrip()
    if m := EASTER_EGG.match(item):
        hint = m.group(1).replace("-->", "").strip()
        return f"New easter egg added. <!-- egg: {hint} -->{tag}"
    return item + tag


def whats_new_block(items: list[str]) -> str:
    """Markdown for the top of the release notes. The app reads the part between the markers."""
    if not items:
        return ""
    bullets = "\n".join(f"- {release_item(item)}" for item in items)
    return f"## What's new\n\n<!-- whats-new -->\n{bullets}\n<!-- /whats-new -->\n\n"


def main(argv: list[str]) -> int:
    cmd, *rest = argv
    if cmd == "bump":
        print(bump_from_labels(json.loads(rest[0])) or "")
    elif cmd == "next":
        tags = subprocess.run(["git", "tag", "--list", "v*"], capture_output=True, text=True, check=True)
        print(next_version(tags.stdout.splitlines(), rest[0], current_version()))
    elif cmd == "stamp":
        stamp(rest[0], Path(rest[1]))
    elif cmd == "notes":
        manual = os.environ.get("MANUAL_NOTES", "")
        if manual.strip():
            items = whats_new_from_input(manual)
        else:
            items = whats_new_from_pr(os.environ.get("PR_BODY", ""))
        sys.stdout.write(whats_new_block(items))
    else:
        raise SystemExit(f"Unknown command {cmd}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
