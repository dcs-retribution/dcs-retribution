"""Runtime regression tests for the bounded KICAS combat/clearance Lua script.

Drives resources/plugins/base/kicas.lua against the stub DCS environment in
 tests/resources/lua/kicas_harness.lua. DCS flight/formation acceptance remains
an in-simulator check; this harness covers state and task-envelope invariants.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parents[1]
HARNESS = REPO_ROOT / "tests" / "resources" / "lua" / "kicas_harness.lua"
RUNTIME = REPO_ROOT / "resources" / "plugins" / "base" / "kicas.lua"

pytestmark = pytest.mark.skipif(
    shutil.which("lua") is None and shutil.which("luajit") is None,
    reason="no Lua interpreter available for the stub harness",
)


def test_kicas_state_transitions_and_task_safety() -> None:
    lua = shutil.which("lua") or shutil.which("luajit")
    assert lua is not None
    result = subprocess.run(
        [str(lua), str(HARNESS), str(RUNTIME)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(
            "KICAS Lua harness failed:\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )
    assert "KICAS-HARNESS-OK" in result.stdout
