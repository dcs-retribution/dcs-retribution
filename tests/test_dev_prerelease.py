"""Tests for the weekly dev prerelease selection logic.

The fixtures mirror what the workflow feeds ``scripts/dev_prerelease.py``: the
GitHub releases API's creation-date order (as merged from its pages), including
fixtures where the publication order differs, plus local git tag/commit data.
The CLI tests additionally exercise the real git peel and ancestry wiring in a
throwaway repository.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Callable

from scripts.dev_prerelease import (
    Baseline,
    Decision,
    DevPrereleaseError,
    Release,
    Version,
    assert_remote_tag_absent,
    decide,
    find_tag_conflict,
    next_dev_number,
    parse_releases,
    parse_version,
    select_ancestry_baseline,
    select_full_baseline,
    sort_releases,
    validate_against_preflight,
)

SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "dev_prerelease.py"

VERSION_1_6_0 = Version(1, 6, 0)
VERSION_SOURCE = """\
from pathlib import Path

MAJOR_VERSION = 1
MINOR_VERSION = 6
MICRO_VERSION = 0
"""

GIT_TAGS = ["v1.5.0", "v1.6.0-dev1", "v1.6.0-dev2"]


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


def test_parse_version_reads_embedded_constants() -> None:
    assert parse_version(VERSION_SOURCE) == VERSION_1_6_0


def test_parse_version_rejects_missing_constant() -> None:
    try:
        parse_version("MAJOR_VERSION = 1\nMINOR_VERSION = 6\n")
    except DevPrereleaseError as error:
        assert "MICRO_VERSION" in str(error)
    else:
        raise AssertionError("expected DevPrereleaseError")


def test_skip_when_newest_ancestral_release_is_at_head() -> None:
    # v1.6.0-dev3 (commit b) is the newest release on head's ancestry and sits
    # exactly at it; a newer release from another branch (commit z) must not
    # change that baseline.
    releases = [
        Release(tag_name="v9.0.0", prerelease=True),  # commit z, off dev
        Release(tag_name="v1.6.0-dev3", prerelease=True),  # commit b
        Release(tag_name="v1.6.0", prerelease=False),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v9.0.0": "z", "v1.6.0-dev3": "b", "v1.6.0": "a"},
        history={"c": "b", "b": "a", "a": None, "z": None},
    )
    decision = decide(
        releases=releases,
        git_tags=GIT_TAGS,
        head_sha="b",
        version=VERSION_1_6_0,
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision == Decision(
        action="skip",
        reason=(
            "no new commits since release v1.6.0-dev3 (b) on this commit's history"
        ),
        baseline_tag="v1.6.0-dev3",
        baseline_sha="b",
    )


def test_publish_when_head_is_newer_than_newest_ancestral_release() -> None:
    releases = [
        Release(tag_name="v1.6.0-dev3", prerelease=True),  # commit b
        Release(tag_name="v1.5.0", prerelease=False),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0-dev3": "b", "v1.5.0": "a"},
        history={"c": "b", "b": "a", "a": None},
    )
    decision = decide(
        releases=releases,
        git_tags=GIT_TAGS,
        head_sha="c",
        version=VERSION_1_6_0,
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision == Decision(
        action="publish",
        reason=(
            "new commits since v1.6.0-dev3; publishing v1.6.0-dev4 "
            "(latest full release v1.5.0)"
        ),
        baseline_tag="v1.6.0-dev3",
        baseline_sha="b",
        full_baseline_tag="v1.5.0",
        version="1.6.0",
        dev_number=4,
        tag="v1.6.0-dev4",
        name="1.6.0-dev4",
    )


def test_off_branch_release_does_not_change_baseline() -> None:
    # The newest release overall is a prerelease cut from another branch, so
    # the change baseline falls to the newest release on head's ancestry while
    # the version baseline stays repository-wide (v1.5.0).
    releases = [
        Release(tag_name="v2.0.0-rc1", prerelease=True),  # commit z, off dev
        Release(tag_name="v1.5.0", prerelease=False),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v2.0.0-rc1": "z", "v1.5.0": "a"},
        history={"b": "a", "a": None, "z": None},
    )
    baseline = select_ancestry_baseline(releases, "b", peel, is_ancestor)
    assert baseline == Baseline(release=releases[1], tag_sha="a")
    decision = decide(
        releases=releases,
        git_tags=["v1.5.0"],
        head_sha="b",
        version=VERSION_1_6_0,
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision.tag == "v1.6.0-dev1"


def test_no_ancestral_release_fails() -> None:
    releases = [Release(tag_name="v2.0.0", prerelease=False)]  # commit z, off dev
    peel, is_ancestor = make_fake_git(
        tag_shas={"v2.0.0": "z"}, history={"z": None, "b": None}
    )
    try:
        decide(
            releases=releases,
            git_tags=[],
            head_sha="b",
            version=VERSION_1_6_0,
            peel=peel,
            commit_is_ancestor=is_ancestor,
        )
    except DevPrereleaseError as error:
        assert "no published release found on the history" in str(error)
    else:
        raise AssertionError("expected DevPrereleaseError")


def test_no_full_release_fails() -> None:
    # Only weekly prereleases exist on history: a baseline is found but no
    # version baseline exists.
    releases = [
        Release(tag_name="v1.6.0-dev2", prerelease=True),  # commit b
        Release(tag_name="v1.6.0-dev1", prerelease=True),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0-dev2": "b", "v1.6.0-dev1": "a"},
        history={"c": "b", "b": "a", "a": None},
    )
    try:
        decide(
            releases=releases,
            git_tags=[],
            head_sha="c",
            version=VERSION_1_6_0,
            peel=peel,
            commit_is_ancestor=is_ancestor,
        )
    except DevPrereleaseError as error:
        assert "no published full release" in str(error)
    else:
        raise AssertionError("expected DevPrereleaseError")


def test_version_not_newer_than_full_release_fails() -> None:
    releases = [
        Release(tag_name="v1.6.0", prerelease=False),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0": "a"}, history={"b": "a", "a": None}
    )
    try:
        decide(
            releases=releases,
            git_tags=[],
            head_sha="b",
            version=VERSION_1_6_0,
            peel=peel,
            commit_is_ancestor=is_ancestor,
        )
    except DevPrereleaseError as error:
        message = str(error)
        assert "is not newer than the latest full release v1.6.0" in message
        assert "bump" in message
    else:
        raise AssertionError("expected DevPrereleaseError")


def test_numbering_continues_from_highest_published_dev_release() -> None:
    releases = [
        Release(tag_name="v1.5.0-dev7", prerelease=True),  # commit d, other version
        Release(tag_name="v1.6.0-dev2", prerelease=True),  # commit c
        Release(tag_name="v1.6.0-dev1", prerelease=True),  # commit b
        Release(tag_name="v1.5.0", prerelease=False),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={
            "v1.5.0-dev7": "d",
            "v1.6.0-dev2": "c",
            "v1.6.0-dev1": "b",
            "v1.5.0": "a",
        },
        history={"e": "d", "d": "c", "c": "b", "b": "a", "a": None},
    )
    decision = decide(
        releases=releases,
        git_tags=GIT_TAGS,
        head_sha="e",
        version=VERSION_1_6_0,
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision.tag == "v1.6.0-dev3"


def test_first_prerelease_after_new_full_release_starts_at_one() -> None:
    # v1.6.0-dev9 predates the v1.6.0 full release; after bumping to 1.7.0 the
    # numbering restarts at 1.
    releases = [
        Release(tag_name="v1.6.0-dev9", prerelease=True),  # commit c
        Release(tag_name="v1.6.0", prerelease=False),  # commit b
        Release(tag_name="v1.5.0", prerelease=False),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0-dev9": "c", "v1.6.0": "b", "v1.5.0": "a"},
        history={"d": "c", "c": "b", "b": "a", "a": None},
    )
    decision = decide(
        releases=releases,
        git_tags=[],
        head_sha="d",
        version=Version(1, 7, 0),
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision.tag == "v1.7.0-dev1"


def test_dev_tags_older_than_full_baseline_are_ignored() -> None:
    # v1.6.0-dev4 is older than the v1.6.0 full release, so it must not push
    # the 1.7.0 numbering forward ("since that full release").
    releases = [
        Release(tag_name="v1.6.0", prerelease=False),  # commit b
        Release(tag_name="v1.6.0-dev4", prerelease=True),  # commit a
        Release(tag_name="v1.5.0", prerelease=False),  # commit root
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0": "b", "v1.6.0-dev4": "a", "v1.5.0": "root"},
        history={"c": "b", "b": "a", "a": "root", "root": None},
    )
    decision = decide(
        releases=releases,
        git_tags=[],
        head_sha="c",
        version=Version(1, 7, 0),
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision.tag == "v1.7.0-dev1"


def test_sort_releases_orders_by_published_at_not_api_order() -> None:
    # The API lists by creation date: v1.6.0 was created last but published
    # first, and the draft has no published_at and sorts last regardless.
    api_order = [
        Release(
            tag_name="v1.6.0", prerelease=False, published_at="2024-05-01T00:00:00Z"
        ),
        Release(tag_name="staging", draft=True),
        Release(
            tag_name="v1.6.0-dev3", prerelease=True, published_at="2024-05-08T00:00:00Z"
        ),
    ]
    assert sort_releases(api_order) == [api_order[2], api_order[0], api_order[1]]


def test_sort_releases_keeps_api_order_on_equal_timestamps() -> None:
    # The sort is stable: equal published_at timestamps keep the order the
    # API returned, and the draft (no published_at) still sorts last.
    releases = [
        Release(
            tag_name="v1.6.0-dev2", prerelease=True, published_at="2024-05-08T00:00:00Z"
        ),
        Release(
            tag_name="v1.6.0-dev1", prerelease=True, published_at="2024-05-08T00:00:00Z"
        ),
        Release(tag_name="staging", draft=True),
    ]
    assert sort_releases(releases) == releases


def test_selection_follows_publication_order_when_api_order_differs() -> None:
    # v1.6.0 was created after v1.6.0-dev1's draft (so the API lists it
    # first) but published before it: the baseline, the full-release baseline
    # and the dev numbering must all follow publication chronology, not the
    # API's creation order.
    releases = [
        Release(
            tag_name="v1.6.0", prerelease=False, published_at="2024-05-01T00:00:00Z"
        ),  # commit a
        Release(
            tag_name="v1.7.0-dev1", prerelease=True, published_at="2024-05-03T00:00:00Z"
        ),  # commit b
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0": "a", "v1.7.0-dev1": "b"},
        history={"c": "b", "b": "a", "a": None},
    )
    decision = decide(
        releases=releases,
        git_tags=GIT_TAGS,
        head_sha="c",
        version=Version(1, 7, 0),
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision == Decision(
        action="publish",
        reason=(
            "new commits since v1.7.0-dev1; publishing v1.7.0-dev2 "
            "(latest full release v1.6.0)"
        ),
        baseline_tag="v1.7.0-dev1",
        baseline_sha="b",
        full_baseline_tag="v1.6.0",
        version="1.7.0",
        dev_number=2,
        tag="v1.7.0-dev2",
        name="1.7.0-dev2",
    )


def test_full_baseline_is_latest_published_not_first_listed() -> None:
    # The API listed the older v1.5.0 first (it was created later but
    # published earlier); the full-release baseline is the latest published.
    releases = [
        Release(
            tag_name="v1.5.0", prerelease=False, published_at="2024-04-01T00:00:00Z"
        ),
        Release(
            tag_name="v1.6.0", prerelease=False, published_at="2024-05-01T00:00:00Z"
        ),
    ]
    assert select_full_baseline(sort_releases(releases)) == releases[1]


def test_next_dev_number_ignores_other_versions() -> None:
    full = Release(tag_name="v1.5.0", prerelease=False)
    releases = [
        Release(tag_name="v1.5.0-dev3", prerelease=True),
        Release(tag_name="v9.9.9-dev1", prerelease=True),
        full,
    ]
    assert next_dev_number(releases, full, VERSION_1_6_0) == 1


def test_drafts_are_ignored_for_baseline_and_numbering() -> None:
    # A draft at head must not act as a baseline, and drafts of other numbers
    # don't affect counting; the published dev2 release below it stays the
    # numbering input.
    releases = [
        Release(tag_name="v1.6.0-dev99", draft=True),  # commit c, at head
        Release(tag_name="v1.6.0-dev2", prerelease=True),  # commit b
        Release(tag_name="v1.5.0", prerelease=False),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0-dev99": "c", "v1.6.0-dev2": "b", "v1.5.0": "a"},
        history={"c": "b", "b": "a", "a": None},
    )
    decision = decide(
        releases=releases,
        git_tags=GIT_TAGS,
        head_sha="c",
        version=VERSION_1_6_0,
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert decision.action == "publish"
    assert decision.baseline_tag == "v1.6.0-dev2"


def test_draft_collision_fails_without_incrementing() -> None:
    # A draft already holds the candidate tag dev3; the run must fail rather
    # than silently moving to dev4.
    releases = [
        Release(tag_name="v1.6.0-dev2", prerelease=True),  # commit b
        Release(tag_name="v1.6.0-dev3", draft=True),  # tag held by a draft
        Release(tag_name="v1.5.0", prerelease=False),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0-dev2": "b", "v1.6.0-dev3": None, "v1.5.0": "a"},
        history={"c": "b", "b": "a", "a": None},
    )
    try:
        decide(
            releases=releases,
            git_tags=GIT_TAGS,
            head_sha="c",
            version=VERSION_1_6_0,
            peel=peel,
            commit_is_ancestor=is_ancestor,
        )
    except DevPrereleaseError as error:
        message = str(error)
        assert "v1.6.0-dev3 conflicts" in message
        assert "draft release" in message
    else:
        raise AssertionError("expected DevPrereleaseError")


def test_collision_with_existing_git_tag_fails() -> None:
    tag = "v1.6.0-dev4"
    conflict = find_tag_conflict(
        tag, [Release(tag_name="v1.5.0", prerelease=False)], ["v1.5.0", tag]
    )
    assert conflict is not None
    assert "git tag" in conflict


def test_recheck_accepts_unchanged_selection() -> None:
    # Nothing was published between preflight and the recheck: publishing
    # may proceed.
    decision = Decision(
        action="publish",
        reason="new commits since v1.6.0-dev3",
        baseline_tag="v1.6.0-dev3",
        baseline_sha="b",
        full_baseline_tag="v1.6.0",
        version="1.7.0",
        dev_number=2,
        tag="v1.7.0-dev2",
        name="1.7.0-dev2",
    )
    validate_against_preflight(
        decision,
        head_sha="c",
        expected_tag="v1.7.0-dev2",
        expected_baseline_tag="v1.6.0-dev3",
        expected_baseline_sha="b",
        expected_full_baseline_tag="v1.6.0",
    )


def test_recheck_fails_when_candidate_tag_changed() -> None:
    decision = Decision(
        action="publish",
        reason="new commits since v1.6.0-dev3",
        baseline_tag="v1.6.0-dev3",
        baseline_sha="b",
        full_baseline_tag="v1.6.0",
        version="1.7.0",
        dev_number=3,
        tag="v1.7.0-dev3",
        name="1.7.0-dev3",
    )
    try:
        validate_against_preflight(
            decision,
            head_sha="c",
            expected_tag="v1.7.0-dev2",
            expected_baseline_tag="v1.6.0-dev3",
            expected_baseline_sha="b",
            expected_full_baseline_tag="v1.6.0",
        )
    except DevPrereleaseError as error:
        assert "candidate v1.7.0-dev2 -> v1.7.0-dev3" in str(error)
    else:
        raise AssertionError("expected DevPrereleaseError")


def test_recheck_detects_baseline_change_when_candidate_tag_is_unchanged() -> None:
    # An intervening v1.9.0-dev1 is published at b2 between preflight and the
    # recheck. It does not touch the v1.7.0 series, so the recomputed
    # candidate tag stays v1.7.0-dev2 — but the change baseline moved, and
    # publishing would misreport the change range, so the recheck must fail.
    preflight_releases = [
        Release(
            tag_name="v1.7.0-dev1", prerelease=True, published_at="2024-05-03T00:00:00Z"
        ),  # commit b
        Release(
            tag_name="v1.6.0", prerelease=False, published_at="2024-05-01T00:00:00Z"
        ),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.7.0-dev1": "b", "v1.6.0": "a", "v1.9.0-dev1": "b2"},
        history={"c": "b2", "b2": "b", "b": "a", "a": None},
    )
    preflight = decide(
        releases=preflight_releases,
        git_tags=[],
        head_sha="c",
        version=Version(1, 7, 0),
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert preflight.tag == "v1.7.0-dev2"
    assert preflight.baseline_tag is not None
    assert preflight.baseline_sha is not None
    assert preflight.full_baseline_tag is not None
    recheck_releases = [
        Release(
            tag_name="v1.9.0-dev1", prerelease=True, published_at="2024-05-12T00:00:00Z"
        ),  # commit b2, published mid-run
        *preflight_releases,
    ]
    recomputed = decide(
        releases=recheck_releases,
        git_tags=[],
        head_sha="c",
        version=Version(1, 7, 0),
        peel=peel,
        commit_is_ancestor=is_ancestor,
    )
    assert recomputed.tag == preflight.tag
    try:
        validate_against_preflight(
            recomputed,
            head_sha="c",
            expected_tag=preflight.tag,
            expected_baseline_tag=preflight.baseline_tag,
            expected_baseline_sha=preflight.baseline_sha,
            expected_full_baseline_tag=preflight.full_baseline_tag,
        )
    except DevPrereleaseError as error:
        assert "baseline release v1.7.0-dev1 -> v1.9.0-dev1" in str(error)
    else:
        raise AssertionError("expected DevPrereleaseError")


def test_recheck_fails_when_full_baseline_changed() -> None:
    decision = Decision(
        action="publish",
        reason="new commits since v1.6.0-dev3",
        baseline_tag="v1.6.0-dev3",
        baseline_sha="b",
        full_baseline_tag="v1.7.0",
        version="1.7.0",
        dev_number=2,
        tag="v1.7.0-dev2",
        name="1.7.0-dev2",
    )
    try:
        validate_against_preflight(
            decision,
            head_sha="c",
            expected_tag="v1.7.0-dev2",
            expected_baseline_tag="v1.6.0-dev3",
            expected_baseline_sha="b",
            expected_full_baseline_tag="v1.6.0",
        )
    except DevPrereleaseError as error:
        assert "full-release baseline v1.6.0 -> v1.7.0" in str(error)
    else:
        raise AssertionError("expected DevPrereleaseError")


def test_recheck_accepts_same_sha_already_published_skip() -> None:
    # This run's prerelease was published previously (a rerun after a partial
    # failure): the recomputed baseline sits at the run commit itself, which
    # is the accepted already-published skip even though the baseline moved.
    decision = Decision(
        action="skip",
        reason="no new commits since release v1.7.0-dev2 (c) on this commit's history",
        baseline_tag="v1.7.0-dev2",
        baseline_sha="c",
    )
    validate_against_preflight(
        decision,
        head_sha="c",
        expected_tag="v1.7.0-dev2",
        expected_baseline_tag="v1.6.0-dev1",
        expected_baseline_sha="b",
        expected_full_baseline_tag="v1.6.0",
    )


def test_unresolvable_tag_is_not_a_baseline() -> None:
    # The newest release's tag was deleted locally, so the baseline falls to
    # the next release on ancestry, which sits at head: skip.
    releases = [
        Release(tag_name="v1.6.0-dev9", prerelease=True),  # tag deleted
        Release(tag_name="v1.6.0-dev8", prerelease=True),  # commit b, at head
        Release(tag_name="v1.5.0", prerelease=False),  # commit a
    ]
    peel, is_ancestor = make_fake_git(
        tag_shas={"v1.6.0-dev9": None, "v1.6.0-dev8": "b", "v1.5.0": "a"},
        history={"b": "a", "a": None},
    )
    baseline = select_ancestry_baseline(releases, "b", peel, is_ancestor)
    assert baseline == Baseline(release=releases[1], tag_sha="b")


def test_full_baseline_skips_drafts_and_prereleases() -> None:
    releases = [
        Release(tag_name="v1.7.0-dev1", prerelease=True),
        Release(tag_name="v1.7.0-rc1", prerelease=True),
        Release(tag_name="v9.0.0", draft=True),
        Release(tag_name="v1.6.0", prerelease=False),
    ]
    assert select_full_baseline(releases) == releases[3]


def test_parse_releases_reads_api_fields() -> None:
    payload = json.dumps(
        [
            {"tag_name": "v1.6.0-dev2", "draft": False, "prerelease": True},
            {"tag_name": "v1.6.0", "draft": False, "prerelease": False},
            {"tag_name": "staging", "draft": True},
        ]
    )
    assert parse_releases(payload) == [
        Release(tag_name="v1.6.0-dev2", draft=False, prerelease=True),
        Release(tag_name="v1.6.0", draft=False, prerelease=False),
        Release(tag_name="staging", draft=True, prerelease=False),
    ]


def test_parse_releases_rejects_entries_without_tag() -> None:
    try:
        parse_releases(json.dumps([{"draft": False}]))
    except DevPrereleaseError as error:
        assert "tag_name" in str(error)
    else:
        raise AssertionError("expected DevPrereleaseError")


def test_parse_releases_reads_published_at() -> None:
    payload = json.dumps(
        [
            {
                "tag_name": "v1.6.0",
                "draft": False,
                "prerelease": False,
                "published_at": "2024-05-01T00:00:00Z",
            },
            {"tag_name": "staging", "draft": True},
        ]
    )
    assert parse_releases(payload) == [
        Release(
            tag_name="v1.6.0",
            draft=False,
            prerelease=False,
            published_at="2024-05-01T00:00:00Z",
        ),
        Release(tag_name="staging", draft=True, prerelease=False, published_at=None),
    ]


def test_parse_releases_rejects_non_string_published_at() -> None:
    try:
        parse_releases(json.dumps([{"tag_name": "v1.6.0", "published_at": 1714500000}]))
    except DevPrereleaseError as error:
        assert "published_at" in str(error)
    else:
        raise AssertionError("expected DevPrereleaseError")


def _run_git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def _init_repo_with_two_commits(repo: Path) -> tuple[str, str]:
    """A repo with commit one tagged (annotated) and an untagged head commit."""
    _run_git(repo, "init", "-b", "main")
    _run_git(repo, "config", "user.email", "test@example.com")
    _run_git(repo, "config", "user.name", "Weekly Prerelease Tests")
    (repo / "file.txt").write_text("one\n", encoding="utf-8")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "one")
    base_sha = _run_git(repo, "rev-parse", "HEAD")
    _run_git(repo, "tag", "-a", "v1.5.0", "-m", "full release")
    (repo / "file.txt").write_text("two\n", encoding="utf-8")
    _run_git(repo, "commit", "-am", "two")
    head_sha = _run_git(repo, "rev-parse", "HEAD")
    return base_sha, head_sha


def _write_cli_inputs(repo: Path, releases: list[dict[str, object]]) -> None:
    (repo / "game").mkdir(exist_ok=True)
    (repo / "game" / "version.py").write_text(VERSION_SOURCE, encoding="utf-8")
    (repo / "releases.json").write_text(json.dumps(releases), encoding="utf-8")
    (repo / "git_tags.txt").write_text("v1.5.0\n", encoding="utf-8")


def _run_cli(repo: Path, head_sha: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "decide",
            "--head-sha",
            head_sha,
            "--version-file",
            "game/version.py",
            "--releases",
            "releases.json",
            "--git-tags",
            "git_tags.txt",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_peels_annotated_tag_and_publishes(tmp_path: Path) -> None:
    base_sha, head_sha = _init_repo_with_two_commits(tmp_path)
    _write_cli_inputs(
        tmp_path,
        [{"tag_name": "v1.5.0", "draft": False, "prerelease": False}],
    )
    result = _run_cli(tmp_path, head_sha)
    assert result.returncode == 0, result.stderr
    decision = json.loads(result.stdout)
    assert decision["action"] == "publish"
    assert decision["baseline_tag"] == "v1.5.0"
    # The annotated tag resolves to the commit it points at, not the tag object.
    assert decision["baseline_sha"] == base_sha
    assert decision["tag"] == "v1.6.0-dev1"
    assert decision["full_baseline_tag"] == "v1.5.0"


def test_cli_skips_when_head_is_the_released_commit(tmp_path: Path) -> None:
    _, head_sha = _init_repo_with_two_commits(tmp_path)
    _run_git(tmp_path, "tag", "v1.5.0-dev1")  # lightweight tag at head
    _write_cli_inputs(
        tmp_path,
        [{"tag_name": "v1.5.0-dev1", "draft": False, "prerelease": True}],
    )
    result = _run_cli(tmp_path, head_sha)
    assert result.returncode == 0, result.stderr
    decision = json.loads(result.stdout)
    assert decision["action"] == "skip"
    assert decision["baseline_tag"] == "v1.5.0-dev1"


def test_cli_fails_with_actionable_message_on_missing_ancestry(
    tmp_path: Path,
) -> None:
    _, head_sha = _init_repo_with_two_commits(tmp_path)
    _write_cli_inputs(
        tmp_path,
        [{"tag_name": "v2.0.0", "draft": False, "prerelease": False}],
    )
    result = _run_cli(tmp_path, head_sha)
    assert result.returncode == 1
    assert "no published release found on the history" in result.stderr


def _run_assert_tag_absent_cli(
    repo: Path, tag: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "assert-tag-absent", "--tag", tag],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def _make_repo_with_origin(tmp_path: Path) -> Path:
    """A checkout whose origin is a bare repository beside it."""
    work = tmp_path / "work"
    work.mkdir()
    origin = tmp_path / "origin.git"
    _run_git(tmp_path, "init", "--bare", "-b", "main", "origin.git")
    _run_git(work, "init", "-b", "main")
    _run_git(work, "config", "user.email", "test@example.com")
    _run_git(work, "config", "user.name", "Weekly Prerelease Tests")
    (work / "file.txt").write_text("one\n", encoding="utf-8")
    _run_git(work, "add", ".")
    _run_git(work, "commit", "-m", "one")
    _run_git(work, "remote", "add", "origin", str(origin))
    _run_git(work, "push", "--quiet", "-u", "origin", "main")
    return work


def test_remote_tag_absent_allows_publish(tmp_path: Path) -> None:
    # The healthy draft flow: a draft never creates its tag, so the remote
    # still lacks the tag (a local-only tag must not block publishing).
    work = _make_repo_with_origin(tmp_path)
    _run_git(work, "tag", "v1.6.0-dev1")
    assert_remote_tag_absent("v1.6.0-dev1", "origin", cwd=str(work))


def test_remote_tag_appearing_mid_run_fails_closed(tmp_path: Path) -> None:
    # A tag pushed by another actor after the draft was created would be
    # adopted at publish (the draft's commitish is ignored), so the guard
    # must fail the run and point at the conflict.
    work = _make_repo_with_origin(tmp_path)
    _run_git(work, "tag", "-a", "v1.6.0-dev1", "-m", "another actor")
    _run_git(work, "push", "--quiet", "origin", "v1.6.0-dev1")
    try:
        assert_remote_tag_absent("v1.6.0-dev1", "origin", cwd=str(work))
    except DevPrereleaseError as error:
        message = str(error)
        assert "already exists on origin" in message
        assert "adopt" in message
    else:
        raise AssertionError("expected DevPrereleaseError")


def test_unreachable_remote_fails_closed_with_distinct_message(
    tmp_path: Path,
) -> None:
    # An unreachable remote is not the same as an absent or present tag: the
    # failure must say the tag state is unknown instead of guessing either way.
    work = _make_repo_with_origin(tmp_path)
    try:
        assert_remote_tag_absent("v1.6.0-dev1", "no-such-remote", cwd=str(work))
    except DevPrereleaseError as error:
        message = str(error)
        assert "could not check refs/tags/v1.6.0-dev1 on no-such-remote" in message
        assert "unknown" in message
    else:
        raise AssertionError("expected DevPrereleaseError")


def test_cli_assert_tag_absent_passes_when_absent(tmp_path: Path) -> None:
    work = _make_repo_with_origin(tmp_path)
    result = _run_assert_tag_absent_cli(work, "v1.6.0-dev1")
    assert result.returncode == 0, result.stderr
    assert "absent on origin" in result.stdout


def test_cli_assert_tag_absent_fails_when_remote_tag_exists(
    tmp_path: Path,
) -> None:
    work = _make_repo_with_origin(tmp_path)
    _run_git(work, "tag", "v1.6.0-dev1")
    _run_git(work, "push", "--quiet", "origin", "v1.6.0-dev1")
    result = _run_assert_tag_absent_cli(work, "v1.6.0-dev1")
    assert result.returncode == 1
    assert "already exists on origin" in result.stderr


def _run_recheck_cli(
    repo: Path,
    head_sha: str,
    expected_tag: str,
    expected_baseline_tag: str,
    expected_baseline_sha: str,
    expected_full_baseline_tag: str,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "recheck",
            "--head-sha",
            head_sha,
            "--version-file",
            "game/version.py",
            "--releases",
            "releases.json",
            "--git-tags",
            "git_tags.txt",
            "--expected-tag",
            expected_tag,
            "--expected-baseline-tag",
            expected_baseline_tag,
            "--expected-baseline-sha",
            expected_baseline_sha,
            "--expected-full-baseline-tag",
            expected_full_baseline_tag,
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_recheck_passes_when_selection_unchanged(tmp_path: Path) -> None:
    base_sha, head_sha = _init_repo_with_two_commits(tmp_path)
    _write_cli_inputs(
        tmp_path,
        [
            {
                "tag_name": "v1.5.0",
                "draft": False,
                "prerelease": False,
                "published_at": "2024-05-01T00:00:00Z",
            }
        ],
    )
    decided = json.loads(_run_cli(tmp_path, head_sha).stdout)
    assert decided["baseline_sha"] == base_sha
    result = _run_recheck_cli(
        tmp_path,
        head_sha,
        expected_tag=decided["tag"],
        expected_baseline_tag=decided["baseline_tag"],
        expected_baseline_sha=decided["baseline_sha"],
        expected_full_baseline_tag=decided["full_baseline_tag"],
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["tag"] == decided["tag"]


def test_cli_recheck_fails_when_intervening_release_changed_baseline(
    tmp_path: Path,
) -> None:
    base_sha, head_sha = _init_repo_with_two_commits(tmp_path)
    _write_cli_inputs(
        tmp_path,
        [
            {
                "tag_name": "v1.5.0",
                "draft": False,
                "prerelease": False,
                "published_at": "2024-05-01T00:00:00Z",
            }
        ],
    )
    decided = json.loads(_run_cli(tmp_path, head_sha).stdout)
    # An intervening prerelease is published at the same commit mid-run: the
    # candidate tag v1.6.0-dev1 and even the baseline commit stay identical,
    # but the baseline release itself changed, so the recheck must fail.
    _run_git(tmp_path, "tag", "v1.9.0-dev1", base_sha)
    (tmp_path / "releases.json").write_text(
        json.dumps(
            [
                {
                    "tag_name": "v1.9.0-dev1",
                    "draft": False,
                    "prerelease": True,
                    "published_at": "2024-05-08T00:00:00Z",
                },
                {
                    "tag_name": "v1.5.0",
                    "draft": False,
                    "prerelease": False,
                    "published_at": "2024-05-01T00:00:00Z",
                },
            ]
        ),
        encoding="utf-8",
    )
    result = _run_recheck_cli(
        tmp_path,
        head_sha,
        expected_tag=decided["tag"],
        expected_baseline_tag=decided["baseline_tag"],
        expected_baseline_sha=decided["baseline_sha"],
        expected_full_baseline_tag=decided["full_baseline_tag"],
    )
    assert result.returncode == 1
    assert "baseline release v1.5.0 -> v1.9.0-dev1" in result.stderr
    assert "publishing nothing" in result.stderr
