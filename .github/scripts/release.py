"""Release helpers for the Nightly, Beta and Release workflows.

Standard library only, so it runs on a bare runner before any venv exists. Every
subcommand prints its result on stdout and exits non-zero with a message on stderr
when the repo isn't in the state the workflow needs.

    release.py version [FILE|-]          X.Y.Z from game/version.py (or stdin)
    release.py notes X.Y.Z [FILE|-]      the changelog section for vX.Y.Z
    release.py bump-next [--root DIR]    start the next minor version on dev
    release.py issue-templates X.Y.Z     offer vX.Y.Z in the bug report templates
    release.py open-line                 X.Y.Z of the beta line awaiting release
    release.py next-beta X.Y.Z           number/tag/previous for the next beta
    release.py latest-beta [X.Y.Z]       newest unreleased beta tag
    release.py is-newest-release X.Y.Z   "true" if X.Y.Z is newer than every release

The tag subcommands read `git tag -l` output on stdin.
"""

from __future__ import annotations

import argparse
import datetime
import io
import os
import re
import sys
from pathlib import Path

Version = tuple[int, int, int]

VERSION_FILE = Path("game/version.py")
CHANGELOG = Path("changelog.md")
DOCS_CONF = Path("docs/conf.py")
ISSUE_TEMPLATES = (
    Path(".github/ISSUE_TEMPLATE/bug-report.yml"),
    Path(".github/ISSUE_TEMPLATE/new-game-bug.yml"),
)

RELEASE_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
BETA_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)-beta\.(\d+)$")
TEMPLATE_VERSION_OPTION = re.compile(r"^(\s*-\s+)v?\d+\.\d+\.\d+\s*$")


class ReleaseError(Exception):
    pass


def format_version(version: Version) -> str:
    return ".".join(str(v) for v in version)


def parse_version(text: str) -> Version:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", text.strip())
    if match is None:
        raise ReleaseError(f"{text!r} is not a version like 1.6.0")
    major, minor, micro = (int(g) for g in match.groups())
    return major, minor, micro


def read_text(path: Path) -> str:
    # newline="" keeps CRLF/LF as checked out, so rewrites don't churn line endings.
    with path.open(encoding="utf-8", newline="") as f:
        return f.read()


def write_text(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        f.write(text)


def read_input(name: str | None, default: Path) -> str:
    if name == "-":
        return sys.stdin.read()
    return read_text(Path(name) if name else default)


def newline_of(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _version_component(source: str, name: str) -> int:
    match = re.search(rf"^{name}\s*=\s*(\d+)\s*$", source, re.MULTILINE)
    if match is None:
        raise ReleaseError(f"{name} not found in {VERSION_FILE}")
    return int(match.group(1))


def version_from_source(source: str) -> Version:
    return (
        _version_component(source, "MAJOR_VERSION"),
        _version_component(source, "MINOR_VERSION"),
        _version_component(source, "MICRO_VERSION"),
    )


def changelog_heading(version: Version) -> re.Pattern[str]:
    """Matches `# Retribution vX.Y.Z`, with or without a suffix such as `(hotfix)`."""
    return re.compile(rf"^# Retribution v{re.escape(format_version(version))}(?![\d.])")


def changelog_section(changelog: str, version: Version) -> str:
    """Returns the text under `# Retribution vX.Y.Z` up to the next h1 heading."""
    heading = changelog_heading(version)
    lines = changelog.splitlines()
    start = next((i for i, line in enumerate(lines) if heading.match(line)), None)
    if start is None:
        raise ReleaseError(
            f"changelog.md has no '# Retribution v{format_version(version)}' section"
        )
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("# ")),
        len(lines),
    )
    body = lines[start + 1 : end]
    if not any(line.strip() and not line.startswith("#") for line in body):
        raise ReleaseError(
            f"the v{format_version(version)} section of changelog.md has no entries"
        )
    return "\n".join(body).strip("\n") + "\n"


def bump_next(root: Path) -> Version:
    """Moves dev to the next minor version, as the "Preparations for vX.Y" commits did.

    Bumps MINOR_VERSION (resetting MICRO_VERSION), opens a changelog section for the
    new version and updates the Sphinx release and copyright year.
    """
    version_path = root / VERSION_FILE
    source = read_text(version_path)
    major, minor, _ = version_from_source(source)
    new = (major, minor + 1, 0)
    source = re.sub(
        r"^MINOR_VERSION\s*=\s*\d+",
        f"MINOR_VERSION = {new[1]}",
        source,
        count=1,
        flags=re.MULTILINE,
    )
    source = re.sub(
        r"^MICRO_VERSION\s*=\s*\d+",
        "MICRO_VERSION = 0",
        source,
        count=1,
        flags=re.MULTILINE,
    )
    write_text(version_path, source)

    changelog_path = root / CHANGELOG
    changelog = read_text(changelog_path)
    if not any(changelog_heading(new).match(line) for line in changelog.splitlines()):
        nl = newline_of(changelog)
        header = nl.join(
            [
                f"# Retribution v{format_version(new)}",
                "",
                "## Features/Improvements",
                "",
                "## Fixes",
                "",
                "",
                "",
            ]
        )
        write_text(changelog_path, header + changelog)

    conf_path = root / DOCS_CONF
    conf = read_text(conf_path)
    conf = re.sub(
        r'^release = ".*"',
        f'release = "{format_version(new)}"',
        conf,
        count=1,
        flags=re.MULTILINE,
    )
    year = datetime.datetime.now(datetime.timezone.utc).year
    conf = re.sub(
        r'^copyright = "\d{4},',
        f'copyright = "{year},',
        conf,
        count=1,
        flags=re.MULTILINE,
    )
    write_text(conf_path, conf)
    return new


def update_issue_templates(root: Path, version: Version) -> None:
    """Offers only vX.Y.Z as a release in the templates' "Affected versions" lists.

    Matches the project's practice of listing only the latest supported release; the
    nightly/beta option is left alone.
    """
    for relative in ISSUE_TEMPLATES:
        path = root / relative
        text = read_text(path)
        lines = text.splitlines(keepends=True)
        out: list[str] = []
        replaced = False
        for line in lines:
            match = TEMPLATE_VERSION_OPTION.match(line.rstrip("\r\n"))
            if match is None:
                out.append(line)
                continue
            if not replaced:
                ending = line[len(line.rstrip("\r\n")) :]
                out.append(f"{match.group(1)}v{format_version(version)}{ending}")
                replaced = True
        if not replaced:
            raise ReleaseError(f"no version option found in {relative}")
        write_text(path, "".join(out))


def release_versions(tags: list[str]) -> set[Version]:
    versions = set()
    for tag in tags:
        match = RELEASE_TAG.match(tag)
        if match:
            major, minor, micro = (int(g) for g in match.groups())
            versions.add((major, minor, micro))
    return versions


def is_newest_release(tags: list[str], version: Version) -> bool:
    """Whether `version` is newer than every release so far.

    False for a hotfix of an older line, which shouldn't become the Latest release
    or replace the current release in the issue templates.
    """
    return all(released < version for released in release_versions(tags))


def betas(tags: list[str]) -> dict[Version, list[int]]:
    found: dict[Version, list[int]] = {}
    for tag in tags:
        match = BETA_TAG.match(tag)
        if match:
            major, minor, micro, number = (int(g) for g in match.groups())
            found.setdefault((major, minor, micro), []).append(number)
    return found


def open_line(tags: list[str]) -> Version | None:
    """The version newer than every release that has betas, if any.

    Older unreleased betas (a hotfix for an older line, or a line that was dropped)
    are only built or released when a workflow input names them, so an abandoned
    beta can't block the blank-input default forever.

    Raises if several qualify (say v1.7.0 betas while a v1.6.1 hotfix of the current
    v1.6.0 is in beta), since picking one would be a guess.
    """
    released = release_versions(tags)
    newest = max(released, default=None)
    unreleased = sorted(
        v for v in betas(tags) if v not in released and (newest is None or v > newest)
    )
    if len(unreleased) > 1:
        names = ", ".join(f"v{format_version(v)}" for v in reversed(unreleased))
        raise ReleaseError(
            f"betas of several versions await release ({names}); "
            "say which one in the workflow's input"
        )
    return unreleased[0] if unreleased else None


def beta_tag(version: Version, number: int) -> str:
    return f"v{format_version(version)}-beta.{number}"


def next_beta(tags: list[str], version: Version) -> tuple[int, str, str]:
    """Returns (number, tag, previous tag) for the next beta of `version`.

    The previous tag is the latest beta of this version, or for a first beta the
    newest older release, so generated notes cover everything since then. It is
    empty if there is neither.
    """
    if version in release_versions(tags):
        raise ReleaseError(
            f"v{format_version(version)} is already released. For a hotfix, bump "
            "MICRO_VERSION and add a changelog section on the test branch first."
        )
    numbers = betas(tags).get(version, [])
    number = max(numbers, default=0) + 1
    if numbers:
        previous = beta_tag(version, max(numbers))
    else:
        older = [v for v in release_versions(tags) if v < version]
        previous = f"v{format_version(max(older))}" if older else ""
    return number, beta_tag(version, number), previous


def latest_beta(tags: list[str], version: Version | None) -> str:
    if version is None:
        version = open_line(tags)
        if version is None:
            raise ReleaseError(
                "no beta is newer than the latest release. Run Beta first, or name "
                "an older beta in the workflow's input"
            )
    numbers = betas(tags).get(version)
    if not numbers:
        raise ReleaseError(f"v{format_version(version)} has no betas")
    return beta_tag(version, max(numbers))


def read_tags() -> list[str]:
    return [line.strip() for line in sys.stdin.read().splitlines() if line.strip()]


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdin, sys.stdout):
        # The changelog isn't ASCII; don't depend on the runner's locale.
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Release workflow helpers.")
    commands = parser.add_subparsers(dest="command", required=True)

    cmd = commands.add_parser("version")
    cmd.add_argument("file", nargs="?")

    cmd = commands.add_parser("notes")
    cmd.add_argument("version")
    cmd.add_argument("file", nargs="?")

    cmd = commands.add_parser("bump-next")
    cmd.add_argument("--root", type=Path, default=Path("."))

    cmd = commands.add_parser("issue-templates")
    cmd.add_argument("version")
    cmd.add_argument("--root", type=Path, default=Path("."))

    commands.add_parser("open-line")

    cmd = commands.add_parser("next-beta")
    cmd.add_argument("version")

    cmd = commands.add_parser("latest-beta")
    cmd.add_argument("version", nargs="?")

    cmd = commands.add_parser("is-newest-release")
    cmd.add_argument("version")

    args = parser.parse_args(argv)
    try:
        if args.command == "version":
            source = read_input(args.file, VERSION_FILE)
            print(format_version(version_from_source(source)))
        elif args.command == "notes":
            changelog = read_input(args.file, CHANGELOG)
            sys.stdout.write(changelog_section(changelog, parse_version(args.version)))
        elif args.command == "bump-next":
            print(format_version(bump_next(args.root)))
        elif args.command == "issue-templates":
            update_issue_templates(args.root, parse_version(args.version))
        elif args.command == "open-line":
            line = open_line(read_tags())
            if line is not None:
                print(format_version(line))
        elif args.command == "next-beta":
            number, tag, previous = next_beta(read_tags(), parse_version(args.version))
            print(f"number={number}")
            print(f"tag={tag}")
            print(f"previous={previous}")
        elif args.command == "latest-beta":
            version = parse_version(args.version) if args.version else None
            print(latest_beta(read_tags(), version))
        elif args.command == "is-newest-release":
            newest = is_newest_release(read_tags(), parse_version(args.version))
            print("true" if newest else "false")
    except ReleaseError as e:
        # In Actions, ::error:: makes the message an annotation on the run.
        prefix = (
            "::error::" if os.environ.get("GITHUB_ACTIONS") == "true" else "error: "
        )
        print(f"{prefix}{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
