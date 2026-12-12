"""Regression for final reporting data in the existing mission-end state write."""

import copy
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from game.game import Game
from game.intel import IntelStore
from game.sim.missionresultsprocessor import MissionResultsProcessor
from tests.test_debriefing_recon_reports import SITE_A, make_debriefing

REPO_ROOT = Path(__file__).parents[1]
HARNESS = (
    REPO_ROOT / "tests" / "resources" / "lua" / "recon_mission_end_writer_harness.lua"
)
BASE = REPO_ROOT / "resources" / "plugins" / "base" / "dcs_retribution.lua"
REPORTING = REPO_ROOT / "resources" / "plugins" / "base" / "recon_reporting.lua"
JSON_LIB = REPO_ROOT / "resources" / "plugins" / "base" / "json.lua"
SITE = "11111111-1111-1111-1111-111111111111"


def run_mission_end_writer(
    tmp_path_factory: pytest.TempPathFactory, scenario: str = ""
) -> dict[str, Any]:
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
            scenario,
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


@pytest.fixture(scope="module")
def mission_end_state(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    return run_mission_end_writer(tmp_path_factory)


def test_disappeared_contact_survives_writer_debrief_and_intel(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    state = run_mission_end_writer(tmp_path_factory, "disappeared")
    report = state["recon_reporting"]["reports"][0]
    units = {unit["name"]: unit for unit in report["units"]}
    assert set(units) == {"SAM radar A", "SAM launcher A"}
    assert {
        unit["name"]
        for unit in state["recon_reporting"]["targeted_sorties"][0]["units"]
    } == {"SAM radar A", "SAM launcher A", "SAM unseen A"}
    assert units["SAM radar A"]["id"] == 101
    assert "alive" not in units["SAM radar A"]
    assert "health" not in units["SAM radar A"]
    report["site"] = str(SITE_A)
    report["units"] = [
        {
            **unit,
            "name": (
                "Site A radar" if unit["name"] == "SAM radar A" else "Site A launcher"
            ),
        }
        for unit in report["units"]
    ]
    # A targeted sortie separately samples the site's full end-state roster.
    # Isolate the acknowledged report here: that sortie must not retroactively
    # turn an unspotted sibling into a reported contact.
    state["recon_reporting"]["targeted_sorties"] = []
    debriefing = make_debriefing(state, include_unseen=True)
    assert {unit.unit_id for unit in debriefing.recon_site_reports()[0].units} == {
        100,
        101,
    }
    processor = MissionResultsProcessor.__new__(MissionResultsProcessor)
    processor.game = cast(Game, SimpleNamespace(intel=IntelStore(), turn=3))
    processor.commit_recon_reporting(debriefing)
    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert {unit.unit_id for unit in site.units} == {100, 101}
    radar = next(unit for unit in site.units if unit.unit_id == 100)
    assert radar.alive is None
    assert radar.health_fraction is None


def test_written_state_reaches_debrief_and_persisted_intel(
    mission_end_state: dict[str, Any],
) -> None:
    state = copy.deepcopy(mission_end_state)
    written_report = state["recon_reporting"]["reports"][0]
    assert {unit["name"] for unit in written_report["units"]} == {
        "SAM radar A",
        "SAM launcher A",
    }
    # Use the test campaign's assigned site identity; the Lua harness uses
    # its own UUID but writes the same unit names.
    written_report["site"] = str(SITE_A)
    for sortie in state["recon_reporting"]["targeted_sorties"]:
        sortie["site"] = str(SITE_A)
    unit_names = {
        "SAM radar A": "Site A radar",
        "SAM launcher A": "Site A launcher",
        "SAM unseen A": "Site A unseen",
    }
    for record in [written_report, *state["recon_reporting"]["targeted_sorties"]]:
        for unit in record["units"]:
            unit["name"] = unit_names[unit["name"]]

    processor = MissionResultsProcessor.__new__(MissionResultsProcessor)
    processor.game = cast(Game, SimpleNamespace(intel=IntelStore(), turn=3))
    debriefing = make_debriefing(state, include_unseen=True)
    assert {unit.unit_id for unit in debriefing.recon_site_reports()[0].units} == {
        100,
        101,
    }
    assert {unit.unit_id for unit in debriefing.targeted_sorties()[0].units} == {
        100,
        101,
        102,
    }
    processor.commit_recon_reporting(debriefing)
    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert {unit.unit_id for unit in site.units} == {100, 101}
    assert site.units[0].health_fraction == pytest.approx(0.31)

    # Replaying the intact writer payload must not let its full-roster sortie
    # append the unobserved sibling, either.
    processor.commit_recon_reporting(debriefing)
    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert {unit.unit_id for unit in site.units} == {100, 101}
    assert site.last_refreshed_turn == 3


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
