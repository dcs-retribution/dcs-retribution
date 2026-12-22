"""The F-14B(U) cartridge, against ED's own descriptor (``F14/DTC``)."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, Optional

import pytest
from dcs.mapping import Point
from dcs.terrain import Caucasus

from game.ato.dtcoptions import DtcOptions
from game.ato.flighttype import FlightType
from game.ato.flightwaypointtype import FlightWaypointType
from game.missiongenerator.dtc.tomcat import (
    MAX_ADDITIONAL_POINTS,
    build_tomcat_cartridge,
)

TERRAIN = Caucasus()


def _waypoint(kind: FlightWaypointType, x: float, y: float) -> Any:
    return SimpleNamespace(waypoint_type=kind, position=Point(x, y, TERRAIN))


def _flight(
    callsign: str,
    flight_type: FlightType,
    waypoints: list[Any],
    package: Any,
    options: Optional[DtcOptions] = None,
) -> Any:
    return SimpleNamespace(
        callsign=callsign,
        flight_type=flight_type,
        waypoints=waypoints,
        route=waypoints,
        package=package,
        friendly=SimpleNamespace(is_blue=True),
        divert=SimpleNamespace(airfield_name="Batumi"),
        dtc_options=options or DtcOptions(),
        patrol_speed=None,
    )


def _sam(name: str, reach: float) -> Any:
    return SimpleNamespace(
        name=name,
        category="aa",
        max_threat_range=lambda: SimpleNamespace(meters=reach),
        position=Point(100000, 100000, TERRAIN),
        groups=[],
    )


def _build(
    monkeypatch: pytest.MonkeyPatch,
    options: Optional[DtcOptions] = None,
    flight_type: FlightType = FlightType.STRIKE,
    sams: Optional[list[Any]] = None,
    extra_route: int = 0,
) -> Any:
    package = SimpleNamespace(
        target=SimpleNamespace(name="Kutaisi", position=Point(5, 5, TERRAIN))
    )
    waypoints = [
        _waypoint(FlightWaypointType.TAKEOFF, 0, 0),
        *[_waypoint(FlightWaypointType.NAV, i, 0) for i in range(extra_route)],
        _waypoint(FlightWaypointType.LANDING_POINT, 0, 0),
        _waypoint(FlightWaypointType.DIVERT, 9000, 9000),
        _waypoint(FlightWaypointType.BULLSEYE, 7000, 7000),
    ]
    flight = _flight("Camelot 1", flight_type, waypoints, package, options)
    wing = _flight("Dodge 2", FlightType.ESCORT, [], package)
    stranger = _flight("Uzi 3", FlightType.ESCORT, [], object())
    tankers = [
        _flight(
            f"Arco {n}",
            FlightType.REFUELING,
            [
                _waypoint(FlightWaypointType.PATROL_TRACK, n * 1000, 0),
                _waypoint(FlightWaypointType.PATROL, n * 1000, 40000),
            ],
            object(),
        )
        for n in (1, 2)
    ]
    monkeypatch.setattr(
        "game.missiongenerator.dtc.common.flot_segments",
        lambda g: [("Front", [(0.0, 0.0), (10000.0, 0.0)])],
    )
    red = SimpleNamespace(
        captured=SimpleNamespace(is_red=True),
        ground_objects=(
            sams
            if sams is not None
            else [_sam("SA-3 Site", 25000.0), _sam("SA-10 Site", 90000.0)]
        ),
    )
    game: Any = SimpleNamespace(
        theater=SimpleNamespace(terrain=TERRAIN, controlpoints=[red])
    )
    mission_data: Any = SimpleNamespace(flights=[flight, wing, stranger, *tankers])
    cartridge = build_tomcat_cartridge(flight, mission_data, game, "Test")
    return json.loads(cartridge.to_json())["data"]


def _names(data: Any) -> list[str]:
    return [point["name"] for point in data["NAV"][0]["additional_points"]]


def test_plan_one_carries_the_picture_and_no_waypoints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = _build(monkeypatch)
    plan = data["NAV"][0]
    assert len(data["NAV"]) == 12
    assert plan["waypoints"] == [] and plan["name"] == ""
    # The hostile area is the longest-range site; the other keeps its plain name.
    assert _names(data) == ["BATUMIXD", "BULLSXB", "ARCO1", "ARCO2", "SA10XHA", "SA3"]
    # The front line is open; the jet closes a tanker box, so it has four corners.
    assert [(len(line["points"]), line["closed"]) for line in plan["lines"]] == [
        (2, False),
        (4, True),
        (4, True),
    ]
    point = plan["additional_points"][0]
    assert 40 < point["lat"] < 48 and 30 < point["lon"] < 48


def test_a_cap_marks_what_it_defends(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "KUTAIXDP" in _names(_build(monkeypatch, flight_type=FlightType.BARCAP))


def test_send_to_list_is_the_packages_other_flights(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _build(monkeypatch)["TIS"]["send_to_callsigns"] == ["DODGE2"]


def test_every_section_is_written_with_everything_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``setData`` indexes all four; the editor's import died on a missing one."""
    options = DtcOptions(
        comms=False,
        nav_aids=False,
        flot_and_zones=False,
        friendly_orbits=False,
        threat_rings=False,
    )
    data = _build(monkeypatch, options)
    assert data["NAV"][0] == data["NAV"][1]
    assert data["TIS"]["send_to_callsigns"] == []
    assert set(data["CMDS"]["CMDSProgramSettings"]) == {
        f"PROG_{n}" for n in range(1, 9)
    }
    stations = data["JDAM"]["stations"]
    assert [len(station["targets"]) for station in stations] == [8, 8, 8, 8]
    assert not any(t["active"] for s in stations for t in s["targets"])


def test_points_stay_inside_the_plan_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    sams = [_sam("SA-3 Site", 25000.0) for _ in range(40)]
    names = _names(_build(monkeypatch, sams=sams))
    assert len(names) == len(set(names)) == MAX_ADDITIONAL_POINTS
    assert max(map(len, names)) <= 8
    # 26 route points and 12 line points leave 12 of the plan's 50.
    assert len(_names(_build(monkeypatch, sams=sams, extra_route=22))) == 12
