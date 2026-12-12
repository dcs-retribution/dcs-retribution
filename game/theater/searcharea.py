from __future__ import annotations

from typing import TYPE_CHECKING, Iterator

from dcs.mapping import LatLng, Point, Vector2

from game.ato.flighttype import FlightType
from game.utils import Distance, nautical_miles
from .missiontarget import MissionTarget

if TYPE_CHECKING:
    from game.ato.package import Package
    from game.coalition import Coalition
    from game.theater import ConflictTheater, FrontLine, Player


#: Side length of the rectangular search area planned for Recon flights.
RECON_SEARCH_AREA_SIZE = nautical_miles(100)

#: Distance from the front line midpoint to the center of a Recon search area,
#: along the bearing toward the opposing control point.
RECON_SEARCH_AREA_OFFSET = nautical_miles(120)

#: Side length of the rectangular search area planned for KICAS flights.
KICAS_SEARCH_AREA_SIZE = nautical_miles(50)

#: Distance from the front line midpoint to the center of a KICAS search area,
#: along the bearing toward the opposing control point.
KICAS_SEARCH_AREA_OFFSET = nautical_miles(70)

#: The box size each search-area role is planned with.
SEARCH_AREA_SIZES: dict[FlightType, Distance] = {
    FlightType.RECON: RECON_SEARCH_AREA_SIZE,
    FlightType.KICAS: KICAS_SEARCH_AREA_SIZE,
}

#: Support roles a player may add to a package whose primary flight uses the
#: search-area role. The matching role itself is always offered by the
#: objective's mission_types; these are the extra escort and suppression
#: flights allowed when adding flights to an existing package. The first
#: flight of a package must still be the matching area role.
SUPPORT_ROLES: dict[FlightType, tuple[FlightType, ...]] = {
    FlightType.RECON: (FlightType.ESCORT, FlightType.SEAD_SWEEP),
    FlightType.KICAS: (
        FlightType.ESCORT,
        FlightType.SEAD,
        FlightType.SEAD_SWEEP,
        FlightType.SEAD_ESCORT,
    ),
}


def support_flight_types(role: FlightType) -> tuple[FlightType, ...]:
    """Support roles that may be added to a package for the given area role."""
    return SUPPORT_ROLES.get(role, ())


def package_support_types(package: Package) -> tuple[FlightType, ...]:
    """Support roles offered when adding flights to an existing package.

    Offered only while the package still contains a flight matching the
    area's role: only the matching area role can start the package, and
    support roles are not offered once the primary flight is gone.
    """
    target = package.target
    if not isinstance(target, SearchArea):
        return ()
    if not any(flight.flight_type == target.role for flight in package.flights):
        return ()
    return support_flight_types(target.role)


def center_representable_on_terrain(theater: ConflictTheater, center: Point) -> bool:
    """True if the exact center position can be represented on the terrain.

    Search areas guide a search rather than requiring land, so sea centers
    are valid. Only a center outside the terrain's projection bounds cannot
    exist on the map.
    """
    bounds = theater.terrain.bounds
    return min(bounds.bottom, bounds.top) <= center.x <= max(
        bounds.bottom, bounds.top
    ) and min(bounds.left, bounds.right) <= center.y <= max(bounds.left, bounds.right)


def manual_search_area(
    theater: ConflictTheater,
    position: LatLng,
    role: FlightType,
    coalition: Coalition,
) -> SearchArea | None:
    """Creates a player-placed search area centered on the given position.

    The map position is projected to terrain coordinates and used as the
    exact center; sea centers are valid. Returns None when the center cannot
    be represented on the terrain; callers should surface an actionable error
    rather than clamping the position.
    """
    size = SEARCH_AREA_SIZES.get(role)
    if size is None:
        raise ValueError(f"{role} is not a search-area role")
    center = Point.from_latlng(position, theater.terrain)
    if not center_representable_on_terrain(theater, center):
        return None
    return SearchArea(
        f"Search area {position.format_dms()}",
        center,
        size,
        size,
        coalition,
        role=role,
    )


class SearchArea(MissionTarget):
    """A north-aligned rectangular search area objective.

    The objective is purely geometric: its center and corners come only from
    the position and sizes given at construction. It never derives targets
    from actual unit positions, so planning against it reveals nothing about
    where enemies actually are.

    Search areas are free areas rather than theater objects. They are not
    attached to control points; packages reference them directly and the
    package (and its target) persist with the save.
    """

    def __init__(
        self,
        name: str,
        center: Point,
        width: Distance,
        length: Distance,
        coalition: Coalition,
        *,
        role: FlightType,
    ) -> None:
        super().__init__(name, center)
        #: East-west extent of the rectangle.
        self.width = width
        #: North-south extent of the rectangle.
        self.length = length
        #: The search-area role this objective is planned for. The role picks
        #: the box size (Recon 100 NM, KICAS 50 NM) and restricts which
        #: mission types may target the area, so a 100 NM Recon box can never
        #: be planned as a 50 NM KICAS box or vice versa.
        self.role = role
        self._coalition = coalition

    def corners(self) -> list[Point]:
        """The corners of the rectangle in clockwise order from the northeast.

        Point x runs north-south and y runs east-west, so clockwise order from
        the northeast is NE, SE, SW, NW.
        """
        half_width = self.width.meters / 2
        half_length = self.length.meters / 2
        return [
            self.position + Vector2(half_width, half_length),
            self.position + Vector2(-half_width, half_length),
            self.position + Vector2(-half_width, -half_length),
            self.position + Vector2(half_width, -half_length),
        ]

    def is_friendly(self, to_player: Player) -> bool:
        """Returns True if the objective is in friendly territory.

        Search areas are always over contested or enemy territory.
        """
        return False

    def mission_types(self, for_player: Player) -> Iterator[FlightType]:
        # Only the stored role may target this area. Both roles share this
        # objective type, so restricting here is what keeps a 100 NM Recon
        # box from accepting a KICAS flight (and vice versa) in every dialog
        # that filters mission types through the target.
        yield self.role

    @property
    def coalition(self) -> Coalition:
        return self._coalition

    @classmethod
    def from_frontline(
        cls,
        frontline: FrontLine,
        for_player: Player,
        theater: ConflictTheater,
        *,
        role: FlightType,
        size: Distance,
        offset: Distance,
    ) -> SearchArea | None:
        """Creates a search area offset from a front line toward the enemy.

        The center is the front line midpoint projected ``offset`` along the
        bearing toward the control point opposing ``for_player``. The center
        is used exactly as offset; sea centers are allowed. Returns None if
        the requested size does not match the role, if the bearing toward the
        opposing control point is undefined (coincident positions), or if the
        center is not representable on the terrain, in which case the
        automatic planner should omit the mission (manual planning is
        unaffected).
        """
        expected_size = SEARCH_AREA_SIZES.get(role)
        if expected_size is None:
            raise ValueError(f"{role} is not a search-area role")
        if expected_size != size:
            raise ValueError(
                f"A {role.value} search area must be "
                f"{expected_size.nautical_miles:.0f} NM square, not "
                f"{size.nautical_miles:.0f} NM"
            )
        opposing = frontline.control_point_hostile_to(for_player)
        midpoint = frontline.point_along_route_from_blue(frontline.route_length / 2)
        if midpoint.distance_to_point(opposing.position) == 0:
            # The enemy-side bearing is undefined when the opposing control
            # point sits exactly at the front line midpoint; the projection
            # would silently point north (atan2(0, 0) == 0). Omit the
            # automatic assignment rather than inventing a direction.
            return None
        bearing = midpoint.heading_between_point(opposing.position)
        center = midpoint.point_from_heading(bearing, offset.meters)
        if not center_representable_on_terrain(theater, center):
            return None
        return cls(
            f"Search area {frontline.blue_cp}/{frontline.red_cp}",
            center,
            size,
            size,
            frontline.control_point_friendly_to(for_player).coalition,
            role=role,
        )
