"""Registered-event regression checks for the KICAS collateral Lua script."""

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parents[1]
HARNESS = REPO_ROOT / "tests" / "resources" / "lua" / "collateral_harness.lua"
RUNTIME = REPO_ROOT / "resources" / "plugins" / "base" / "collateral.lua"

pytestmark = pytest.mark.skipif(
    shutil.which("lua") is None and shutil.which("luajit") is None,
    reason="no Lua interpreter available for the stub harness",
)


def test_collateral_registered_event_capture_and_reconciliation() -> None:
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
            "Collateral Lua harness failed:\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )
    assert "COLLATERAL-HARNESS-OK" in result.stdout
