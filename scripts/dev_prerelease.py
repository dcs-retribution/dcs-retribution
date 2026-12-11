#!/usr/bin/env python3
"""Selection, numbering and release-notes logic for the weekly dev prerelease.

The weekly dev prerelease workflow (.github/workflows/weekly-dev-prerelease.yml)
collects the repository's GitHub releases and local git tags and asks this
script what to do:

* The newest published release on the run commit's history defines the change
  baseline (drafts and releases from branches outside that history never do).
  "Newest" means latest ``published_at``: the releases API orders by creation
  date, so the collected pages are re-sorted into publication order before
  selection. If that release already sits at the run commit, there is nothing
  new to release and the workflow skips lint, tests, build and publish.
* Otherwise the release version comes from ``game/version.py`` and must be
  newer than the latest published full release (a non-prerelease release with
  a strict ``vX.Y.Z`` tag, repository-wide). If it is not, maintainers must
  bump ``game/version.py`` on dev.
* The candidate tag is ``v<version>-dev<N>`` where N is one greater than the
  highest published ``v<version>-dev<N>`` published after that full release,
  restarting at 1 for a new embedded version. Releases are immutable: a bare
  tag or release for the current version, or anything already using the
  candidate tag, fails the run instead of being overwritten.
* One ``gh release create`` call attaches the zip before publishing. It
  stages the asset in a draft, so a failed upload can leave a draft for manual
  recovery. API errors — collecting releases, malformed data, publishing —
  fail the run; none becomes an unchanged skip.

Release notes come from the top ``#`` section of ``changelog.md``, which must
reference the embedded version and be nonempty; the workflow appends the
compare link and the ``<version>-<run_number>-<sha>-preview`` build identifier.

The core functions are pure (git access is injected) so tests drive them with
fixtures, and the CLI wires them to the local git checkout. Stdlib only, so
the workflow can run it with the runner's plain ``python3``.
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
    """What the workflow should do, with the metadata publishing needs."""

    action: str  # "publish" or "skip"
    reason: str
    tag: str | None = None
    name: str | None = None
    version: str | None = None
    dev_number: int | None = None
    asset_name: str | None = None
    baseline_tag: str | None = None
    baseline_sha: str | None = None


def asset_name(tag: str) -> str:
    """The zip asset name for a tag, matching the full-release convention
    (``dcs-retribution.<tag>.zip``, as release.yml uploads for full releases)."""
    return f"dcs-retribution.{tag}.zip"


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
    below works in publication chronology. Every failure mode raises
    :class:`DevPrereleaseError` so the workflow fails closed.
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
    bare_tag = f"v{version}"
    bare_conflict = find_tag_conflict(bare_tag, releases, git_tags)
    if bare_conflict is not None:
        raise DevPrereleaseError(
            f"{bare_conflict} but game/version.py still reports {version}; a "
            "full release for the current version already exists or is in "
            "flight, so bump MAJOR_VERSION/MINOR_VERSION/MICRO_VERSION in "
            "game/version.py on dev before weekly prereleases can continue"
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
        tag=tag,
        name=f"{version}-dev{number}",
        version=str(version),
        dev_number=number,
        asset_name=asset_name(tag),
        baseline_tag=baseline.release.tag_name,
        baseline_sha=baseline.tag_sha,
    )


def top_changelog_section(source: str) -> str:
    """The changelog's top ``#`` section: the first ``# `` heading through the next.

    ``##`` subsections belong to the section; the next ``# `` heading starts
    a new version.
    """
    lines = source.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
    if start is None:
        raise DevPrereleaseError("changelog.md has no top '# ' version section")
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("# ")),
        len(lines),
    )
    section = lines[start:end]
    while section and not section[-1].strip():
        section.pop()
    return "\n".join(section)


def validate_changelog_section(section: str, version: Version) -> None:
    """The top changelog section must reference the version and carry notes."""
    lines = section.splitlines()
    heading = lines[0]
    if not re.search(rf"v{re.escape(str(version))}(?![\d.])", heading):
        raise DevPrereleaseError(
            f"the top changelog section '{heading}' does not reference version "
            f"{version}; add a '# Retribution v{version}' section to "
            "changelog.md before weekly prereleases can publish it"
        )
    if not any(line.strip() for line in lines[1:]):
        raise DevPrereleaseError(
            f"the top changelog section for version {version} is empty; write "
            "the release notes into changelog.md's top section"
        )


def build_release_notes(
    changelog_source: str,
    version: Version,
    repo: str,
    baseline_sha: str,
    head_sha: str,
    run_number: str,
) -> str:
    """The release notes: the validated top changelog section, then the
    compare link between the two SHAs and the ``<version>-<run_number>-<sha>``
    ``-preview`` build identifier players report issues with."""
    section = top_changelog_section(changelog_source)
    validate_changelog_section(section, version)
    return (
        f"{section}\n"
        "\n"
        "**Changes since the previous release**: "
        f"https://github.com/{repo}/compare/{baseline_sha}...{head_sha}\n"
        f"**Build identifier**: {version}-{run_number}-{head_sha}-preview\n"
        "\n"
        "Report issues with the build identifier above so they can be matched "
        "to this prerelease.\n"
    )


def parse_releases(payload: str) -> list[Release]:
    """Parse the JSON the workflow collected from the paginated releases API.

    Entries stay in API order here; :func:`sort_releases` imposes publication
    chronology before selection. Malformed payloads — invalid JSON, API error
    bodies (objects instead of arrays), non-boolean draft/prerelease flags,
    published entries without a non-empty ``published_at`` — raise so the run
    fails closed instead of degrading into an empty release list or a wrongly
    classified release.
    """
    try:
        entries = json.loads(payload)
    except json.JSONDecodeError as error:
        raise DevPrereleaseError(f"releases JSON is not valid JSON: {error}") from None
    if not isinstance(entries, list):
        raise DevPrereleaseError("releases JSON must be an array of release objects")
    releases: list[Release] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise DevPrereleaseError("every release entry must be an object")
        tag_name = entry.get("tag_name")
        if not isinstance(tag_name, str) or not tag_name:
            raise DevPrereleaseError("every release entry needs a non-empty tag_name")
        draft = entry.get("draft", False)
        prerelease = entry.get("prerelease", False)
        # Truthy-coercion (bool("false") is True) would misclassify a release
        # and silently change which baseline and version gate apply, so the
        # flags must be actual JSON booleans.
        if not isinstance(draft, bool) or not isinstance(prerelease, bool):
            raise DevPrereleaseError(
                f"release {tag_name} has a non-boolean draft or prerelease flag; "
                "check the collected releases JSON"
            )
        published_at = entry.get("published_at")
        if published_at is not None and not isinstance(published_at, str):
            raise DevPrereleaseError(
                f"release {tag_name} has a non-string published_at; check the "
                "collected releases JSON"
            )
        # Only drafts lack a publish timestamp; a published record without one
        # cannot be ordered by publication chronology, so refuse it.
        if not draft and (published_at is None or not published_at):
            raise DevPrereleaseError(
                f"release {tag_name} is published but has no published_at "
                "timestamp; check the collected releases JSON"
            )
        releases.append(
            Release(
                tag_name=tag_name,
                draft=draft,
                prerelease=prerelease,
                published_at=published_at,
            )
        )
    return releases


def parse_git_tags(payload: str) -> list[str]:
    """Parse the newline-separated tag names collected from ``git tag --list``."""
    return [line.strip() for line in payload.splitlines() if line.strip()]


def peel_tag(tag_name: str, cwd: str | None = None) -> str | None:
    """The commit a tag points at (annotated tags are peeled); None if unresolvable.

    The explicit ``refs/tags/`` prefix keeps the rev-spec a tag lookup: a bare
    ``tag_name`` would also match branches and raw object names (and an API
    value starting with ``-`` could reach git as an option), so resolution only
    succeeds for an actual tag. A ``tag_name`` that cannot name a real tag
    (invalid ref characters, unknown tag) simply fails to resolve.
    """
    result = subprocess.run(
        ["git", "rev-parse", "--verify", f"refs/tags/{tag_name}^{{commit}}"],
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
    notes_parser = subparsers.add_parser(
        "notes", help="print the release notes built from changelog.md's top section"
    )
    notes_parser.add_argument(
        "--changelog", default="changelog.md", help="path to changelog.md"
    )
    notes_parser.add_argument(
        "--version-file", default="game/version.py", help="path to game/version.py"
    )
    notes_parser.add_argument(
        "--repo", required=True, help="owner/name of the GitHub repository"
    )
    notes_parser.add_argument(
        "--baseline-sha",
        required=True,
        help="the commit of the previous release on this history",
    )
    notes_parser.add_argument(
        "--head-sha", required=True, help="the commit the release is built from"
    )
    notes_parser.add_argument(
        "--run-number", required=True, help="the GitHub Actions run number"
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


def run_notes(args: argparse.Namespace) -> str:
    version = parse_version(Path(args.version_file).read_text(encoding="utf-8"))
    changelog = Path(args.changelog).read_text(encoding="utf-8")
    return build_release_notes(
        changelog_source=changelog,
        version=version,
        repo=args.repo,
        baseline_sha=args.baseline_sha,
        head_sha=args.head_sha,
        run_number=args.run_number,
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "notes":
            message = run_notes(args)
        else:
            message = json.dumps(asdict(run_decide(args)), indent=2)
    except DevPrereleaseError as error:
        print(f"dev_prerelease: {error}", file=sys.stderr)
        return 1
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
