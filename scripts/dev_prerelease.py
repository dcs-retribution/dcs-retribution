#!/usr/bin/env python3
"""Small decisions and release notes for the weekly Windows preview.

Git tags reserve numbers even when publication fails. A release is considered
already delivered only after checking its published page and expected zip.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Sequence


class DevPrereleaseError(Exception):
    """A condition requiring maintainer attention before publishing."""


@dataclass(frozen=True)
class Version:
    major: int
    minor: int
    micro: int

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}.{self.micro}"


@dataclass(frozen=True)
class Decision:
    action: str
    reason: str
    tag: str | None = None
    name: str | None = None
    version: str | None = None
    asset_name: str | None = None
    baseline_sha: str | None = None


def asset_name(tag: str) -> str:
    return f"dcs-retribution.{tag}.zip"


def parse_version(source: str) -> Version:
    """Read the product version without importing application dependencies."""
    values: dict[str, int] = {}
    for field in ("MAJOR", "MINOR", "MICRO"):
        match = re.search(
            rf"^{field}_VERSION\s*=\s*(\d+)\s*$", source, flags=re.MULTILINE
        )
        if match is None:
            raise DevPrereleaseError(
                f"could not parse {field}_VERSION from game/version.py"
            )
        values[field] = int(match.group(1))
    return Version(values["MAJOR"], values["MINOR"], values["MICRO"])


def numbered_tags(tags: Sequence[str], version: Version) -> list[tuple[int, str]]:
    pattern = re.compile(rf"^v{re.escape(str(version))}-dev(\d+)$")
    return [
        (int(match.group(1)), tag) for tag in tags if (match := pattern.fullmatch(tag))
    ]


def decide(
    version: Version,
    tags: Sequence[str],
    head_tags: Sequence[str],
    lookup_release: Callable[[str], dict | None],
    baseline_sha: str | None = None,
) -> Decision:
    """Skip only an already published, complete current-version preview at HEAD."""
    bare_tag = f"v{version}"
    if bare_tag in tags:
        raise DevPrereleaseError(
            f"git tag {bare_tag} already exists; bump game/version.py before "
            "publishing another weekly preview"
        )

    head_previews = numbered_tags(head_tags, version)
    for _, tag in head_previews:
        release = lookup_release(tag)
        if release is None:
            raise DevPrereleaseError(
                f"tag {tag} is on this commit but its release is absent or a draft; "
                "inspect and recover it manually before rerunning (do not move the tag)"
            )
        if release.get("tag_name") != tag or release.get("draft") is not False:
            raise DevPrereleaseError(
                f"release lookup for {tag} returned an invalid or draft release"
            )
        assets = release.get("assets")
        if not isinstance(assets, list) or not any(
            isinstance(asset, dict) and asset.get("name") == asset_name(tag)
            for asset in assets
        ):
            raise DevPrereleaseError(
                f"published release {tag} lacks {asset_name(tag)}; "
                "recover the asset manually before rerunning"
            )
    if head_previews:
        _, tag = max(head_previews)
        return Decision(
            action="skip",
            reason=f"published release {tag} already includes its zip",
            tag=tag,
        )

    numbered = numbered_tags(tags, version)
    number = max((n for n, _ in numbered), default=0) + 1
    tag = f"v{version}-dev{number}"
    return Decision(
        action="publish",
        reason=f"next unused preview number for {version}",
        tag=tag,
        name=f"{version}-dev{number}",
        version=str(version),
        asset_name=asset_name(tag),
        baseline_sha=baseline_sha,
    )


def top_changelog_section(source: str) -> str:
    """The first top-level heading and its contents, excluding the next version."""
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


def build_release_notes(
    changelog_source: str,
    version: Version,
    repo: str,
    baseline_sha: str,
    head_sha: str,
    run_number: str,
) -> str:
    section = top_changelog_section(changelog_source)
    lines = section.splitlines()
    if not re.search(rf"v{re.escape(str(version))}(?![\d.])", lines[0]):
        raise DevPrereleaseError(
            f"top changelog section '{lines[0]}' does not reference version {version}"
        )
    if not any(line.strip() for line in lines[1:]):
        raise DevPrereleaseError(
            f"top changelog section for version {version} is empty"
        )
    notes = f"{section}\n\n"
    if baseline_sha:
        notes += (
            "**Changes since the previous preview**: "
            f"https://github.com/{repo}/compare/{baseline_sha}...{head_sha}\n"
        )
    notes += f"**Build identifier**: {version}-{run_number}-{head_sha}-preview\n"
    return notes


def git(*args: str) -> str:
    result = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    if result.returncode:
        raise DevPrereleaseError(
            f"git {' '.join(args)} failed: {result.stderr.strip()}"
        )
    return result.stdout.strip()


def previous_preview_sha(tags: Sequence[str], version: Version, head_sha: str) -> str:
    """Use a reachable earlier preview when one exists; never infer release history."""
    for _, tag in sorted(numbered_tags(tags, version), reverse=True):
        sha = git("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}")
        result = subprocess.run(
            ["git", "merge-base", "--is-ancestor", sha, head_sha], check=False
        )
        if result.returncode == 0:
            return sha
        if result.returncode != 1:
            raise DevPrereleaseError(f"git merge-base failed for {tag}")
    return ""


def published_release(repo: str, tag: str, token: str) -> dict | None:
    """A 404 means absent or draft; all other HTTP/transport errors fail closed."""
    url = f"https://api.github.com/repos/{repo}/releases/tags/{urllib.parse.quote(tag, safe='')}"
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise DevPrereleaseError(
            f"release lookup for {tag} failed: HTTP {error.code}"
        ) from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise DevPrereleaseError(f"release lookup for {tag} failed: {error}") from error
    except (ValueError, UnicodeError) as error:
        raise DevPrereleaseError(
            f"release lookup for {tag} returned invalid JSON: {error}"
        ) from error
    if not isinstance(payload, dict):
        raise DevPrereleaseError(
            f"release lookup for {tag} returned an invalid response"
        )
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    decision = commands.add_parser("decide")
    decision.add_argument("--head-sha", required=True)
    decision.add_argument("--repo", required=True)
    notes = commands.add_parser("notes")
    notes.add_argument("--repo", required=True)
    notes.add_argument("--head-sha", required=True)
    notes.add_argument("--baseline-sha", default="")
    notes.add_argument("--run-number", required=True)
    args = parser.parse_args(argv)
    try:
        version = parse_version(Path("game/version.py").read_text(encoding="utf-8"))
        if args.command == "decide":
            tags = git("tag", "--list").splitlines()
            head_tags = git("tag", "--points-at", args.head_sha).splitlines()
            token = os.environ.get("GH_TOKEN")

            def lookup(tag: str) -> dict | None:
                if not token:
                    raise DevPrereleaseError(
                        "GH_TOKEN is required to check an existing preview"
                    )
                return published_release(args.repo, tag, token)

            result = decide(version, tags, head_tags, lookup)
            if result.action == "publish":
                result = Decision(
                    **{
                        **asdict(result),
                        "baseline_sha": previous_preview_sha(
                            tags, version, args.head_sha
                        ),
                    }
                )
            print(json.dumps(asdict(result), indent=2))
        else:
            print(
                build_release_notes(
                    Path("changelog.md").read_text(encoding="utf-8"),
                    version,
                    args.repo,
                    args.baseline_sha,
                    args.head_sha,
                    args.run_number,
                )
            )
    except (DevPrereleaseError, OSError) as error:
        print(f"dev_prerelease: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
