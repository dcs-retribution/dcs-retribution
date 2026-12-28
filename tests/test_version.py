import pytest

from game.version import build_version_string


@pytest.mark.parametrize(
    "channel,build_number,git_sha,expected",
    [
        # Running from a source checkout: no build identity files.
        (None, None, None, "1.6.0-preview"),
        # Push and pull request builds.
        ("preview", "6191", "8885507b", "1.6.0-preview (build 6191, 8885507b)"),
        ("nightly", "6250", "1a2b3c4d", "1.6.0-nightly (build 6250, 1a2b3c4d)"),
        ("beta.2", "6193", "9f8e7d6c", "1.6.0-beta.2 (build 6193, 9f8e7d6c)"),
        ("release", "6193", "9f8e7d6c", "1.6.0"),
        # Partial identity still shows whatever is known.
        ("nightly", "6250", None, "1.6.0-nightly (build 6250)"),
        (None, "6191", "8885507b", "1.6.0-preview (build 6191, 8885507b)"),
    ],
)
def test_build_version_string(
    channel: str | None,
    build_number: str | None,
    git_sha: str | None,
    expected: str,
) -> None:
    assert build_version_string("1.6.0", channel, build_number, git_sha) == expected
