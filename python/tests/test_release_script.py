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


PR_BODY = """<!-- claude-projects-attribution: {} -->
## What's new

<!-- 1 to 3 short bullets for people who use the app -->

- Check for updates from Settings.
* Turn on Update automatically to stay current.

## Details

- Not for users.
"""


def test_whats_new_from_a_pr_body():
    assert release.whats_new_from_pr(PR_BODY) == [
        "Check for updates from Settings.", "Turn on Update automatically to stay current."]
    assert release.whats_new_from_pr("## Details\n- nope") == []
    assert release.whats_new_from_pr("## What's new\n\n-\n") == []  # the template left empty


def test_whats_new_block_round_trips_through_the_app():
    from screentime.updates import whats_new

    items = release.whats_new_from_input("Faster window; - Fixed a crash ;")
    assert items == ["Faster window", "Fixed a crash"]
    block = release.whats_new_block(items)
    assert whats_new(block + "## What's Changed\n* Something by @a in https://x/1") == items
    assert release.whats_new_block([]) == ""


def test_easter_eggs_and_feature_tags_in_the_release_notes():
    from screentime.updates import note_parts, note_tag, whats_new

    items = ["Bigger icons [tag: Icons]", "Easter egg: in Settings, press Check now a few times"]
    block = release.whats_new_block(items)
    egg = "<!-- egg: in Settings, press Check now a few times -->"
    assert egg in block and "press Check now" not in block.replace(egg, "")
    parsed = whats_new(block)
    assert note_tag(parsed[0]) == "icons" and note_parts(parsed[0]) == ("Bigger icons", None)
    assert note_parts(parsed[1]) == ("New easter egg added.", "in Settings, press Check now a few times")
