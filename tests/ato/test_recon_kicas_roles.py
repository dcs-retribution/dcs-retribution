from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest
from dcs import Point
from dcs.terrain import Caucasus, Terrain

from game.ato import FlightType
from game.ato.flightplans.flightplanbuildertypes import FlightPlanBuilderTypes
from game.ato.flightplans.searcharea import Builder as SearchAreaBuilder
from game.ato.flightplans.searcharea import SearchAreaLayout
from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.ato.flightplans import searcharea as searcharea_module
from game.ato.loadouts import Loadout
from game.sidc import AirEntity
from game.theater import (
    KICAS_SEARCH_AREA_OFFSET,
    KICAS_SEARCH_AREA_SIZE,
    RECON_SEARCH_AREA_SIZE,
    SearchArea,
)
from game.utils import Distance, meters, nautical_miles

if TYPE_CHECKING:
    from game.ato.flight import Flight

TERRAIN: Terrain = Caucasus()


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


def test_kicas_falls_back_to_armed_recon_then_bai_and_cas() -> None:
    names = _kicas_loadout_names()
    assert set(names[:2]) == {"Liberation KICAS", "Retribution KICAS"}
    assert set(names[2:4]) == {
        f"Liberation {FlightType.ARMED_RECON.value}",
        f"Retribution {FlightType.ARMED_RECON.value}",
    }
    # The reused Armed Recon payload names (which include CAS names) come
    # before the direct BAI fallback.
    assert names.index("CAS") < names.index("BAI")
    assert "CAS MAVERICK F" in names


def test_recon_falls_back_to_cas() -> None:
    names = _recon_loadout_names()
    assert set(names[:2]) == {"Liberation Recon", "Retribution Recon"}
    assert names[2:] == ["Retribution CAS", "Liberation CAS", "CAS MAVERICK F", "CAS"]


def _search_area() -> SearchArea:
    return SearchArea(
        "Box",
        Point(0, 0, TERRAIN),
        RECON_SEARCH_AREA_SIZE,
        RECON_SEARCH_AREA_SIZE,
        MagicMock(),
        role=FlightType.RECON,
    )


class _StubWaypointBuilder:
    """WaypointBuilder stand-in recording the corner waypoints it creates."""

    def __init__(self, flight: object) -> None:
        self.flight = flight

    @property
    def get_patrol_altitude(self) -> Distance:
        return meters(25000)

    def search_area_corner(self, position: Point, altitude: Distance) -> FlightWaypoint:
        return FlightWaypoint("SEARCH AREA", FlightWaypointType.CUSTOM, position)

    def takeoff(self, control_point: object) -> FlightWaypoint:
        return FlightWaypoint(
            "TAKEOFF", FlightWaypointType.TAKEOFF, Point(0, 0, TERRAIN)
        )

    def nav_path(
        self, start: Point, end: Point, altitude: Distance
    ) -> list[FlightWaypoint]:
        return []

    def land(self, control_point: object) -> FlightWaypoint:
        return FlightWaypoint(
            "LANDING", FlightWaypointType.LANDING_POINT, Point(0, 0, TERRAIN)
        )

    def divert(self, control_point: object) -> None:
        return None

    def bullseye(self) -> FlightWaypoint:
        return FlightWaypoint(
            "BULLSEYE", FlightWaypointType.TARGET_POINT, Point(0, 0, TERRAIN)
        )


def test_layout_routes_the_perimeter_in_corner_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The planning display reads the flight plan's waypoints in order; the box
    # must be flown corner-to-corner around the perimeter of the target.
    area = _search_area()
    corners = area.corners()
    monkeypatch.setattr(searcharea_module, "WaypointBuilder", _StubWaypointBuilder)
    flight = SimpleNamespace(
        package=SimpleNamespace(target=area),
        coalition=SimpleNamespace(game=SimpleNamespace(settings=MagicMock())),
        departure=MagicMock(),
        arrival=MagicMock(),
        divert=MagicMock(),
    )
    layout: SearchAreaLayout = SearchAreaBuilder(cast("Flight", flight)).layout()

    assert layout.patrol_start.position == corners[0]
    assert [w.position for w in layout.patrol_corners] == corners[1:-1]
    assert layout.patrol_end.position == corners[-1]

    ordered = [w.position for w in layout.iter_waypoints()]
    assert ordered == [
        layout.departure.position,
        corners[0],
        corners[1],
        corners[2],
        corners[3],
        layout.arrival.position,
        layout.bullseye.position,
    ]


def test_kicas_geometry_is_smaller_and_closer_than_recon() -> None:
    assert KICAS_SEARCH_AREA_SIZE < RECON_SEARCH_AREA_SIZE
    assert KICAS_SEARCH_AREA_OFFSET < nautical_miles(120)
