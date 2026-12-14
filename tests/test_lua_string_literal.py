"""Regression tests for lossless Lua string emission.

The mission's Overlord reporting runtime looks up player aircraft by their
exact DCS unit names (tk dr-vcrn). A generated name can contain literal
double quotes, e.g. the flight "Wild 3" whose slot is named
"Search area 32°53'13\"N 36°36'46\"E Recon|...". The former escape helper
replaced those quotes with apostrophes at emission time, so the name in the
generated dcsRetribution.ReconReporting.Flights payload no longer matched
the unit DCS actually spawned: every poll treated the flight as unoccupied
and never built the F10 menu or prompted the check-in.

These tests pin the emitted Lua literal behavior: ordinary names stay
readable, quotes and backslashes survive a real Lua round-trip, and the
Windows path normalization that escape_string_for_lua still provides for
stored names is not lost where callers relied on it.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from game.utils import escape_string_for_lua, lua_string_literal

REPO_ROOT = Path(__file__).parents[1]

WILD_3_CLIENT_NAME = (
    "Search area 32°53'13\"N 36°36'46\"E Recon|2|22|"
    "F-16CM Fighting Falcon (Block 50)| Pilot #1"
)


def test_ordinary_name_stays_plain() -> None:
    assert lua_string_literal("Wild 3") == '"Wild 3"'


def test_double_quotes_survive_escaping() -> None:
    assert (
        lua_string_literal("Search area 32°53'13\"N") == '"Search area 32°53\'13\\"N"'
    )


def test_backslash_survives_escaping() -> None:
    assert lua_string_literal("C:\\Mission\\Scripts") == '"C:\\\\Mission\\\\Scripts"'


def test_control_characters_are_escaped() -> None:
    assert lua_string_literal('a\nb\tc\rd\\e"f') == '"a\\nb\\tc\\rd\\\\e\\"f"'


def test_escape_string_for_lua_keeps_legacy_normalization() -> None:
    # Stored DCS names and zones keep the historical quote/apostrophe
    # substitution and Windows path separator behavior.
    assert escape_string_for_lua('a"b') == "a'b"
    # On POSIX os.sep is "/", so a forward slash survives; on Windows the
    # separator is normalized. Pin only the quote behavior here and check
    # the separator dynamically.
    import os

    assert escape_string_for_lua(f"a{os.sep}b") == "a/b"


@pytest.mark.skipif(
    shutil.which("lua") is None and shutil.which("luajit") is None,
    reason="no Lua interpreter available for the round-trip harness",
)
@pytest.mark.parametrize(
    "value",
    [
        "Wild 3",
        WILD_3_CLIENT_NAME,
        "quote \" and apostrophe ' and backslash \\ mixed",
        "line\nbreak\tand\ttab",
        "unicode ° ★ name",
    ],
)
def test_lua_decodes_emitted_literal_to_the_original_name(value: str) -> None:
    lua = shutil.which("lua") or shutil.which("luajit")
    assert lua is not None
    script = f"local v = {lua_string_literal(value)}\nprint(v)"
    result = subprocess.run(
        [lua, "-e", script],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    # The trailing newline belongs to print, not the decoded string.
    assert result.stdout[:-1] == value
