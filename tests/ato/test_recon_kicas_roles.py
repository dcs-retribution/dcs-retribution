from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest
from dcs import Point
from dcs.terrain import Caucasus, Terrain

from game.ato import FlightType
from game.ato.flightplans.flightplanbuildertypes import FlightPlanBuilderTypes
from game.ato.flightplans.searcharea import Builder as SearchAreaBuilder
from game.ato.flightplans.searcharea import SearchAreaFlightPlan, SearchAreaLayout
from game.ato.flightplans import searcharea as searcharea_module
from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.ato.flightplans.loiter import LoiterFlightPlan
from game.ato.flightplans.formation import FormationFlightPlan
from game.ato.flightplans.patrolling import PatrollingFlightPlan
from game.ato.loadouts import Loadout
from game.sidc import AirEntity
from game.theater import (
    KICAS_SEARCH_AREA_OFFSET,
    KICAS_SEARCH_AREA_SIZE,
    RECON_SEARCH_AREA_SIZE,
    SearchArea,
)
from game.utils import Distance, knots, meters, nautical_miles

if TYPE_CHECKING:
    from game.ato.flight import Flight

TERRAIN: Terrain = Caucasus()

HALF_BOX = nautical_miles(50).meters

#: Clockwise-from-northeast corners of the test box centered on the origin.
CORNER_NE = Point(HALF_BOX, HALF_BOX, TERRAIN)
CORNER_SE = Point(-HALF_BOX, HALF_BOX, TERRAIN)
CORNER_SW = Point(-HALF_BOX, -HALF_BOX, TERRAIN)
CORNER_NW = Point(HALF_BOX, -HALF_BOX, TERRAIN)


def test_flight_types_persist_by_name() -> None:
    # UI and save compatibility depend on FlightType.from_name round-tripping
    # the persisted role names.
    assert FlightType.from_name("Recon") is FlightType.RECON
    assert FlightType.from_name("KICAS") is FlightType.KICAS
    assert FlightType.RECON.from_name(FlightType.RECON.value) is FlightType.RECON


def test_recon_and_kicas_are_air_to_ground_roles() -> None:
    assert FlightType.RECON.is_air_to_ground
    assert FlightType.KICAS.is_air_to_ground
    assert not FlightType.BARCAP.is_air_to_ground


def test_recon_and_kicas_require_player_slots() -> None:
    assert FlightType.RECON.requires_client
    assert FlightType.KICAS.requires_client
    assert not FlightType.CAS.requires_client


def test_entity_types_are_registered() -> None:
    assert FlightType.RECON.entity_type is AirEntity.RECONNAISSANCE
    assert FlightType.KICAS.entity_type is AirEntity.ATTACK_STRIKE


@pytest.mark.parametrize("role", [FlightType.RECON, FlightType.KICAS])
def test_roles_plan_with_search_area_builder(role: FlightType) -> None:
    flight = SimpleNamespace(flight_type=role)
    assert (
        FlightPlanBuilderTypes.for_flight(cast("Flight", flight)) is SearchAreaBuilder
    )


def _kicas_loadout_names() -> list[str]:
    return list(Loadout.default_loadout_names_for(FlightType.KICAS))


def _recon_loadout_names() -> list[str]:
    return list(Loadout.default_loadout_names_for(FlightType.RECON))


def test_kicas_prefers_retribution_cas_then_armed_recon_bai_and_cas() -> None:
    names = _kicas_loadout_names()
    # The exact requested preset is preferred over competing payloads.
    assert names[0] == "Retribution CAS"
    # The pre-existing fallback order follows when the preset is absent.
    assert set(names[1:3]) == {"Liberation KICAS", "Retribution KICAS"}
    assert set(names[3:5]) == {
        f"Liberation {FlightType.ARMED_RECON.value}",
        f"Retribution {FlightType.ARMED_RECON.value}",
    }
    # The reused Armed Recon payload names (which include CAS names) come
    # before the direct BAI fallback.
    assert names.index("CAS") < names.index("BAI")
    assert "CAS MAVERICK F" in names


def test_recon_prefers_retribution_sead_then_falls_back_to_cas() -> None:
    names = _recon_loadout_names()
    assert names[0] == "Retribution SEAD"
    assert set(names[1:3]) == {"Liberation Recon", "Retribution Recon"}
    assert names[3:] == ["Retribution CAS", "Liberation CAS", "CAS MAVERICK F", "CAS"]


def _payload_dir() -> None:
    from dcs.payloads import PayloadDirectories

    PayloadDirectories.set_fallback(Path("resources/customized_payloads"))


def test_kicas_selects_retribution_cas_when_competing_presets_exist() -> None:
    # The A-6E defines Retribution CAS, Armed Recon, BAI and CAS presets, so
    # the exact requested preset must win over the fallback chain.
    _payload_dir()
    from dcs.planes import A6E

    loadout = Loadout.default_for_task_and_aircraft(FlightType.KICAS, A6E)
    assert loadout.name == "Retribution CAS"


def test_recon_selects_retribution_sead_when_competing_presets_exist() -> None:
    _payload_dir()
    from dcs.planes import A6E

    loadout = Loadout.default_for_task_and_aircraft(FlightType.RECON, A6E)
    assert loadout.name == "Retribution SEAD"


def test_kicas_falls_back_when_retribution_cas_preset_is_absent() -> None:
    # The B-52H has no Retribution CAS payload; the ordinary fallback order
    # (Armed Recon, then BAI) applies, landing on its Retribution BAI preset.
    _payload_dir()
    from dcs.planes import B_52H

    loadout = Loadout.default_for_task_and_aircraft(FlightType.KICAS, B_52H)
    assert loadout.name == "Retribution BAI"


def test_recon_handles_absent_presets_ordinarily() -> None:
    # The B-52H has neither Retribution SEAD nor any CAS payload; the
    # ordinary missing-preset handling returns an empty loadout.
    _payload_dir()
    from dcs.planes import B_52H

    loadout = Loadout.default_for_task_and_aircraft(FlightType.RECON, B_52H)
    assert loadout.name == "Empty"
    assert not loadout.pylons


def _search_area() -> SearchArea:
    return SearchArea(
        "Box",
        Point(0, 0, TERRAIN),
        RECON_SEARCH_AREA_SIZE,
        RECON_SEARCH_AREA_SIZE,
        MagicMock(),
        role=FlightType.RECON,
    )


def _package_waypoints(join: Point) -> SimpleNamespace:
    # ingress and refuel are only used for hold placement and the optional
    # refuel waypoint; their positions are irrelevant to the assertions.
    return SimpleNamespace(
        join=join,
        ingress=Point(0, -4 * HALF_BOX, TERRAIN),
        split=Point(0, -4 * HALF_BOX, TERRAIN),
        refuel=Point(0, -5 * HALF_BOX, TERRAIN),
    )


class _StubWaypointBuilder:
    """WaypointBuilder stand-in recording the waypoints it creates.

    ``nav_result`` stands in for the package-routing nav waypoints generated
    between the hold and join points so tests can control the approach.
    """

    nav_result: list[FlightWaypoint] = []

    def __init__(self, flight: object) -> None:
        self.flight = flight

    @property
    def get_patrol_altitude(self) -> Distance:
        return meters(25000)

    @property
    def get_combat_altitude(self) -> Distance:
        return meters(20000)

    def search_area_corner(self, position: Point, altitude: Distance) -> FlightWaypoint:
        return FlightWaypoint("SEARCH AREA", FlightWaypointType.CUSTOM, position)

    def hold(self, position: Point) -> FlightWaypoint:
        return FlightWaypoint("HOLD", FlightWaypointType.LOITER, position)

    def join(self, position: Point) -> FlightWaypoint:
        return FlightWaypoint("JOIN", FlightWaypointType.JOIN, position)

    def split(self, position: Point) -> FlightWaypoint:
        return FlightWaypoint("SPLIT", FlightWaypointType.SPLIT, position)

    def refuel(self, position: Point) -> FlightWaypoint:
        return FlightWaypoint("REFUEL", FlightWaypointType.REFUEL, position)

    def takeoff(self, control_point: object) -> FlightWaypoint:
        return FlightWaypoint(
            "TAKEOFF", FlightWaypointType.TAKEOFF, Point(0, 0, TERRAIN)
        )

    def nav_path(
        self, start: Point, end: Point, altitude: Distance
    ) -> list[FlightWaypoint]:
        return list(self.nav_result)

    def land(self, control_point: object) -> FlightWaypoint:
        return FlightWaypoint(
            "LANDING", FlightWaypointType.LANDING_POINT, Point(0, 6 * HALF_BOX, TERRAIN)
        )

    def divert(self, control_point: object) -> None:
        return None

    def bullseye(self) -> FlightWaypoint:
        return FlightWaypoint(
            "BULLSEYE", FlightWaypointType.TARGET_POINT, Point(0, 0, TERRAIN)
        )


class _StubHoldZoneGeometry:
    def __init__(self, *args: object) -> None:
        pass

    def find_best_hold_point(self) -> Point:
        return Point(0, -2 * HALF_BOX, TERRAIN)


def _flight_for(area: SearchArea, join: Point) -> SimpleNamespace:
    return SimpleNamespace(
        package=SimpleNamespace(
            target=area,
            waypoints=_package_waypoints(join),
            formation_speed=MagicMock(return_value=None),
        ),
        coalition=SimpleNamespace(
            game=SimpleNamespace(
                settings=SimpleNamespace(
                    desired_player_mission_duration=timedelta(minutes=60)
                )
            ),
            air_wing=SimpleNamespace(can_auto_plan=MagicMock(return_value=False)),
        ),
        is_helo=False,
        departure=MagicMock(),
        arrival=MagicMock(),
        divert=MagicMock(),
    )


def _layout(flight: object) -> SearchAreaLayout:
    return SearchAreaBuilder(cast("Flight", flight)).layout()


@pytest.fixture(autouse=True)
def _stub_builder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(searcharea_module, "WaypointBuilder", _StubWaypointBuilder)
    monkeypatch.setattr(searcharea_module, "HoldZoneGeometry", _StubHoldZoneGeometry)
    _StubWaypointBuilder.nav_result = []


def test_layout_routes_hold_join_and_clockwise_labeled_corners() -> None:
    area = _search_area()
    flight = _flight_for(area, join=Point(-3 * HALF_BOX, 0.5 * HALF_BOX, TERRAIN))
    layout = _layout(flight)

    assert layout.hold is not None
    assert layout.join is not None
    assert layout.patrol_start.position == CORNER_SE
    assert [w.position for w in layout.patrol_corners] == [CORNER_SW, CORNER_NW]
    assert layout.patrol_end.position == CORNER_NE
    assert layout.split is not None
    assert layout.refuel is None

    ordered = [w.position for w in layout.iter_waypoints()]
    assert ordered == [
        layout.departure.position,
        layout.hold.position,
        layout.join.position,
        CORNER_SE,
        CORNER_SW,
        CORNER_NW,
        CORNER_NE,
        layout.split.position,
        layout.arrival.position,
        layout.bullseye.position,
    ]


def test_corner_waypoints_are_labeled_by_actual_position() -> None:
    area = _search_area()
    flight = _flight_for(area, join=Point(-3 * HALF_BOX, 0.5 * HALF_BOX, TERRAIN))
    layout = _layout(flight)

    expected = [
        (CORNER_SE, "SEARCH BOX SE", "Search Box SE"),
        (CORNER_SW, "SEARCH BOX SW", "Search Box SW"),
        (CORNER_NW, "SEARCH BOX NW", "Search Box NW"),
        (CORNER_NE, "SEARCH BOX NE", "Search Box NE"),
    ]
    corners = [layout.patrol_start, *layout.patrol_corners, layout.patrol_end]
    assert len(corners) == 4
    for waypoint in corners:
        for position, name, pretty_name in expected:
            if waypoint.position == position:
                assert waypoint.name == name
                assert waypoint.pretty_name == pretty_name
                break
        else:
            raise AssertionError(f"Unexpected corner position {waypoint.position}")


def test_entry_corner_follows_final_nav_point_not_join() -> None:
    # Join sits west of the box, favoring the SE corner, but the final inbound
    # nav waypoint (the routing destination) is south of the box, favoring the
    # NW corner. The approach point, not Join, picks the entry corner.
    area = _search_area()
    _StubWaypointBuilder.nav_result = [
        FlightWaypoint(
            "NAV", FlightWaypointType.NAV, Point(0.5 * HALF_BOX, -3 * HALF_BOX, TERRAIN)
        )
    ]
    flight = _flight_for(area, join=Point(-3 * HALF_BOX, 0.5 * HALF_BOX, TERRAIN))
    layout = _layout(flight)

    assert layout.patrol_start.position == CORNER_NW
    # Clockwise from NW: NW, NE, SE, SW.
    assert [w.position for w in layout.patrol_corners] == [CORNER_NE, CORNER_SE]
    assert layout.patrol_end.position == CORNER_SW


def test_entry_corner_uses_join_when_route_has_no_nav_points() -> None:
    area = _search_area()
    _StubWaypointBuilder.nav_result = []
    flight = _flight_for(area, join=Point(-3 * HALF_BOX, 0.5 * HALF_BOX, TERRAIN))
    layout = _layout(flight)

    assert layout.patrol_start.position == CORNER_SE
    # Clockwise from SE: SE, SW, NW, NE.
    assert [w.position for w in layout.patrol_corners] == [CORNER_SW, CORNER_NW]
    assert layout.patrol_end.position == CORNER_NE


def test_entry_corner_ties_break_deterministically() -> None:
    # Join due west of the box center is equidistant from the SE and SW
    # corners; the first corner in clockwise order (SE) must win.
    area = _search_area()
    _StubWaypointBuilder.nav_result = []
    flight = _flight_for(area, join=Point(-2 * HALF_BOX, 0, TERRAIN))
    layout = _layout(flight)

    assert layout.patrol_start.position == CORNER_SE
    assert [w.position for w in layout.patrol_corners] == [CORNER_SW, CORNER_NW]
    assert layout.patrol_end.position == CORNER_NE


def test_layout_includes_refuel_when_tankers_can_be_auto_planned() -> None:
    area = _search_area()
    flight = _flight_for(area, join=Point(-3 * HALF_BOX, 0.5 * HALF_BOX, TERRAIN))
    cast(SimpleNamespace, flight.coalition).air_wing = SimpleNamespace(
        can_auto_plan=MagicMock(return_value=True)
    )
    layout = _layout(flight)

    assert layout.refuel is not None
    ordered = [w.position for w in layout.iter_waypoints()]
    split_index = ordered.index(layout.split.position)
    refuel_index = ordered.index(layout.refuel.position)
    arrival_index = ordered.index(layout.arrival.position)
    assert split_index < refuel_index < arrival_index


def test_search_area_plan_is_a_timed_loiter_formation_patrol() -> None:
    area = _search_area()
    flight = _flight_for(area, join=Point(-3 * HALF_BOX, 0.5 * HALF_BOX, TERRAIN))
    flight.unit_type = SimpleNamespace(max_speed=knots(400))
    flight.package.time_over_target = datetime(2026, 12, 12, 12, 0)
    layout = _layout(flight)

    plan = SearchAreaFlightPlan(cast("Flight", flight), layout)

    # The hold waypoint is configured by HoldPointBuilder only for loiter
    # flight plans, which own the push time and the timed orbit task.
    assert isinstance(plan, LoiterFlightPlan)
    assert isinstance(plan, FormationFlightPlan)
    assert isinstance(plan, PatrollingFlightPlan)

    assert layout.hold is not None
    assert plan.depart_time_for_waypoint(layout.hold) == plan.push_time
    assert plan.push_time < plan.join_time < plan.patrol_start_time

    assert plan.tot_for_waypoint(layout.join) == plan.join_time
    assert plan.tot_for_waypoint(layout.patrol_start) == plan.patrol_start_time
    assert plan.tot_for_waypoint(layout.split) == plan.patrol_end_time
    assert plan.depart_time_for_waypoint(layout.patrol_end) == plan.patrol_end_time
    assert plan.mission_departure_time == plan.patrol_end_time
    assert plan.mission_begin_on_station_time == plan.patrol_start_time


def test_kicas_geometry_is_smaller_and_closer_than_recon() -> None:
    assert KICAS_SEARCH_AREA_SIZE < RECON_SEARCH_AREA_SIZE
    assert KICAS_SEARCH_AREA_OFFSET < nautical_miles(120)
