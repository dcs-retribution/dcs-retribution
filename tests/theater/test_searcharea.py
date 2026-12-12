import pickle
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from dcs import Point
from dcs.mapping import LatLng
from dcs.terrain import Caucasus, Terrain

from game.ato import FlightType
from game.ato.flight import Flight
from game.ato.package import Package
from game.db import Database
from game.theater import (
    KICAS_SEARCH_AREA_OFFSET,
    KICAS_SEARCH_AREA_SIZE,
    RECON_SEARCH_AREA_OFFSET,
    RECON_SEARCH_AREA_SIZE,
    FrontLine,
    SearchArea,
)
from game.theater.conflicttheater import ConflictTheater
from game.theater.player import Player
from game.theater.searcharea import manual_search_area, support_flight_types
from game.utils import Distance, nautical_miles

TERRAIN: Terrain = Caucasus()


class StubCoalition:
    """Minimal picklable stand-in for a Coalition."""

    def __init__(self) -> None:
        self.name = "blue"


def _search_area(
    center: Point | None = None,
    width: Distance = nautical_miles(2),
    length: Distance = nautical_miles(4),
    role: FlightType = FlightType.RECON,
) -> SearchArea:
    return SearchArea(
        "Test search area",
        center if center is not None else Point(0, 0, TERRAIN),
        width,
        length,
        cast(Any, StubCoalition()),
        role=role,
    )


def _assert_north_aligned_rectangle(area: SearchArea, corners: list[Point]) -> None:
    half_width = area.width.meters / 2
    half_length = area.length.meters / 2
    # Clockwise from the northeast: Point x runs north-south and y runs
    # east-west, so the corners are NE, SE, SW, NW.
    expected = [
        (half_width, half_length),
        (-half_width, half_length),
        (-half_width, -half_length),
        (half_width, -half_length),
    ]
    for corner, (dx, dy) in zip(corners, expected):
        assert corner.x == pytest.approx(area.position.x + dx)
        assert corner.y == pytest.approx(area.position.y + dy)


def test_corners_are_north_aligned_rectangle() -> None:
    area = _search_area()
    corners = area.corners()
    assert len(corners) == 4
    _assert_north_aligned_rectangle(area, corners)


def test_manual_creation_accepts_arbitrary_map_center() -> None:
    # Manual creation is frontline-independent: the player may center a search
    # area anywhere on the map and the geometry follows that point.
    center = Point(123456, -78901, TERRAIN)
    area = _search_area(center=center, width=nautical_miles(50))
    _assert_north_aligned_rectangle(area, area.corners())


def test_manual_edit_recenters_and_resizes_geometry() -> None:
    # The UI edit contract is attribute reassignment: moving or resizing a
    # search area updates the corners without reconstructing the objective.
    area = _search_area(width=nautical_miles(2), length=nautical_miles(4))
    area.position = Point(5000, 6000, TERRAIN)
    area.width = nautical_miles(100)
    area.length = nautical_miles(100)
    _assert_north_aligned_rectangle(area, area.corners())


def test_search_areas_are_contested() -> None:
    area = _search_area()
    assert not area.is_friendly(Player.BLUE)
    assert not area.is_friendly(Player.RED)


def test_recon_area_only_accepts_recon_flights() -> None:
    # The stored role restricts which mission types may target the area, so a
    # 100 NM Recon box can never be planned as a 50 NM KICAS box (or the
    # reverse), even though both roles share this objective type.
    area = _search_area(role=FlightType.RECON)
    assert list(area.mission_types(Player.BLUE)) == [FlightType.RECON]
    assert list(area.mission_types(Player.RED)) == [FlightType.RECON]


def test_kicas_area_only_accepts_kicas_flights() -> None:
    area = _search_area(role=FlightType.KICAS)
    assert list(area.mission_types(Player.BLUE)) == [FlightType.KICAS]
    assert list(area.mission_types(Player.RED)) == [FlightType.KICAS]


def test_corner_order_matches_actual_geography() -> None:
    # Point x runs north-south and y runs east-west, so the clockwise compass
    # names must come from the corners' real positions, not their indices.
    area = _search_area()
    corners = area.corners()
    assert corners[0].x > area.position.x and corners[0].y > area.position.y  # NE
    assert corners[1].x < area.position.x and corners[1].y > area.position.y  # SE
    assert corners[2].x < area.position.x and corners[2].y < area.position.y  # SW
    assert corners[3].x > area.position.x and corners[3].y < area.position.y  # NW


def test_recon_packages_accept_escort_and_sead_sweep() -> None:
    assert support_flight_types(FlightType.RECON) == (
        FlightType.ESCORT,
        FlightType.SEAD_SWEEP,
    )


def test_kicas_packages_accept_the_requested_support_flights() -> None:
    assert support_flight_types(FlightType.KICAS) == (
        FlightType.ESCORT,
        FlightType.SEAD,
        FlightType.SEAD_SWEEP,
        FlightType.SEAD_ESCORT,
    )


def test_non_search_area_roles_have_no_support_flights() -> None:
    assert support_flight_types(FlightType.CAS) == ()
    assert support_flight_types(FlightType.BARCAP) == ()
    assert support_flight_types(FlightType.ARMED_RECON) == ()


def test_support_roles_are_not_target_eligible() -> None:
    # Support flights are addable to existing packages only; the objective's
    # mission types still restrict the package's primary role, and support
    # roles must not become generally plannable against search areas.
    area = _search_area(role=FlightType.KICAS)
    types = list(area.mission_types(Player.BLUE))
    assert FlightType.ESCORT not in types
    assert FlightType.SEAD not in types
    assert FlightType.SEAD_SWEEP not in types
    assert FlightType.SEAD_ESCORT not in types


def _frontline(
    midpoint: Point, opposing_position: Point, center_in_bounds: bool
) -> tuple[FrontLine, ConflictTheater]:
    frontline = MagicMock()
    frontline.route_length = 20000

    def point_along_route_from_blue(distance: float) -> Point:
        assert distance == 10000  # Route midpoint.
        return midpoint

    frontline.point_along_route_from_blue.side_effect = point_along_route_from_blue
    opposing = MagicMock()
    opposing.position = opposing_position
    frontline.control_point_hostile_to.return_value = opposing
    friendly = MagicMock()
    frontline.control_point_friendly_to.return_value = friendly
    theater = MagicMock()
    terrain_bounds = (
        SimpleNamespace(bottom=-1000000, top=1000000, left=-1000000, right=1000000)
        if center_in_bounds
        else SimpleNamespace(bottom=-100, top=100, left=-100, right=100)
    )
    theater.terrain = SimpleNamespace(bounds=terrain_bounds)
    frontline.blue_cp = MagicMock()
    frontline.red_cp = MagicMock()
    return cast(FrontLine, frontline), cast(ConflictTheater, theater)


def test_from_frontline_offsets_toward_opposing_control_point() -> None:
    # Front line midpoint at the origin with the opposing control point due
    # north, so the search area center must be exactly offset north.
    frontline, theater = _frontline(
        Point(0, 0, TERRAIN), Point(0, 50000, TERRAIN), True
    )
    area = SearchArea.from_frontline(
        frontline,
        Player.BLUE,
        theater,
        role=FlightType.RECON,
        size=RECON_SEARCH_AREA_SIZE,
        offset=RECON_SEARCH_AREA_OFFSET,
    )
    assert area is not None
    assert area.position.x == pytest.approx(0, abs=1.0)
    assert area.position.y == pytest.approx(RECON_SEARCH_AREA_OFFSET.meters)
    assert area.width == RECON_SEARCH_AREA_SIZE
    assert area.length == RECON_SEARCH_AREA_SIZE
    assert area.role is FlightType.RECON


def test_from_frontline_bears_toward_opposing_control_point() -> None:
    # Opposing control point due east, so the center must be offset east.
    frontline, theater = _frontline(
        Point(0, 0, TERRAIN), Point(50000, 0, TERRAIN), True
    )
    area = SearchArea.from_frontline(
        frontline,
        Player.BLUE,
        theater,
        role=FlightType.KICAS,
        size=KICAS_SEARCH_AREA_SIZE,
        offset=KICAS_SEARCH_AREA_OFFSET,
    )
    assert area is not None
    assert area.position.x == pytest.approx(KICAS_SEARCH_AREA_OFFSET.meters)
    assert area.position.y == pytest.approx(0, abs=1.0)
    assert area.role is FlightType.KICAS


def test_from_frontline_allows_sea_centers() -> None:
    # Exact-center semantics: a center over water is representable on the
    # terrain and must not be rejected. Land/sea classification is not part
    # of search area placement.
    frontline, theater = _frontline(
        Point(0, 0, TERRAIN), Point(0, 50000, TERRAIN), True
    )
    cast(Any, theater.is_on_land).return_value = False
    area = SearchArea.from_frontline(
        frontline,
        Player.BLUE,
        theater,
        role=FlightType.RECON,
        size=RECON_SEARCH_AREA_SIZE,
        offset=RECON_SEARCH_AREA_OFFSET,
    )
    assert area is not None
    cast(Any, theater.is_on_land).assert_not_called()


def test_from_frontline_omits_centers_off_terrain() -> None:
    # A center the terrain projection cannot represent is omitted by the
    # automatic planner; manual planning is unaffected. The center is never
    # clamped to the terrain.
    frontline, theater = _frontline(
        Point(0, 0, TERRAIN), Point(0, 50000, TERRAIN), False
    )
    area = SearchArea.from_frontline(
        frontline,
        Player.BLUE,
        theater,
        role=FlightType.RECON,
        size=RECON_SEARCH_AREA_SIZE,
        offset=RECON_SEARCH_AREA_OFFSET,
    )
    assert area is None


def test_from_frontline_omits_undefined_bearing() -> None:
    # Coincident midpoint and opposing control point: the enemy-side bearing
    # is undefined, and the projection would silently point north
    # (atan2(0, 0) == 0). Omit the automatic assignment instead.
    frontline, theater = _frontline(Point(0, 0, TERRAIN), Point(0, 0, TERRAIN), True)
    area = SearchArea.from_frontline(
        frontline,
        Player.BLUE,
        theater,
        role=FlightType.RECON,
        size=RECON_SEARCH_AREA_SIZE,
        offset=RECON_SEARCH_AREA_OFFSET,
    )
    assert area is None


def test_from_frontline_rejects_role_size_mismatch() -> None:
    frontline, theater = _frontline(
        Point(0, 0, TERRAIN), Point(0, 50000, TERRAIN), True
    )
    with pytest.raises(ValueError):
        SearchArea.from_frontline(
            frontline,
            Player.BLUE,
            theater,
            role=FlightType.KICAS,
            size=RECON_SEARCH_AREA_SIZE,
            offset=KICAS_SEARCH_AREA_OFFSET,
        )


def _manual_theater(center_in_bounds: bool) -> ConflictTheater:
    theater = MagicMock()
    theater.terrain = TERRAIN
    bounds = (
        SimpleNamespace(bottom=-1000000, top=1000000, left=-1000000, right=1000000)
        if center_in_bounds
        else SimpleNamespace(bottom=-100, top=100, left=-100, right=100)
    )
    transformer = SimpleNamespace(transform=lambda lat, lng: (lat * 1000, lng * 1000))
    theater.terrain = SimpleNamespace(
        bounds=bounds, _ll_to_point_transformer=transformer
    )
    return cast(ConflictTheater, theater)


def test_manual_creation_projects_exact_center() -> None:
    theater = _manual_theater(True)
    area = manual_search_area(
        theater, LatLng(43.0, 43.0), FlightType.RECON, cast(Any, StubCoalition())
    )
    assert area is not None
    assert area.role is FlightType.RECON
    assert area.position.x == pytest.approx(43000)
    assert area.position.y == pytest.approx(43000)


def test_manual_creation_sizes_by_role() -> None:
    theater = _manual_theater(True)
    recon = manual_search_area(
        theater, LatLng(43.0, 43.0), FlightType.RECON, cast(Any, StubCoalition())
    )
    assert recon is not None
    assert recon.width == RECON_SEARCH_AREA_SIZE
    assert recon.length == RECON_SEARCH_AREA_SIZE
    kicas = manual_search_area(
        theater, LatLng(43.0, 43.0), FlightType.KICAS, cast(Any, StubCoalition())
    )
    assert kicas is not None
    assert kicas.width == KICAS_SEARCH_AREA_SIZE
    assert kicas.length == KICAS_SEARCH_AREA_SIZE


def test_manual_creation_allows_sea_center() -> None:
    theater = _manual_theater(True)
    area = manual_search_area(
        theater, LatLng(43.0, 43.0), FlightType.RECON, cast(Any, StubCoalition())
    )
    assert area is not None


def test_manual_creation_rejects_off_terrain_center() -> None:
    theater = _manual_theater(False)
    area = manual_search_area(
        theater, LatLng(43.0, 43.0), FlightType.KICAS, cast(Any, StubCoalition())
    )
    assert area is None


def test_manual_creation_rejects_non_search_area_role() -> None:
    theater = _manual_theater(True)
    with pytest.raises(ValueError):
        manual_search_area(
            theater, LatLng(43.0, 43.0), FlightType.BARCAP, cast(Any, StubCoalition())
        )


def test_package_with_search_area_survives_pickle_roundtrip() -> None:
    # Search areas are free areas referenced directly by their packages, so
    # the objective must travel with the package through the save.
    area = _search_area(
        center=Point(123456, -78901, None),  # type: ignore[arg-type]
        width=nautical_miles(100),
        length=nautical_miles(100),
    )
    package = Package(area, Database[Flight]())
    restored = pickle.loads(pickle.dumps(package))
    target = restored.target
    assert isinstance(target, SearchArea)
    assert target.name == area.name
    assert target.position.x == pytest.approx(area.position.x)
    assert target.position.y == pytest.approx(area.position.y)
    assert target.width == area.width
    assert target.length == area.length
    assert target.role is FlightType.RECON
    assert list(target.mission_types(Player.BLUE)) == [FlightType.RECON]
