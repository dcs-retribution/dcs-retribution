"""Runtime tests for the Recon/KICAS reporting Lua script (tk dr-vcrn).

Drives resources/plugins/base/recon_reporting.lua against a stub DCS
environment (tests/resources/lua/recon_reporting_harness.lua) covering all
three spotting rules, per-flight menus, explicit submission and dedup,
occupancy loss/rejoin, and the finalize payload. The payload is serialized by
the bundled json.lua exactly as the state writer does, then asserted here.

Skipped when no Lua interpreter is available; the stub harness asserts the
mission-flow invariants in Lua and this module asserts the payload shapes.
"""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).parents[1]
HARNESS = REPO_ROOT / "tests" / "resources" / "lua" / "recon_reporting_harness.lua"
RUNTIME = REPO_ROOT / "resources" / "plugins" / "base" / "recon_reporting.lua"
JSON_LIB = REPO_ROOT / "resources" / "plugins" / "base" / "json.lua"

SITE_A = "11111111-1111-1111-1111-111111111111"
SITE_B = "22222222-2222-2222-2222-222222222222"
SITE_C = "33333333-3333-3333-3333-333333333333"
SITE_D = "44444444-4444-4444-4444-444444444444"

pytestmark = pytest.mark.skipif(
    shutil.which("lua") is None and shutil.which("luajit") is None,
    reason="no Lua interpreter available for the stub harness",
)


def as_seq(value: Any) -> list[Any]:
    """Normalize a decoded JSON value that may be an array or an empty-table
    object (the bundled json.lua encodes empty Lua tables as {})."""
    if value is None:
        return []
    if isinstance(value, dict):
        return list(value.values())
    return list(value)


@pytest.fixture(scope="module")
def harness_output() -> dict[str, Any]:
    lua = shutil.which("lua") or shutil.which("luajit")
    result = subprocess.run(
        [str(lua), str(HARNESS), str(RUNTIME), str(JSON_LIB)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(
            "Lua harness failed:\n" f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_schedule_registered_with_10s_tick(harness_output: dict[str, Any]) -> None:
    assert harness_output["phase1"]["scheduled"] == 1


def test_visual_report_payload(harness_output: dict[str, Any]) -> None:
    export = harness_output["phase1"]["export"]
    reports = as_seq(export["reports"])
    assert len(reports) == 1
    report = reports[0]
    assert report["site"] == SITE_A
    assert report["x"] == 1000
    assert report["z"] == 2000
    assert report["flights"] == ["Recon 1"]
    units = {unit["name"]: unit for unit in report["units"]}
    assert set(units) == {"SAM radar A", "SAM launcher A"}
    # Visual rule identifies: at least one unit carries its exact type.
    types = {unit["type"] for unit in units.values()}
    assert "SA-10" in types or "SA-10 TEL" in types
    # Every unit was visually identified in this poll; do not invent an
    # unknown unit when the runtime has exact visual knowledge.
    assert types == {"SA-10", "SA-10 TEL"}
    # Health is sampled from live units only, normalized [0, 1].
    assert units["SAM radar A"]["alive"] is True
    assert units["SAM radar A"]["health"] == 1.0
    assert units["SAM launcher A"]["type"] == "SA-10 TEL"
    assert "alive" not in units["SAM launcher A"]
    assert "health" not in units["SAM launcher A"]

    # Submitted Site A is removed and not re-offered; other contacts remain.
    remaining = harness_output["phase1"]["labels_after_resubmit_poll"]
    assert all("SA-10" not in label for label in as_seq(remaining))


def test_radar_and_ai_reports_payload(harness_output: dict[str, Any]) -> None:
    export = harness_output["phase2"]["export"]
    reports = {report["site"]: report for report in as_seq(export["reports"])}
    assert set(reports) == {SITE_A, SITE_C}

    # Radar detection identifies Site B but the harness deliberately leaves it
    # unsubmitted; it must not appear in the exported report ledger.
    assert "Report contact: SA-8" in harness_output["phase2"]["labels"]

    # AI rule with type=false: the unit stays unknown, but the contact and its
    # position are real and submitted.
    site_c_units = reports[SITE_C]["units"]
    assert [unit["name"] for unit in site_c_units] == ["AAA C"]
    assert site_c_units[0]["type"] == "unknown"
    assert site_c_units[0]["alive"] is True


def test_occupancy_loss_removes_menu_and_fires_hook(
    harness_output: dict[str, Any],
) -> None:
    phase3 = harness_output["phase3"]
    assert phase3["root_removed"] is True
    assert as_seq(phase3["labels"]) == []
    events = [callback["event"] for callback in harness_output["callbacks"]]
    assert events == ["resumed", "report", "report", "abandoned", "resumed"]


def test_rejoin_reoffers_only_unsubmitted_sites(harness_output: dict[str, Any]) -> None:
    labels = harness_output["phase4"]["labels"]
    assert len(labels) == 1
    label = labels[0] if isinstance(labels, list) else next(iter(labels.values()))
    assert "SA-8" in label  # site B: never submitted, so still reportable


def test_final_payload_and_targeted_sortie(harness_output: dict[str, Any]) -> None:
    export = harness_output["phase5"]["export"]
    reports = {report["site"]: report for report in as_seq(export["reports"])}

    # Finalize re-snapshot: the launcher died after the original submission.
    units_a = {unit["name"]: unit for unit in reports[SITE_A]["units"]}
    assert units_a["SAM launcher A"]["alive"] is False
    assert "health" not in units_a["SAM launcher A"]
    assert units_a["SAM radar A"]["alive"] is True

    sorties = as_seq(export["targeted_sorties"])
    sorties_by_group = {sortie["group"]: sortie for sortie in as_seq(sorties)}
    assert set(sorties_by_group) == {
        "Recon 1",
        "Flown landed",
        "Airstart",
        "AI only air",
    }
    sortie = sorties_by_group["Recon 1"]
    assert sortie["site"] == SITE_A
    assert sortie["x"] == 1000
    assert sortie["z"] == 2000
    sortie_units = {unit["name"]: unit for unit in sortie["units"]}
    assert sortie_units["SAM launcher A"]["alive"] is False
    assert sortie_units["SAM radar A"]["alive"] is True
    # Parked AI, occupied-but-parked, and ground-loss-only groups do not prove
    # the targeted sortie executed. A takeoff or airstart plus a human slot does.
    assert (
        sorties_by_group["Flown landed"]["site"]
        == "44444444-4444-4444-4444-444444444444"
    )
    assert (
        sorties_by_group["Airstart"]["site"] == "55555555-5555-5555-5555-555555555555"
    )
    assert sorties_by_group["AI only air"]["site"] == SITE_D


def test_report_submissions_fire_callback_per_site(
    harness_output: dict[str, Any],
) -> None:
    report_sites = sorted(
        callback["site"]
        for callback in harness_output["callbacks"]
        if callback["event"] == "report"
    )
    assert report_sites == sorted([SITE_A, SITE_C])
