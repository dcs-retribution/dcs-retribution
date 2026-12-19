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
AUDIO_DURATIONS = REPO_ROOT / "resources" / "plugins" / "base" / "recon_kicas_audio_durations.lua"
AUDIO_RUNTIME = REPO_ROOT / "resources" / "plugins" / "base" / "recon_kicas_audio.lua"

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
        [str(lua), str(HARNESS), str(RUNTIME), str(JSON_LIB), str(AUDIO_DURATIONS), str(AUDIO_RUNTIME)],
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

    # Submitted Site A is removed and not re-offered; the shared check-in
    # command and the never-submitted Site B report remain.
    remaining = as_seq(harness_output["phase1"]["labels_after_resubmit_poll"])
    assert remaining == ["Check in with Warden", "Report contact: SA-8"]
    assert harness_output["phase1"]["checkin_commands"] == 1


def test_radar_and_ai_reports_payload(harness_output: dict[str, Any]) -> None:
    export = harness_output["phase2"]["export"]
    reports = {report["site"]: report for report in as_seq(export["reports"])}
    assert set(reports) == {SITE_A, SITE_C, "77777777-7777-7777-7777-777777777777"}

    # Radar detection identifies Site B but the harness deliberately leaves it
    # unsubmitted; it must not appear in the exported report ledger.
    assert "Report contact: SA-8" in harness_output["phase2"]["labels"]

    # The first AI observation is unidentified; the later visual observation
    # identifies the same unit before submission.
    site_c_units = reports[SITE_C]["units"]
    assert [unit["name"] for unit in site_c_units] == ["AAA C"]
    assert site_c_units[0]["type"] == "ZSU-23-4"
    assert site_c_units[0]["alive"] is True


def test_occupancy_loss_removes_menu_and_fires_hook(
    harness_output: dict[str, Any],
) -> None:
    phase3 = harness_output["phase3"]
    assert phase3["root_removed"] is True
    assert as_seq(phase3["labels"]) == []
    # Later phases occupy further flights (Recon 2-6), so assert the flight-42
    # sequence against this flight's own callbacks.
    events = [
        callback["event"]
        for callback in harness_output["callbacks"]
        if callback["group"] == 42
    ]
    assert events == ["resumed", "report", "report", "abandoned", "resumed"]


def test_rejoin_reoffers_only_unsubmitted_sites(harness_output: dict[str, Any]) -> None:
    labels = as_seq(harness_output["phase4"]["labels"])
    assert labels == ["Check in with Warden", "Report contact: SA-8"]
    # Checking in removes the shared command; the site B report stays.
    after_checkin = as_seq(harness_output["phase4"]["labels_after_checkin"])
    assert after_checkin == ["Report contact: SA-8"]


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
    # Recon 5 checks in on early contact and later submits its own site A
    # observation, so site A is reported twice (once per flight); site B stays
    # unreported on purpose.
    report_sites = sorted(
        callback["site"]
        for callback in harness_output["callbacks"]
        if callback["event"] == "report"
    )
    assert report_sites == sorted([SITE_A, SITE_A, SITE_C, "77777777-7777-7777-7777-777777777777"])


def test_grounded_flight_gets_no_prompt_or_menu(
    harness_output: dict[str, Any],
) -> None:
    phase0 = harness_output["phase0"]
    assert phase0["messages"] == 0
    assert as_seq(phase0["labels"]) == []
    assert phase0["removals"] == 0


def test_distant_flight_does_not_receive_waypoint_prompt(harness_output: dict[str, Any]) -> None:
    phase2 = harness_output["phase2"]
    # Message #1 is the site A submission acknowledgment; an identical poll
    # while far from waypoint 2 must not add a prompt or churn the menu.
    assert phase2["messages_after_repoll"] == 1
    assert as_seq(phase2["labels_after_repoll"]) == as_seq(phase2["labels"])
    assert phase2["removals_after_repoll"] == phase2["removals_after_prompt"]
    assert phase2["checkin_commands"] == 1


def test_checkin_acks_once_for_every_player(harness_output: dict[str, Any]) -> None:
    phase4 = harness_output["phase4"]
    # One shared command for the whole flight despite two occupied players.
    assert phase4["checkin_commands"] == 1
    assert phase4["messages_after_checkin"] == phase4["messages_before_checkin"] + 1
    assert "checked in" in phase4["ack_text"]
    assert sorted(as_seq(phase4["ack_units"])) == ["Recon 1-1", "Recon 1-2"]
    # Duplicate invocation (stale menu entry, double click) does nothing.
    assert phase4["messages_after_duplicate"] == phase4["messages_after_checkin"]


def test_unchanged_polls_never_rebuild_flight_menu(
    harness_output: dict[str, Any],
) -> None:
    phase1 = harness_output["phase1"]
    assert phase1["removals_after_resubmit_poll"] == phase1["removals_after_submit"]
    phase4 = harness_output["phase4"]
    assert phase4["removals_after_unchanged_poll"] == phase4["removals_after_checkin"]


def test_reports_persist_only_for_submitted_sites(
    harness_output: dict[str, Any],
) -> None:
    reported = as_seq(harness_output["phase5"]["reported_sites"])
    assert sorted(reported) == sorted([SITE_A, SITE_C, "77777777-7777-7777-7777-777777777777"])


def test_waypoint2_prompt_uses_exact_frequency_copy_and_f10_stays_available(
    harness_output: dict[str, Any],
) -> None:
    waypoint2 = harness_output["waypoint2"]
    assert waypoint2["outside_messages"] == 0
    assert waypoint2["boundary_messages"] == 1
    assert waypoint2["boundary_text"] == (
        "Tune your radio to Warden on 251 MHz AM. To check in, select "
        "F10 → Warden Intel → Check in with Warden."
    )
    assert waypoint2["boundary_labels"] == ["Check in with Warden"]
    assert waypoint2["repeated_messages"] == 1
    assert waypoint2["checked_in_labels"] == []


def test_root_persists_after_last_report_submitted_while_occupied(
    harness_output: dict[str, Any],
) -> None:
    phase4d = harness_output["phase4d"]
    assert phase4d["root_after_contacts"] is True
    assert phase4d["root_after_checkin"] is True
    assert phase4d["root_after_submit"] is True
    assert phase4d["root_after_repoll"] is True
    # The last command disappears (menu empty) while the root itself stays.
    assert as_seq(phase4d["labels_after_submit"]) == []
    assert phase4d["removals_after_repoll"] == phase4d["removals_after_submit"]


def test_scheduler_repeats_polls_through_scheduling_path(
    harness_output: dict[str, Any],
) -> None:
    phase6 = harness_output["phase6"]
    # The poll task registers with mist's repeat interval (due one interval
    # after load) and fires once per interval: advancing three intervals runs
    # three polls and leaves the task scheduled for the next one.
    assert phase6["rep"] == 10
    assert phase6["time"] == 110
    assert phase6["poll_runs"] == 3
    assert phase6["next_due"] == 140
    assert phase6["next_rep"] == 10
    # Repeated polls never re-prompt or churn menus; occupied roots persist.
    assert phase6["messages"] == 0
    assert phase6["removals"] == 0
    assert phase6["root_63"] is True
    assert phase6["root_64"] is True
