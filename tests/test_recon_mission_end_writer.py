"""Regression for final reporting data in the existing mission-end state write."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).parents[1]
HARNESS = (
    REPO_ROOT / "tests" / "resources" / "lua" / "recon_mission_end_writer_harness.lua"
)
BASE = REPO_ROOT / "resources" / "plugins" / "base" / "dcs_retribution.lua"
REPORTING = REPO_ROOT / "resources" / "plugins" / "base" / "recon_reporting.lua"
JSON_LIB = REPO_ROOT / "resources" / "plugins" / "base" / "json.lua"
SITE = "11111111-1111-1111-1111-111111111111"


@pytest.fixture(scope="module")
def mission_end_state(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    lua = shutil.which("lua") or shutil.which("luajit")
    if lua is None:
        pytest.skip("no Lua interpreter available for the base writer harness")
    output_dir = tmp_path_factory.mktemp("mission-end-state")
    result = subprocess.run(
        [
            str(lua),
            str(HARNESS),
            str(BASE),
            str(REPORTING),
            str(JSON_LIB),
            str(output_dir),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert (
        result.returncode == 0
    ), f"Lua harness failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
    written_state = json.loads((output_dir / "state.json").read_text(encoding="utf-8"))
    observed_state = json.loads(result.stdout.strip().splitlines()[-1])
    assert written_state == observed_state
    return written_state


def test_actual_mission_end_write_contains_final_report_and_executed_sortie(
    mission_end_state: dict[str, Any],
) -> None:
    assert mission_end_state["mission_ended"] is True
    reporting = mission_end_state["recon_reporting"]
    reports = reporting["reports"]
    assert len(reports) == 1
    report = reports[0]
    assert report["site"] == SITE
    report_units = {unit["name"]: unit for unit in report["units"]}
    assert report_units["SAM radar A"]["alive"] is True
    assert report_units["SAM radar A"]["health"] == pytest.approx(0.31)
    assert report_units["SAM launcher A"]["alive"] is False
    assert "health" not in report_units["SAM launcher A"]

    sorties = reporting["targeted_sorties"]
    assert len(sorties) == 1
    sortie = sorties[0]
    assert sortie["group"] == "Recon 1"
    assert sortie["site"] == SITE
    assert sortie["x"] == 1000
    assert sortie["z"] == 1000
    sortie_units = {unit["name"]: unit for unit in sortie["units"]}
    assert sortie_units["SAM radar A"]["health"] == pytest.approx(0.31)
    assert sortie_units["SAM launcher A"]["alive"] is False
