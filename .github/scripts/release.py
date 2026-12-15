"""Helpers for the release workflow: pick the next version and stamp it into a build.

    python .github/scripts/release.py bump <labels-json>     prints patch, minor, major or nothing
    python .github/scripts/release.py next <patch|minor|major> prints the next version, e.g. 0.2.0
    python .github/scripts/release.py stamp <version> <dir>  writes the version into <dir>'s package

Git tags (v1.2.3) are the source of truth for released versions. The first release uses the
version already in screentime/__init__.py.
"""

from __future__ import annotations

import json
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


def main(argv: list[str]) -> int:
    cmd, *rest = argv
    if cmd == "bump":
        print(bump_from_labels(json.loads(rest[0])) or "")
    elif cmd == "next":
        tags = subprocess.run(["git", "tag", "--list", "v*"], capture_output=True, text=True, check=True)
        print(next_version(tags.stdout.splitlines(), rest[0], current_version()))
    elif cmd == "stamp":
        stamp(rest[0], Path(rest[1]))
    else:
        raise SystemExit(f"Unknown command {cmd}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
