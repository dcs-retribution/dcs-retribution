from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast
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
    package_support_types,
)
from game.utils import Distance, knots, meters, nautical_miles

if TYPE_CHECKING:
    from game.ato.flight import Flight
    from game.ato.package import Package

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
    assert layout.split is not None
    split_time = plan.tot_for_waypoint(layout.split)
    assert split_time == plan.patrol_end_time + plan.travel_time_between_waypoints(
        layout.patrol_end, layout.split
    )
    assert split_time > plan.patrol_end_time
    assert plan.depart_time_for_waypoint(layout.patrol_end) == plan.patrol_end_time
    assert plan.mission_departure_time == split_time
    assert plan.mission_begin_on_station_time == plan.patrol_start_time


def test_push_time_accounts_for_nav_detours() -> None:
    # A nav dogleg between the hold and the join point takes longer than the
    # direct hold-to-join distance; the hold must release early enough to fly
    # the emitted legs.
    area = _search_area()
    _StubWaypointBuilder.nav_result = [
        FlightWaypoint(
            "NAV",
            FlightWaypointType.NAV,
            Point(3 * HALF_BOX, -3 * HALF_BOX, TERRAIN),
        )
    ]
    flight = _flight_for(area, join=Point(-3 * HALF_BOX, 0.5 * HALF_BOX, TERRAIN))
    flight.unit_type = SimpleNamespace(max_speed=knots(400))
    flight.package.time_over_target = datetime(2026, 12, 12, 12, 0)
    layout = _layout(flight)
    assert layout.hold is not None
    plan = SearchAreaFlightPlan(cast("Flight", flight), layout)

    expected = plan.join_time
    outbound = False
    for previous, waypoint in plan.edges(until=layout.join):
        if previous == layout.hold:
            outbound = True
        if outbound:
            expected -= plan.travel_time_between_waypoints(previous, waypoint)
    assert plan.push_time == expected
    assert plan.push_time < plan.join_time - plan.travel_time_between_waypoints(
        layout.hold, layout.join
    )


def test_kicas_geometry_is_smaller_and_closer_than_recon() -> None:
    assert KICAS_SEARCH_AREA_SIZE < RECON_SEARCH_AREA_SIZE
    assert KICAS_SEARCH_AREA_OFFSET < nautical_miles(120)


class _MigratorWaypointBuilder:
    def __init__(self, flight: object, targets: object = None) -> None:
        pass

    def join(self, position: Point) -> FlightWaypoint:
        return FlightWaypoint("JOIN", FlightWaypointType.JOIN, position)

    def split(self, position: Point) -> FlightWaypoint:
        return FlightWaypoint("SPLIT", FlightWaypointType.SPLIT, position)

    def refuel(self, position: Point) -> FlightWaypoint:
        return FlightWaypoint("REFUEL", FlightWaypointType.REFUEL, position)


def _legacy_layout(
    monkeypatch: pytest.MonkeyPatch, with_waypoints: bool
) -> tuple[SearchAreaLayout, SimpleNamespace]:
    """A layout shaped like one restored from a pre-formation save.

    The formation fields are absent from the instance entirely, as unpickling
    an old save produces, rather than merely unset.
    """
    from game.migrator import Migrator

    monkeypatch.setattr("game.migrator.WaypointBuilder", _MigratorWaypointBuilder)

    area = _search_area()
    join = Point(-3 * HALF_BOX, 0.5 * HALF_BOX, TERRAIN)
    flight = _flight_for(area, join=join)
    flight.flight_type = FlightType.RECON
    layout = SearchAreaBuilder(cast("Flight", flight)).layout()
    flight.flight_plan = SimpleNamespace(layout=layout)
    del layout.hold
    del layout.join
    del layout.split
    del layout.refuel
    if not with_waypoints:
        flight.package.waypoints = None
    return layout, flight


@pytest.mark.parametrize("with_waypoints", [True, False])
def test_migrator_backfills_legacy_search_area_layouts(
    monkeypatch: pytest.MonkeyPatch, with_waypoints: bool
) -> None:
    # Old saves hold search-area layouts without the formation fields; the
    # migrator must backfill them without touching the missing join attribute
    # first and without leaving the plan unable to iterate its waypoints.
    from game.migrator import Migrator

    layout, flight = _legacy_layout(monkeypatch, with_waypoints)

    migrator = Migrator.__new__(Migrator)
    migrator._update_flight_plan(cast("Flight", flight))  # noqa: SLF001

    # The formation fields are not Optional in the type annotations, but
    # restored legacy layouts genuinely may not have usable values.
    join = cast("Any", layout.join)
    split = cast("Any", layout.split)
    refuel = cast("Any", layout.refuel)
    if with_waypoints:
        assert join is not None
        assert split is not None
        assert refuel is None  # Test air wing cannot auto-plan tankers.
    else:
        assert join is None
        assert split is None
        assert refuel is None
    assert layout.hold is None
    # The restored plan must still enumerate its waypoints and expose the
    # formation timing used by escort integration.
    assert len(list(layout.iter_waypoints())) > 0
    # Even the degraded no-waypoints state must survive scheduling: the
    # flight imposes no formation-speed constraint on its package and its
    # own legs remain measurable.
    from game.ato.flight import Flight
    from game.ato.flightplans.searcharea import SearchAreaFlightPlan
    from game.ato.package import Package
    from game.db import Database

    flight.unit_type = SimpleNamespace(max_speed=knots(400))
    flight.flight_plan = SearchAreaFlightPlan(cast("Flight", flight), layout)
    area = flight.package.target
    real_package = Package(area, Database[Flight]())
    real_package.flights = [cast("Flight", flight)]
    flight.package = real_package
    plan = flight.flight_plan
    assert plan.travel_time_between_waypoints(
        layout.patrol_start, layout.patrol_corners[0]
    ) > timedelta(0)
    if with_waypoints:
        assert real_package.formation_speed(False) is not None
    else:
        assert real_package.formation_speed(False) is None


def test_package_support_types_gate_on_the_area_primary() -> None:
    area = _search_area()
    primary = SimpleNamespace(flight_type=FlightType.RECON)
    escort = SimpleNamespace(flight_type=FlightType.ESCORT)
    package: Any = SimpleNamespace(target=area, flights=[])

    # Only the matching area role can start the package: no primary, no
    # support choices.
    assert package_support_types(package) == ()

    package.flights = [primary]
    assert package_support_types(package) == (FlightType.ESCORT, FlightType.SEAD_SWEEP)

    # Deleting the primary leaves only the escort; support roles must lock
    # again until the area role returns.
    package.flights = [escort]
    assert package_support_types(package) == ()

    kicas_area = SearchArea(
        "Box",
        Point(0, 0, TERRAIN),
        KICAS_SEARCH_AREA_SIZE,
        KICAS_SEARCH_AREA_SIZE,
        MagicMock(),
        role=FlightType.KICAS,
    )
    package.target = kicas_area
    package.flights = [SimpleNamespace(flight_type=FlightType.KICAS)]
    assert package_support_types(package) == (
        FlightType.ESCORT,
        FlightType.SEAD,
        FlightType.SEAD_SWEEP,
        FlightType.SEAD_ESCORT,
    )

    # Non-search-area packages never get search-area support choices.
    package.target = SimpleNamespace()
    assert package_support_types(package) == ()
