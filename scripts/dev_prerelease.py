#!/usr/bin/env python3
"""Selection and numbering logic for the weekly dev prerelease.

The weekly dev prerelease workflow (.github/workflows/weekly-dev-prerelease.yml)
collects the repository's GitHub releases and local git tags and asks this
script what to do:

* The newest published release on the run commit's history defines the change
  baseline (drafts and releases from branches outside that history never do).
  "Newest" means latest ``published_at``: the releases API orders by creation
  date, so the collected pages are re-sorted into publication order before
  selection. If that release is already at the run commit, there is nothing
  new to release and the workflow skips lint, tests, build and publish.
* Otherwise the release version comes from ``game/version.py`` and must be
  newer than the latest published full release (a non-prerelease release with
  a strict ``vX.Y.Z`` tag, repository-wide). If it is not, maintainers must
  bump ``game/version.py`` on dev.
* The candidate tag is ``v<version>-dev<N>`` where N is one greater than the
  highest published ``v<version>-dev<N>`` published after that full release,
  restarting at 1 for a new embedded version. If the candidate tag already
  exists as a draft, a published release or a git tag, the run fails without
  overwriting anything.
* The workflow re-runs the selection with ``recheck`` right before publishing
  and fails when an intervening published release changed the baseline, the
  full-release baseline or the candidate tag — even when the recomputed tag
  is unchanged. The one accepted difference is a release that already sits at
  the run commit (the prerelease was published previously, or another release
  covers it), which skips as already up to date.
* Immediately before publishing, the workflow asserts the candidate tag is
  still absent on the remote (``assert-tag-absent``). A draft never creates
  its tag, and publishing adopts an existing tag while ignoring
  ``target_commitish``, so a tag that appeared after the preflight would
  silently point the release elsewhere. Tag presence and check failures both
  fail the run and leave the draft in place.

The core functions are pure (git access is injected) so tests drive them with
fixtures, and the CLI wires them to the local git checkout and prints a JSON
decision for the workflow. Stdlib only, so the workflow can run it with the
runner's plain ``python3``.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Sequence

FULL_VERSION_TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


class DevPrereleaseError(Exception):
    """A fatal selection condition: no baseline, version gate failed, tag conflict."""


@dataclass(frozen=True)
class Release:
    """One GitHub release as the API returned it.

    ``published_at`` is the ISO-8601 publish timestamp (absent for drafts);
    :func:`sort_releases` orders releases by it, so callers must not rely on
    the API's creation-date order.
    """

    tag_name: str
    draft: bool = False
    prerelease: bool = False
    published_at: str | None = None


@dataclass(frozen=True)
class Version:
    """The application version embedded in ``game/version.py``."""

    major: int
    minor: int
    micro: int

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.micro}"

    def as_tuple(self) -> tuple[int, int, int]:
        return (self.major, self.minor, self.micro)


@dataclass(frozen=True)
class Baseline:
    """The newest published release on the run commit's ancestry."""

    release: Release
    tag_sha: str


@dataclass(frozen=True)
class Decision:
    """What the workflow should do, with the metadata publish needs."""

    action: str  # "publish" or "skip"
    reason: str
    baseline_tag: str | None = None
    baseline_sha: str | None = None
    full_baseline_tag: str | None = None
    version: str | None = None
    dev_number: int | None = None
    tag: str | None = None
    name: str | None = None


def parse_version(source: str) -> Version:
    """Read MAJOR_VERSION/MINOR_VERSION/MICRO_VERSION from ``game/version.py``.

    Regex parsing instead of an import keeps this script free of the
    application's dependencies.
    """
    values: dict[str, int] = {}
    for field in ("MAJOR", "MINOR", "MICRO"):
        match = re.search(
            rf"^{field}_VERSION\s*=\s*(\d+)\s*$", source, flags=re.MULTILINE
        )
        if match is None:
            raise DevPrereleaseError(
                f"could not parse {field}_VERSION from the version source; "
                "check game/version.py"
            )
        values[field] = int(match.group(1))
    return Version(values["MAJOR"], values["MINOR"], values["MICRO"])


def sort_releases(releases: Sequence[Release]) -> list[Release]:
    """Order releases by publication chronology, newest ``published_at`` first.

    The releases API orders entries by creation date, and a release created
    early but published late (or merged from a later page) breaks any
    "newest first" assumption, so the baseline, full-release baseline and dev
    numbering must all work from this order. The sort is stable: releases
    without a ``published_at`` (drafts) sort last, and equal timestamps keep
    the API's order, which its page merge makes deterministic.
    """
    return sorted(
        releases, key=lambda release: release.published_at or "", reverse=True
    )


def select_ancestry_baseline(
    releases: Sequence[Release],
    head_sha: str,
    peel: Callable[[str], str | None],
    commit_is_ancestor: Callable[[str, str], bool],
) -> Baseline | None:
    """The newest published release whose tag commit is an ancestor of ``head_sha``.

    "Newest" follows publication chronology, so ``releases`` must already be
    ordered by :func:`sort_releases`. Drafts never act as a baseline, and
    releases whose tag cannot be resolved to a commit locally (e.g. the tag
    was deleted) are ignored. Releases from branches outside the run commit's
    history fail the ancestry check and are therefore skipped.
    """
    for release in releases:
        if release.draft:
            continue
        tag_sha = peel(release.tag_name)
        if tag_sha is None:
            continue
        if commit_is_ancestor(tag_sha, head_sha):
            return Baseline(release=release, tag_sha=tag_sha)
    return None


def select_full_baseline(releases: Sequence[Release]) -> Release | None:
    """The latest published full release: not a draft, not a prerelease, strict vX.Y.Z tag.

    "Latest" is by ``published_at``, so ``releases`` must already be ordered
    by :func:`sort_releases`.
    """
    for release in releases:
        if release.draft or release.prerelease:
            continue
        if FULL_VERSION_TAG_RE.match(release.tag_name):
            return release
    return None


def full_version_of(release: Release) -> Version:
    match = FULL_VERSION_TAG_RE.match(release.tag_name)
    if match is None:
        raise DevPrereleaseError(
            f"release {release.tag_name} is not a strict v<major>.<minor>.<micro> tag"
        )
    return Version(int(match.group(1)), int(match.group(2)), int(match.group(3)))


def next_dev_number(
    releases: Sequence[Release], full_baseline: Release, version: Version
) -> int:
    """One greater than the highest published ``v<version>-dev<N>`` since the full release.

    "Since" means published after the full release in publication chronology,
    so ``releases`` must already be ordered by :func:`sort_releases`.
    Prereleases of other versions, or older than the full baseline, don't
    count, so numbering restarts at 1 for each new embedded version.
    """
    published = [release for release in releases if not release.draft]
    try:
        full_index = published.index(full_baseline)
    except ValueError:
        raise DevPrereleaseError(
            "the full baseline release is not among the published releases"
        ) from None
    dev_number_re = re.compile(rf"^v{re.escape(str(version))}-dev(\d+)$")
    highest: int | None = None
    for release in published[:full_index]:
        match = dev_number_re.match(release.tag_name)
        if match is not None:
            number = int(match.group(1))
            highest = number if highest is None else max(highest, number)
    return 1 if highest is None else highest + 1


def find_tag_conflict(
    tag: str, releases: Sequence[Release], git_tags: Sequence[str]
) -> str | None:
    """A human-readable description of what already uses ``tag``, or None."""
    for release in releases:
        if release.tag_name == tag:
            kind = "draft release" if release.draft else "published release"
            return f"a {kind} already uses tag {tag}"
    if tag in set(git_tags):
        return f"git tag {tag} already exists in the repository"
    return None


def decide(
    releases: Sequence[Release],
    git_tags: Sequence[str],
    head_sha: str,
    version: Version,
    peel: Callable[[str], str | None],
    commit_is_ancestor: Callable[[str, str], bool],
) -> Decision:
    """Decide whether the workflow should skip or publish, and with which tag.

    ``releases`` may arrive in the API's creation-date order (as merged from
    its pages); they are re-sorted by ``published_at`` here so every selection
    below works in publication chronology.
    """
    releases = sort_releases(releases)
    baseline = select_ancestry_baseline(releases, head_sha, peel, commit_is_ancestor)
    if baseline is None:
        raise DevPrereleaseError(
            f"no published release found on the history of {head_sha}; cannot "
            "determine the change baseline — publish a full release first"
        )
    if baseline.tag_sha == head_sha:
        return Decision(
            action="skip",
            reason=(
                f"no new commits since release {baseline.release.tag_name} "
                f"({baseline.tag_sha}) on this commit's history"
            ),
            baseline_tag=baseline.release.tag_name,
            baseline_sha=baseline.tag_sha,
        )
    full_baseline = select_full_baseline(releases)
    if full_baseline is None:
        raise DevPrereleaseError(
            "no published full release with a strict vX.Y.Z tag found; cannot "
            "determine the version baseline"
        )
    if version.as_tuple() <= full_version_of(full_baseline).as_tuple():
        raise DevPrereleaseError(
            f"game/version.py reports {version}, which is not newer than the "
            f"latest full release {full_baseline.tag_name}; bump "
            "MAJOR_VERSION/MINOR_VERSION/MICRO_VERSION in game/version.py on "
            "dev before weekly prereleases can continue"
        )
    number = next_dev_number(releases, full_baseline, version)
    tag = f"v{version}-dev{number}"
    conflict = find_tag_conflict(tag, releases, git_tags)
    if conflict is not None:
        raise DevPrereleaseError(
            f"candidate tag {tag} conflicts and will not be overwritten or "
            f"moved: {conflict}; inspect the existing releases and tags "
            "instead of rerunning"
        )
    return Decision(
        action="publish",
        reason=(
            f"new commits since {baseline.release.tag_name}; publishing {tag} "
            f"(latest full release {full_baseline.tag_name})"
        ),
        baseline_tag=baseline.release.tag_name,
        baseline_sha=baseline.tag_sha,
        full_baseline_tag=full_baseline.tag_name,
        version=str(version),
        dev_number=number,
        tag=tag,
        name=f"{version}-dev{number}",
    )


def validate_against_preflight(
    decision: Decision,
    head_sha: str,
    expected_tag: str,
    expected_baseline_tag: str,
    expected_baseline_sha: str,
    expected_full_baseline_tag: str,
) -> None:
    """Fail when an intervening published release changed the preflight selection.

    The candidate tag alone is not enough: an intervening release can change
    the baseline or the full-release baseline while leaving the recomputed tag
    identical, and publishing would then misreport the change range. The one
    accepted difference is a release that already sits at the run commit —
    this prerelease was published previously (a rerun after a partial
    failure), or another release covers the same commit — which the workflow
    treats as an already-up-to-date skip.
    """
    if decision.action == "skip" and decision.baseline_sha == head_sha:
        return
    changed: list[str] = []
    if decision.action != "publish" or decision.tag != expected_tag:
        changed.append(f"candidate {expected_tag} -> {decision.tag or decision.action}")
    if decision.baseline_tag != expected_baseline_tag:
        changed.append(
            f"baseline release {expected_baseline_tag} -> {decision.baseline_tag}"
        )
    if decision.baseline_sha != expected_baseline_sha:
        changed.append(
            f"baseline commit {expected_baseline_sha} -> {decision.baseline_sha}"
        )
    if decision.full_baseline_tag != expected_full_baseline_tag:
        changed.append(
            f"full-release baseline {expected_full_baseline_tag} -> "
            f"{decision.full_baseline_tag}"
        )
    if not changed:
        return
    raise DevPrereleaseError(
        "an intervening published release changed the weekly prerelease "
        f"selection since preflight ({'; '.join(changed)}); deferring to the "
        "next scheduled run and publishing nothing"
    )


def parse_releases(payload: str) -> list[Release]:
    """Parse the JSON the workflow collected from the paginated releases API.

    Entries stay in API order here; :func:`sort_releases` imposes publication
    chronology before selection.
    """
    entries = json.loads(payload)
    if not isinstance(entries, list):
        raise DevPrereleaseError("releases JSON must be an array of release objects")
    releases: list[Release] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise DevPrereleaseError("every release entry must be an object")
        tag_name = entry.get("tag_name")
        if not isinstance(tag_name, str) or not tag_name:
            raise DevPrereleaseError("every release entry needs a non-empty tag_name")
        published_at = entry.get("published_at")
        if published_at is not None and not isinstance(published_at, str):
            raise DevPrereleaseError(
                f"release {tag_name} has a non-string published_at; check the "
                "collected releases JSON"
            )
        releases.append(
            Release(
                tag_name=tag_name,
                draft=bool(entry.get("draft", False)),
                prerelease=bool(entry.get("prerelease", False)),
                published_at=published_at,
            )
        )
    return releases


def parse_git_tags(payload: str) -> list[str]:
    """Parse the newline-separated tag names collected from ``git tag --list``."""
    return [line.strip() for line in payload.splitlines() if line.strip()]


def peel_tag(tag_name: str, cwd: str | None = None) -> str | None:
    """The commit a tag points at (annotated tags are peeled); None if unresolvable."""
    result = subprocess.run(
        ["git", "rev-parse", "--verify", f"{tag_name}^{{commit}}"],
        capture_output=True,
        text=True,
        cwd=cwd,
        check=False,
    )
    if result.returncode != 0:
        return None
    commit = result.stdout.strip()
    return commit or None


def git_commit_is_ancestor(
    candidate_sha: str, head_sha: str, cwd: str | None = None
) -> bool:
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", candidate_sha, head_sha],
        capture_output=True,
        text=True,
        cwd=cwd,
        check=False,
    )
    if result.returncode == 0:
        return True
    if result.returncode == 1:
        return False
    raise DevPrereleaseError(
        f"git merge-base --is-ancestor failed: {result.stderr.strip()}"
    )


def assert_remote_tag_absent(tag: str, remote: str, cwd: str | None = None) -> None:
    """Fail closed unless ``refs/tags/<tag>`` is absent on ``remote``.

    Publishing a draft adopts a tag that already exists instead of creating
    one from the draft's commitish — ``target_commitish`` is documented as
    unused when the tag exists — so a tag that appeared on the remote after
    the preflight would point the release elsewhere while its metadata still
    reports the run commit. Drafts themselves never create tags, so absence
    is the expected healthy state. ``git ls-remote --exit-code`` exits 0 when
    a matching ref exists and 2 when nothing matched; any other status means
    the remote state is unknown, which fails with its own message rather
    than being mistaken for either outcome.
    """
    result = subprocess.run(
        ["git", "ls-remote", "--exit-code", remote, f"refs/tags/{tag}"],
        capture_output=True,
        text=True,
        cwd=cwd,
        check=False,
    )
    if result.returncode == 2:
        return
    if result.returncode == 0:
        match = (result.stdout.strip().splitlines() or [f"refs/tags/{tag}"])[0]
        seen = match.replace("\t", " ")
        raise DevPrereleaseError(
            f"git tag {tag} already exists on {remote} ({seen}); it appeared "
            "after the draft was created and publishing the draft would adopt "
            "that tag instead of creating one at the run commit — resolve the "
            "conflicting tag and the draft manually, nothing was published"
        )
    raise DevPrereleaseError(
        f"could not check refs/tags/{tag} on {remote}: git ls-remote exited "
        f"{result.returncode} ({result.stderr.strip()}); the remote tag state "
        "is unknown, so the draft is left in place rather than published"
    )


def add_decision_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--head-sha", required=True, help="the commit the workflow checked out"
    )
    parser.add_argument(
        "--version-file", default="game/version.py", help="path to game/version.py"
    )
    parser.add_argument(
        "--releases",
        default="releases.json",
        help="GitHub releases JSON as merged from the API's pages (drafts included)",
    )
    parser.add_argument(
        "--git-tags", default="git_tags.txt", help="newline-separated git tag names"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Decide whether the weekly dev prerelease should skip or publish."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    decide_parser = subparsers.add_parser(
        "decide", help="print the skip/publish decision as JSON"
    )
    add_decision_arguments(decide_parser)
    recheck_parser = subparsers.add_parser(
        "recheck",
        help="re-run the selection before publishing and compare it to preflight",
    )
    add_decision_arguments(recheck_parser)
    recheck_parser.add_argument(
        "--expected-tag", required=True, help="the candidate tag preflight proposed"
    )
    recheck_parser.add_argument(
        "--expected-baseline-tag",
        required=True,
        help="the baseline release tag preflight found",
    )
    recheck_parser.add_argument(
        "--expected-baseline-sha",
        required=True,
        help="the baseline tag commit preflight resolved",
    )
    recheck_parser.add_argument(
        "--expected-full-baseline-tag",
        required=True,
        help="the full-release baseline tag preflight found",
    )
    tag_absent_parser = subparsers.add_parser(
        "assert-tag-absent",
        help="fail unless refs/tags/<tag> is absent on the remote",
    )
    tag_absent_parser.add_argument(
        "--tag", required=True, help="the candidate release tag that must be absent"
    )
    tag_absent_parser.add_argument(
        "--remote", default="origin", help="git remote to query (default: origin)"
    )
    return parser


def run_decide(args: argparse.Namespace) -> Decision:
    version = parse_version(Path(args.version_file).read_text(encoding="utf-8"))
    releases = parse_releases(Path(args.releases).read_text(encoding="utf-8"))
    git_tags = parse_git_tags(Path(args.git_tags).read_text(encoding="utf-8"))
    return decide(
        releases=releases,
        git_tags=git_tags,
        head_sha=args.head_sha,
        version=version,
        peel=peel_tag,
        commit_is_ancestor=git_commit_is_ancestor,
    )


def run_recheck(args: argparse.Namespace) -> Decision:
    decision = run_decide(args)
    validate_against_preflight(
        decision,
        head_sha=args.head_sha,
        expected_tag=args.expected_tag,
        expected_baseline_tag=args.expected_baseline_tag,
        expected_baseline_sha=args.expected_baseline_sha,
        expected_full_baseline_tag=args.expected_full_baseline_tag,
    )
    return decision


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "assert-tag-absent":
            assert_remote_tag_absent(tag=args.tag, remote=args.remote)
            message = (
                f"refs/tags/{args.tag} is absent on {args.remote}; the draft "
                "can be published"
            )
        elif args.command == "recheck":
            message = json.dumps(asdict(run_recheck(args)), indent=2)
        else:
            message = json.dumps(asdict(run_decide(args)), indent=2)
    except DevPrereleaseError as error:
        print(f"dev_prerelease: {error}", file=sys.stderr)
        return 1
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
