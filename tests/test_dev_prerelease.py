"""Tests for the weekly dev prerelease selection and release-notes logic.

The fixtures mirror what the workflow feeds ``scripts/dev_prerelease.py``: the
GitHub releases API's creation-date order (as merged from its pages), including
fixtures where the publication order differs, plus local git tag/commit data.
The CLI test exercises the real git peel and ancestry wiring in a throwaway
repository.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Callable

import pytest

from scripts.dev_prerelease import (
    DevPrereleaseError,
    Release,
    Version,
    asset_name,
    build_release_notes,
    decide,
    parse_releases,
    top_changelog_section,
)

SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "dev_prerelease.py"

VERSION_1_6_0 = Version(1, 6, 0)
VERSION_1_7_0 = Version(1, 7, 0)
VERSION_SOURCE = """\
from pathlib import Path

MAJOR_VERSION = 1
MINOR_VERSION = 6
MICRO_VERSION = 0
"""

REPO = "dcs-retribution/dcs-retribution"

CHANGELOG_1_6_0 = """\
# Retribution v1.6.0

## Features/Improvements
* Weekly dev prereleases are published from the dev branch.

## Fixes
* Fixed a crash on mission load.

# Retribution v1.5.0

## Fixes
* Older fix.
"""


def make_fake_git(
    tag_shas: dict[str, str | None], history: dict[str, str | None]
) -> tuple[Callable[[str], str | None], Callable[[str, str], bool]]:
    """Fake the peel and ancestry checks over a commit-parent map."""

    def peel(tag_name: str) -> str | None:
        return tag_shas.get(tag_name)

    def is_ancestor(candidate_sha: str, head_sha: str) -> bool:
        seen: set[str] = set()
        current: str | None = head_sha
        while current is not None and current not in seen:
            seen.add(current)
            current = history.get(current)
        return candidate_sha in seen

    return peel, is_ancestor


def test_skip_when_baseline_at_head() -> None:
    # v1.6.0-dev2 (commit b) is the newest release on head's ancestry and sits
    # exactly at it; a newer release from another branch (commit z) must not
    # change that baseline.
    releases = [
        Release(
            tag_name="v9.0.0",
            prerelease=True,
            published_at="2025-01-03T00:00:00Z",
        ),  # commit z, off dev
        Release(
            tag_name="v1.6.0-dev2",
            prerelease=True,
            published_at="2025-01-02T00:00:00Z",
        ),  # commit b
        Release(
            tag_name="v1.5.0",
            prerelease=False,
            published_at="2025-01-01T00:00:00Z",
        ),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v9.0.0": "z", "v1.6.0-dev2": "b", "v1.5.0": "a"},
        history={"b": "a", "a": None, "z": None},
    )
    decision = decide(
        releases=releases,
        git_tags=["v1.5.0", "v1.6.0-dev2"],
        head_sha="b",
        version=VERSION_1_6_0,
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision.action == "skip"
    assert decision.baseline_tag == "v1.6.0-dev2"
    assert decision.baseline_sha == "b"


def test_publish_when_head_advanced() -> None:
    releases = [
        Release(
            tag_name="v1.6.0-dev2",
            prerelease=True,
            published_at="2025-01-02T00:00:00Z",
        ),  # commit b
        Release(
            tag_name="v1.5.0",
            prerelease=False,
            published_at="2025-01-01T00:00:00Z",
        ),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0-dev2": "b", "v1.5.0": "a"},
        history={"c": "b", "b": "a", "a": None},
    )
    decision = decide(
        releases=releases,
        git_tags=["v1.5.0"],
        head_sha="c",
        version=VERSION_1_6_0,
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision.action == "publish"
    assert decision.baseline_tag == "v1.6.0-dev2"
    assert decision.baseline_sha == "b"
    # The tag continues the published v1.6.0-devN series: dev2 is the highest.
    assert decision.tag == "v1.6.0-dev3"
    assert decision.version == "1.6.0"


def test_release_data_failure_is_not_skip() -> None:
    # An API error body, malformed JSON and a malformed entry must all fail
    # closed; none may degrade into an empty release list and a skip decision.
    with pytest.raises(DevPrereleaseError):
        parse_releases('[{"message": "Not Found"}]')
    with pytest.raises(DevPrereleaseError):
        parse_releases("not json at all")
    with pytest.raises(DevPrereleaseError):
        parse_releases('[{"tag_name": ""}]')
    with pytest.raises(DevPrereleaseError):
        parse_releases('[{"tag_name": "v1.5.0", "published_at": 42}]')
    # A genuinely empty release collection has no baseline either: fail.
    peel, is_ancestor = make_fake_git({}, {})
    with pytest.raises(DevPrereleaseError):
        decide(
            releases=[],
            git_tags=[],
            head_sha="a",
            version=VERSION_1_6_0,
            peel=peel,
            commit_is_ancestor=is_ancestor,
        )


def test_first_dev_number() -> None:
    releases = [
        Release(
            tag_name="v1.5.0",
            prerelease=False,
            published_at="2025-01-01T00:00:00Z",
        ),
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.5.0": "a"},
        history={"b": "a", "a": None},
    )
    decision = decide(
        releases=releases,
        git_tags=["v1.5.0"],
        head_sha="b",
        version=VERSION_1_6_0,
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision.action == "publish"
    assert decision.tag == "v1.6.0-dev1"
    assert decision.dev_number == 1


def test_next_dev_number() -> None:
    releases = [
        Release(
            tag_name="v1.6.0-dev2",
            prerelease=True,
            published_at="2025-01-02T00:00:00Z",
        ),
        Release(
            tag_name="v1.5.0",
            prerelease=False,
            published_at="2025-01-01T00:00:00Z",
        ),
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0-dev2": "b", "v1.5.0": "a"},
        history={"c": "b", "b": "a", "a": None},
    )
    decision = decide(
        releases=releases,
        git_tags=["v1.5.0"],
        head_sha="c",
        version=VERSION_1_6_0,
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision.tag == "v1.6.0-dev3"


def test_number_resets_for_new_version() -> None:
    # v1.6.0-dev5 exists for the old version; the 1.7.0 series starts at 1.
    releases = [
        Release(
            tag_name="v1.6.0-dev5",
            prerelease=True,
            published_at="2025-01-02T00:00:00Z",
        ),
        Release(
            tag_name="v1.6.0",
            prerelease=False,
            published_at="2025-01-01T00:00:00Z",
        ),
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0-dev5": "b", "v1.6.0": "a"},
        history={"c": "b", "b": "a", "a": None},
    )
    decision = decide(
        releases=releases,
        git_tags=["v1.6.0", "v1.6.0-dev5"],
        head_sha="c",
        version=VERSION_1_7_0,
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision.tag == "v1.7.0-dev1"
    assert decision.dev_number == 1


def test_version_not_newer_than_full_release_fails() -> None:
    releases = [
        Release(
            tag_name="v1.6.0",
            prerelease=False,
            published_at="2025-01-01T00:00:00Z",
        ),
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0": "a"},
        history={"b": "a", "a": None},
    )
    with pytest.raises(DevPrereleaseError, match="not newer"):
        decide(
            releases=releases,
            git_tags=["v1.6.0"],
            head_sha="b",
            version=VERSION_1_6_0,
            peel=peel,
            commit_is_ancestor=is_ancestor,
        )


def test_candidate_tag_conflict_fails() -> None:
    releases = [
        Release(
            tag_name="v1.6.0-dev2",
            prerelease=True,
            published_at="2025-01-02T00:00:00Z",
        ),
        Release(
            tag_name="v1.5.0",
            prerelease=False,
            published_at="2025-01-01T00:00:00Z",
        ),
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0-dev2": "b", "v1.5.0": "a"},
        history={"c": "b", "b": "a", "a": None},
    )
    # The candidate v1.6.0-dev3 is already a draft release: drafts don't
    # advance the numbering, so the recomputed candidate still collides.
    with pytest.raises(DevPrereleaseError, match="v1.6.0-dev3"):
        decide(
            releases=releases + [Release(tag_name="v1.6.0-dev3", draft=True)],
            git_tags=["v1.5.0"],
            head_sha="c",
            version=VERSION_1_6_0,
            peel=peel,
            commit_is_ancestor=is_ancestor,
        )
    # The candidate is already a local git tag (release still missing).
    with pytest.raises(DevPrereleaseError, match="v1.6.0-dev3"):
        decide(
            releases=releases,
            git_tags=["v1.5.0", "v1.6.0-dev3"],
            head_sha="c",
            version=VERSION_1_6_0,
            peel=peel,
            commit_is_ancestor=is_ancestor,
        )


def test_current_full_version_tag_blocks_dev_release() -> None:
    releases = [
        Release(
            tag_name="v1.5.0",
            prerelease=False,
            published_at="2025-01-01T00:00:00Z",
        ),
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.5.0": "a"},
        history={"b": "a", "a": None},
    )
    # A bare v1.6.0 git tag exists (its full release not published yet): the
    # 1.6.0 release train is in flight, so no v1.6.0-devN may be published.
    with pytest.raises(DevPrereleaseError, match="v1.6.0"):
        decide(
            releases=releases,
            git_tags=["v1.5.0", "v1.6.0"],
            head_sha="b",
            version=VERSION_1_6_0,
            peel=peel,
            commit_is_ancestor=is_ancestor,
        )
    # A draft release holding the bare tag blocks the same way.
    with pytest.raises(DevPrereleaseError, match="v1.6.0"):
        decide(
            releases=releases + [Release(tag_name="v1.6.0", draft=True)],
            git_tags=["v1.5.0"],
            head_sha="b",
            version=VERSION_1_6_0,
            peel=peel,
            commit_is_ancestor=is_ancestor,
        )


def test_top_changelog_section() -> None:
    section = top_changelog_section(CHANGELOG_1_6_0)
    assert section.startswith("# Retribution v1.6.0")
    assert "Fixed a crash on mission load." in section
    # The section stops at the next '# ' version heading.
    assert "v1.5.0" not in section
    with pytest.raises(DevPrereleaseError):
        top_changelog_section("no headings in this document\n")


def test_release_notes_wrong_version_fails() -> None:
    # The changelog's top section still talks about 1.5.0 while game/version.py
    # reports 1.6.0: the notes must not be built from the wrong version.
    with pytest.raises(DevPrereleaseError, match="1.6.0"):
        build_release_notes(
            CHANGELOG_1_6_0.replace("v1.6.0", "v1.5.0", 1),
            VERSION_1_6_0,
            repo=REPO,
            baseline_sha="aaa",
            head_sha="bbb",
            run_number="42",
        )
    # A top section with no content under the heading is not releasable either.
    with pytest.raises(DevPrereleaseError, match="empty"):
        build_release_notes(
            "# Retribution v1.6.0\n",
            VERSION_1_6_0,
            repo=REPO,
            baseline_sha="aaa",
            head_sha="bbb",
            run_number="42",
        )


def test_release_notes_contains_build_identifier() -> None:
    notes = build_release_notes(
        CHANGELOG_1_6_0,
        VERSION_1_6_0,
        repo=REPO,
        baseline_sha="aaa111",
        head_sha="bbb222",
        run_number="42",
    )
    assert notes.startswith("# Retribution v1.6.0")
    assert "1.6.0-42-bbb222-preview" in notes
    assert f"https://github.com/{REPO}/compare/aaa111...bbb222" in notes


def test_asset_name_matches_release_convention() -> None:
    # release.yml uploads full releases as dcs-retribution.<tag>.zip; dev
    # prereleases follow the same convention.
    assert asset_name("v1.6.0-dev3") == "dcs-retribution.v1.6.0-dev3.zip"
    assert asset_name("v1.5.0") == "dcs-retribution.v1.5.0.zip"
    releases = [
        Release(
            tag_name="v1.5.0",
            prerelease=False,
            published_at="2025-01-01T00:00:00Z",
        ),
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.5.0": "a"},
        history={"b": "a", "a": None},
    )
    decision = decide(
        releases=releases,
        git_tags=["v1.5.0"],
        head_sha="b",
        version=VERSION_1_6_0,
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision.asset_name == "dcs-retribution.v1.6.0-dev1.zip"


def test_parse_releases_keeps_api_order_for_publication_resort() -> None:
    # A release created early but published late must still sort newest.
    payload = json.dumps(
        [
            {
                "tag_name": "v1.5.0",
                "prerelease": False,
                "published_at": "2025-01-05T00:00:00Z",
            },
            {
                "tag_name": "v1.6.0-dev1",
                "prerelease": True,
                "published_at": "2025-01-02T00:00:00Z",
            },
        ]
    )
    releases = parse_releases(payload)
    assert releases[0].tag_name == "v1.5.0"
    assert releases[1].tag_name == "v1.6.0-dev1"


def test_parse_releases_rejects_non_boolean_draft_and_prerelease_flags() -> None:
    # Truthy coercion (bool("false") is True) would misclassify a release and
    # silently change which baseline and version gate apply, so a flag that is
    # not an actual JSON boolean fails closed.
    with pytest.raises(DevPrereleaseError, match="non-boolean"):
        parse_releases(
            '[{"tag_name": "v1.5.0", "draft": "false", '
            '"published_at": "2025-01-01T00:00:00Z"}]'
        )
    with pytest.raises(DevPrereleaseError, match="non-boolean"):
        parse_releases(
            '[{"tag_name": "v1.5.0", "prerelease": "false", '
            '"published_at": "2025-01-01T00:00:00Z"}]'
        )
    with pytest.raises(DevPrereleaseError, match="non-boolean"):
        parse_releases(
            '[{"tag_name": "v1.5.0", "draft": 0, '
            '"published_at": "2025-01-01T00:00:00Z"}]'
        )
    with pytest.raises(DevPrereleaseError, match="non-boolean"):
        parse_releases('[{"tag_name": "v1.5.0", "prerelease": null}]')


def test_parse_releases_requires_published_at_for_published_records() -> None:
    # Only drafts may lack a publish timestamp: a published record without one
    # cannot be ordered by publication chronology, so it fails closed.
    with pytest.raises(DevPrereleaseError, match="published_at"):
        parse_releases('[{"tag_name": "v1.5.0", "prerelease": false}]')
    with pytest.raises(DevPrereleaseError, match="published_at"):
        parse_releases(
            '[{"tag_name": "v1.5.0", "prerelease": false, "published_at": ""}]'
        )
    with pytest.raises(DevPrereleaseError, match="published_at"):
        parse_releases(
            '[{"tag_name": "v1.5.0", "prerelease": false, "published_at": null}]'
        )
    # A draft legitimately has no published_at and still parses.
    releases = parse_releases('[{"tag_name": "v1.6.0", "draft": true}]')
    assert releases == [Release(tag_name="v1.6.0", draft=True)]


def _init_repo_with_two_commits(repo: Path) -> tuple[str, str]:
    def run(*args: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()

    repo.mkdir(parents=True, exist_ok=True)
    run("init", "-q")
    run("config", "user.email", "test@example.com")
    run("config", "user.name", "Test")
    run("commit", "--allow-empty", "-m", "base")
    base_sha = run("rev-parse", "HEAD")
    run("tag", "v1.5.0")
    run("commit", "--allow-empty", "-m", "head")
    head_sha = run("rev-parse", "HEAD")
    return base_sha, head_sha


def _run_cli(
    repo: Path, head_sha: str, *extra: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "decide",
            "--head-sha",
            head_sha,
            "--version-file",
            "version.py",
            "--releases",
            "releases.json",
            "--git-tags",
            "git_tags.txt",
            *extra,
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_decide_uses_real_git(tmp_path: Path) -> None:
    base_sha, head_sha = _init_repo_with_two_commits(tmp_path)
    (tmp_path / "version.py").write_text(VERSION_SOURCE, encoding="utf-8")
    (tmp_path / "releases.json").write_text(
        json.dumps(
            [
                {
                    "tag_name": "v1.5.0",
                    "prerelease": False,
                    "published_at": "2025-01-01T00:00:00Z",
                }
            ]
        ),
        encoding="utf-8",
    )
    (tmp_path / "git_tags.txt").write_text("v1.5.0\n", encoding="utf-8")
    result = _run_cli(tmp_path, head_sha)
    assert result.returncode == 0, result.stderr
    decision = json.loads(result.stdout)
    assert decision["action"] == "publish"
    assert decision["baseline_tag"] == "v1.5.0"
    # The real git peel resolves the tag to the commit it points at.
    assert decision["baseline_sha"] == base_sha
    assert decision["tag"] == "v1.6.0-dev1"
    assert decision["asset_name"] == "dcs-retribution.v1.6.0-dev1.zip"
