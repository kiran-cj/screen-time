"""The release workflow's version helper (.github/scripts/release.py)."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("release", ROOT / ".github" / "scripts" / "release.py")
release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release)


@pytest.mark.parametrize(
    ("labels", "bump"),
    [
        ([], None),
        (["bug", "enhancement"], None),
        (["release:patch"], "patch"),
        (["release:patch", "release:minor"], "minor"),
        (["release:major", "release:patch"], "major"),
        (["release:bogus"], None),
    ],
)
def test_bump_from_labels(labels, bump):
    assert release.bump_from_labels(labels) == bump


def test_first_release_uses_the_package_version():
    assert release.next_version([], "minor", "0.1.0") == "0.1.0"


@pytest.mark.parametrize(
    ("bump", "expected"), [("patch", "0.10.1"), ("minor", "0.11.0"), ("major", "1.0.0")]
)
def test_next_version_bumps_the_latest_tag(bump, expected):
    tags = ["v0.2.0", "v0.10.0", "v0.9.3", "not-a-version", "v1.0.0-rc1"]
    assert release.next_version(tags, bump, "0.1.0") == expected


def test_stamp_rewrites_the_version(tmp_path):
    init = tmp_path / "python" / "screentime" / "__init__.py"
    init.parent.mkdir(parents=True)
    init.write_text('"""Doc."""\n\n__version__ = "0.1.0"\n', encoding="utf-8")
    release.stamp("2.3.4", tmp_path)
    assert '__version__ = "2.3.4"' in init.read_text(encoding="utf-8")
    assert release.current_version(tmp_path) == "2.3.4"
