"""Tests for .github/scripts/release.py, which the Nightly/Beta/Release workflows run."""

import importlib.util
import io
import shutil
from pathlib import Path
from types import ModuleType

import pytest

from game.version import MAJOR_VERSION, MICRO_VERSION, MINOR_VERSION

REPO = Path(__file__).resolve().parents[1]


def _load_release_script() -> ModuleType:
    path = REPO / ".github" / "scripts" / "release.py"
    spec = importlib.util.spec_from_file_location("release_script", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = _load_release_script()

CURRENT = (MAJOR_VERSION, MINOR_VERSION, MICRO_VERSION)
TAGS = [
    "v1.4.0",
    "v1.4.1",
    "v1.5.0",
    "v1.6.0-beta.1",
    "v1.6.0-beta.2",
    "nightly",
]


def test_version_from_source_reads_game_version() -> None:
    source = (REPO / "game" / "version.py").read_text(encoding="utf-8")
    assert release.version_from_source(source) == CURRENT


def test_parse_version_accepts_tag_prefix() -> None:
    assert release.parse_version("v1.6.0") == (1, 6, 0)
    assert release.parse_version("1.10.2") == (1, 10, 2)
    with pytest.raises(release.ReleaseError):
        release.parse_version("1.6")


def test_changelog_section_of_a_past_release() -> None:
    # A fixed past release: the current version's section is empty right after the
    # Beta workflow's "Prepare for next version" PR, which must still pass CI.
    changelog = (REPO / "changelog.md").read_text(encoding="utf-8")
    section = release.changelog_section(changelog, (1, 5, 0))
    assert section.startswith("## Features/Improvements")
    assert "# Retribution v" not in section


def test_changelog_section_with_heading_suffix_and_crlf() -> None:
    changelog = (
        "# Retribution v1.4.1 (hotfix)\r\n\r\n## Fixes\r\n* A fix\r\n\r\n"
        "# Retribution v1.4.0\r\n\r\n* Older\r\n"
    )
    assert release.changelog_section(changelog, (1, 4, 1)) == "## Fixes\n* A fix\n"


def test_changelog_section_does_not_match_longer_versions() -> None:
    changelog = "# Retribution v1.6.10\n* Later\n"
    with pytest.raises(release.ReleaseError, match="no '# Retribution v1.6.1'"):
        release.changelog_section(changelog, (1, 6, 1))


def test_changelog_section_without_entries_is_an_error() -> None:
    changelog = (
        "# Retribution v1.7.0\n\n## Features/Improvements\n\n## Fixes\n\n\n"
        "# Retribution v1.6.0\n* Something\n"
    )
    with pytest.raises(release.ReleaseError, match="no entries"):
        release.changelog_section(changelog, (1, 7, 0))


def _copy_release_files(root: Path) -> None:
    for relative in ("game/version.py", "docs/conf.py", *release.ISSUE_TEMPLATES):
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / relative, target)


def test_bump_next(tmp_path: Path) -> None:
    _copy_release_files(tmp_path)
    (tmp_path / "changelog.md").write_bytes(
        b"# Retribution v1.6.0\r\n\r\n* Something\r\n"
    )

    new = release.bump_next(tmp_path)

    major, minor, _ = CURRENT
    assert new == (major, minor + 1, 0)
    source = (tmp_path / "game" / "version.py").read_text(encoding="utf-8")
    assert release.version_from_source(source) == new
    changelog = (tmp_path / "changelog.md").read_bytes().decode("utf-8")
    assert changelog == (
        f"# Retribution v{major}.{minor + 1}.0\r\n\r\n## Features/Improvements\r\n"
        "\r\n## Fixes\r\n\r\n\r\n# Retribution v1.6.0\r\n\r\n* Something\r\n"
    )
    conf = (tmp_path / "docs" / "conf.py").read_text(encoding="utf-8")
    assert f'release = "{major}.{minor + 1}.0"' in conf


@pytest.mark.parametrize("suffix", ["", " (DCS 2.9.x)"])
def test_bump_next_keeps_an_existing_changelog_section(
    tmp_path: Path, suffix: str
) -> None:
    _copy_release_files(tmp_path)
    major, minor, _ = CURRENT
    changelog = f"# Retribution v{major}.{minor + 1}.0{suffix}\n\n* Already started\n"
    (tmp_path / "changelog.md").write_text(changelog, encoding="utf-8")

    release.bump_next(tmp_path)

    assert (tmp_path / "changelog.md").read_text(encoding="utf-8") == changelog


def test_update_issue_templates(tmp_path: Path) -> None:
    _copy_release_files(tmp_path)

    release.update_issue_templates(tmp_path, (1, 6, 0))

    for relative in release.ISSUE_TEMPLATES:
        text = (tmp_path / relative).read_text(encoding="utf-8")
        assert "        - v1.6.0\n" in text
        assert "v1.5.0" not in text
        assert "- Nightly or beta build" in text


def test_update_issue_templates_without_version_option(tmp_path: Path) -> None:
    _copy_release_files(tmp_path)
    (tmp_path / release.ISSUE_TEMPLATES[0]).write_text("body: []\n", encoding="utf-8")

    with pytest.raises(release.ReleaseError, match="no version option"):
        release.update_issue_templates(tmp_path, (1, 6, 0))


def test_is_newest_release() -> None:
    assert release.is_newest_release(TAGS, (1, 6, 0))
    assert not release.is_newest_release(TAGS, (1, 4, 2))
    assert not release.is_newest_release(TAGS, (1, 5, 0))
    assert release.is_newest_release([], (1, 0, 0))


def test_open_line() -> None:
    assert release.open_line(TAGS) == (1, 6, 0)
    assert release.open_line([*TAGS, "v1.6.0"]) is None
    assert release.open_line(["v1.5.0"]) is None


def test_open_line_refuses_to_guess_between_versions() -> None:
    # A v1.5.1 hotfix in beta while v1.6.0 betas are also waiting for release.
    tags = [*TAGS, "v1.5.1-beta.1"]
    with pytest.raises(
        release.ReleaseError, match=r"several versions.*v1\.6\.0, v1\.5\.1"
    ):
        release.open_line(tags)
    with pytest.raises(release.ReleaseError, match="several versions"):
        release.latest_beta(tags, None)
    assert release.latest_beta(tags, (1, 5, 1)) == "v1.5.1-beta.1"


def test_open_line_ignores_betas_older_than_the_newest_release() -> None:
    # v1.5.1 was dropped in beta; v1.6.0 shipped and v1.7.0 is in beta.
    tags = ["v1.5.0", "v1.5.1-beta.1", "v1.6.0", "v1.7.0-beta.1"]
    assert release.open_line(tags) == (1, 7, 0)
    assert release.open_line([*tags, "v1.7.0"]) is None
    # Named explicitly, the old line can still be released.
    assert release.latest_beta(tags, (1, 5, 1)) == "v1.5.1-beta.1"


def test_next_beta_continues_the_line() -> None:
    assert release.next_beta(TAGS, (1, 6, 0)) == (3, "v1.6.0-beta.3", "v1.6.0-beta.2")


def test_first_beta_follows_the_previous_release() -> None:
    assert release.next_beta(TAGS, (1, 7, 0)) == (1, "v1.7.0-beta.1", "v1.5.0")
    assert release.next_beta(TAGS, (1, 4, 2)) == (1, "v1.4.2-beta.1", "v1.4.1")
    assert release.next_beta([], (1, 0, 0)) == (1, "v1.0.0-beta.1", "")


def test_next_beta_of_a_released_version_is_an_error() -> None:
    with pytest.raises(release.ReleaseError, match="already released"):
        release.next_beta(TAGS, (1, 5, 0))


def test_beta_numbers_sort_numerically() -> None:
    tags = ["v1.6.0-beta.9", "v1.6.0-beta.10"]
    assert release.latest_beta(tags, None) == "v1.6.0-beta.10"
    assert release.next_beta(tags, (1, 6, 0))[1] == "v1.6.0-beta.11"


def test_latest_beta() -> None:
    assert release.latest_beta(TAGS, None) == "v1.6.0-beta.2"
    assert release.latest_beta(TAGS, (1, 6, 0)) == "v1.6.0-beta.2"
    with pytest.raises(release.ReleaseError, match="no beta is newer"):
        release.latest_beta([*TAGS, "v1.6.0"], None)


def test_cli_next_beta(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("\n".join(TAGS) + "\n"))
    assert release.main(["next-beta", "1.6.0"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "number=3",
        "tag=v1.6.0-beta.3",
        "previous=v1.6.0-beta.2",
    ]


def test_cli_reports_errors(capsys: pytest.CaptureFixture[str]) -> None:
    assert release.main(["notes", "0.0.1", str(REPO / "changelog.md")]) == 1
    assert "no '# Retribution v0.0.1' section" in capsys.readouterr().err
