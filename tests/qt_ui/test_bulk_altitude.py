from __future__ import annotations

import pytest
from dcs import Point
from dcs.terrain import Caucasus

from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.utils import feet
from qt_ui.windows.mission.flight.waypoints.QFlightWaypointTab import (
    QFlightWaypointTab,
)


def _waypoint(
    waypoint_type: FlightWaypointType, alt_feet: int, alt_type: str
) -> FlightWaypoint:
    return FlightWaypoint(
        "WPT",
        waypoint_type,
        Point(0, 0, Caucasus()),
        feet(alt_feet),
        alt_type,  # type: ignore[arg-type]
    )


@pytest.mark.parametrize(
    "waypoint_type",
    [
        # SEAD target area, escort target and armed recon area fly at cruise altitude.
        FlightWaypointType.TARGET_GROUP_LOC,
        FlightWaypointType.INGRESS_SEAD,
        FlightWaypointType.NAV,
    ],
)
def test_baro_target_area_and_route_points_are_bulk_editable(
    waypoint_type: FlightWaypointType,
) -> None:
    waypoint = _waypoint(waypoint_type, 20000, "BARO")
    assert QFlightWaypointTab._is_bulk_editable(waypoint)


@pytest.mark.parametrize(
    "waypoint_type",
    [
        FlightWaypointType.TARGET_POINT,
        FlightWaypointType.TARGET_GROUP_LOC,
        FlightWaypointType.TARGET_SHIP,
    ],
)
def test_ground_targets_are_not_bulk_editable(
    waypoint_type: FlightWaypointType,
) -> None:
    waypoint = _waypoint(waypoint_type, 0, "RADIO")
    assert not QFlightWaypointTab._is_bulk_editable(waypoint)


@pytest.mark.parametrize(
    "waypoint_type",
    [
        FlightWaypointType.REFUEL,
        FlightWaypointType.RECOVERY_TANKER,
        FlightWaypointType.DIVERT,
        FlightWaypointType.BULLSEYE,
    ],
)
def test_skip_types_are_not_bulk_editable_even_at_baro(
    waypoint_type: FlightWaypointType,
) -> None:
    waypoint = _waypoint(waypoint_type, 20000, "BARO")
    assert not QFlightWaypointTab._is_bulk_editable(waypoint)
