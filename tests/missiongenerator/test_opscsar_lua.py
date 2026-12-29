"""Runs the standalone Lua tests for the Ops.CSAR plugin.

DCS runs mission scripts on Lua 5.1, so they run in lupa's Lua 5.1 runtime.
"""

from __future__ import annotations

from pathlib import Path

import pytest

lua51 = pytest.importorskip("lupa.lua51")

REPO_ROOT = Path(__file__).resolve().parents[2]
LUA_TESTS_DIR = Path(__file__).resolve().parent


@pytest.mark.parametrize(
    "lua_test",
    [
        "opscsar_abandoned_client_test.lua",
        "opscsar_dynamic_survivor_test.lua",
        "opscsar_moose_overrides_test.lua",
        "opscsar_multiclient_test.lua",
        "opscsar_pilot_identity_test.lua",
    ],
)
def test_opscsar_lua_tests_pass(lua_test: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # The Lua tests load the scripts under test relative to the repository root.
    monkeypatch.chdir(REPO_ROOT)
    lua = lua51.LuaRuntime(unpack_returned_tuples=True)
    # Some of the tests report failure with os.exit, which would end pytest itself.
    lua.execute('os.exit = function(code) error("os.exit " .. tostring(code)) end')
    # lupa raises LuaError if any check fails.
    lua.execute((LUA_TESTS_DIR / lua_test).read_text(encoding="utf-8"))
