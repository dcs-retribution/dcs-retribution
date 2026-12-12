"""Focused weekly preview numbering, delivery, and notes decisions."""

import json
import subprocess
import sys
from email.message import Message
from pathlib import Path

import pytest

from scripts.dev_prerelease import (
    DevPrereleaseError,
    Version,
    asset_name,
    build_release_notes,
    decide,
    numbered_tags,
    parse_version,
    published_release,
    top_changelog_section,
)

VERSION = Version(1, 6, 0)
REPO = "dcs-retribution/dcs-retribution"
SCRIPT = Path(__file__).parents[1] / "scripts" / "dev_prerelease.py"
CHANGELOG = """# Retribution v1.6.0

## Features
* A new feature.

# Retribution v1.5.0
* An old feature.
"""


def lookup(tag: str) -> dict[str, object]:
    return {
        "tag_name": tag,
        "draft": False,
        "assets": [{"name": asset_name(tag), "state": "uploaded", "size": 123}],
    }


def test_first_tag_and_unrelated_head_tag() -> None:
    decision = decide(VERSION, ["v1.5.0", "v9.0.0-dev83"], ["v1.5.0"], lookup)
    assert decision.action == "publish"
    assert decision.tag == "v1.6.0-dev1"
    assert decision.asset_name == "dcs-retribution.v1.6.0-dev1.zip"


def test_numeric_increment_past_nine_and_orphan_reserves_number() -> None:
    decision = decide(
        VERSION, ["v1.6.0-dev9", "v1.6.0-dev10", "v1.6.0-devgarbage"], [], lookup
    )
    assert decision.tag == "v1.6.0-dev11"
    assert numbered_tags(["v1.6.0-dev01", "v1.6.0-dev3"], VERSION) == [
        (1, "v1.6.0-dev01"),
        (3, "v1.6.0-dev3"),
    ]


def test_new_version_resets_number() -> None:
    decision = decide(Version(1, 7, 0), ["v1.6.0-dev91"], [], lookup)
    assert decision.tag == "v1.7.0-dev1"


def test_exact_final_conflict_not_approximate_tag() -> None:
    with pytest.raises(DevPrereleaseError, match="bump game/version.py"):
        decide(VERSION, ["v1.6.0"], [], lookup)
    assert decide(VERSION, ["v1.6.0-rc1"], [], lookup).tag == "v1.6.0-dev1"


def test_unchanged_published_release_with_zip_skips() -> None:
    decision = decide(VERSION, ["v1.6.0-dev2"], ["v1.6.0-dev2"], lookup)
    assert decision.action == "skip"


@pytest.mark.parametrize(
    "release",
    [
        None,
        {"tag_name": "v1.6.0-dev2", "draft": True, "assets": []},
        {"tag_name": "v1.6.0-dev2", "draft": False, "assets": []},
    ],
)
def test_head_tag_without_complete_published_release_fails(
    release: dict[str, object] | None,
) -> None:
    with pytest.raises(DevPrereleaseError, match="recover|draft"):
        decide(VERSION, ["v1.6.0-dev2"], ["v1.6.0-dev2"], lambda tag: release)


@pytest.mark.parametrize("state,size", [("starter", 123), ("uploaded", 0)])
def test_incomplete_upload_requires_recovery(state: str, size: int) -> None:
    tag = "v1.6.0-dev2"
    release = lookup(tag)
    release["assets"] = [{"name": asset_name(tag), "state": state, "size": size}]
    with pytest.raises(DevPrereleaseError, match="recover the asset"):
        decide(VERSION, [tag], [tag], lambda _: release)


def test_release_lookup_errors_are_not_absence() -> None:
    from urllib.error import HTTPError
    from unittest.mock import patch

    with patch(
        "scripts.dev_prerelease.urllib.request.urlopen",
        side_effect=HTTPError("url", 503, "unavailable", Message(), None),
    ):
        with pytest.raises(DevPrereleaseError, match="HTTP 503"):
            published_release(REPO, "v1.6.0-dev2", "token")
    with patch(
        "scripts.dev_prerelease.urllib.request.urlopen",
        side_effect=HTTPError("url", 404, "not found", Message(), None),
    ):
        assert published_release(REPO, "v1.6.0-dev2", "token") is None


def test_changelog_notes_and_invalid_version() -> None:
    assert (
        top_changelog_section(CHANGELOG)
        == "# Retribution v1.6.0\n\n## Features\n* A new feature."
    )
    notes = build_release_notes(CHANGELOG, VERSION, REPO, "old", "new", "23")
    assert "* A new feature." in notes
    assert "An old feature" not in notes
    assert f"https://github.com/{REPO}/compare/old...new" in notes
    assert "1.6.0-23-new-preview" in notes
    assert "compare" not in build_release_notes(
        CHANGELOG, VERSION, REPO, "", "new", "23"
    )
    with pytest.raises(DevPrereleaseError, match="does not reference"):
        build_release_notes(CHANGELOG, Version(1, 7, 0), REPO, "", "new", "23")
    assert (
        parse_version("MAJOR_VERSION = 1\nMINOR_VERSION = 6\nMICRO_VERSION = 0")
        == VERSION
    )


def test_cli_reads_real_local_tags(tmp_path: Path) -> None:
    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    git("init", "-q")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    (tmp_path / "game").mkdir()
    (tmp_path / "game/version.py").write_text(
        "MAJOR_VERSION = 1\nMINOR_VERSION = 6\nMICRO_VERSION = 0\n"
    )
    git("add", ".")
    git("commit", "-qm", "initial")
    git("tag", "v1.6.0-dev9")
    git("tag", "v1.6.0-dev10", "HEAD^{tree}")
    (tmp_path / "next").write_text("next")
    git("add", ".")
    git("commit", "-qm", "next")
    head = git("rev-parse", "HEAD")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "decide", "--head-sha", head, "--repo", REPO],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    decision = json.loads(result.stdout)
    assert decision["tag"] == "v1.6.0-dev11"
    assert decision["baseline_sha"] == git("rev-parse", "HEAD^")
