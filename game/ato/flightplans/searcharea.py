from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Type

from dcs import Point

from game.flightplan import HoldZoneGeometry
from game.theater import SearchArea
from game.utils import Distance, Speed, nautical_miles
from .invalidobjectivelocation import InvalidObjectiveLocation
from .ibuilder import IBuilder
from .formation import FormationFlightPlan, FormationLayout
from .patrolling import PatrollingFlightPlan, PatrollingLayout
from .uizonedisplay import UiZone
from .waypointbuilder import WaypointBuilder
from .. import FlightType

if TYPE_CHECKING:
    from ..flightwaypoint import FlightWaypoint


@dataclass
class SearchAreaLayout(FormationLayout, PatrollingLayout):
    patrol_corners: list[FlightWaypoint]

    def iter_waypoints(self) -> Iterator[FlightWaypoint]:
        yield self.departure
        if self.hold is not None:
            yield self.hold
        yield from self.nav_to
        # join may be missing on flight plans restored from old saves; the
        # migrator backfills it when package waypoints are available.
        if self.join is not None:
            yield self.join
        yield self.patrol_start
        yield from self.patrol_corners
        yield self.patrol_end
        if self.split is not None:
            yield self.split
        if self.refuel is not None:
            yield self.refuel
        yield from self.nav_from
        yield self.arrival
        if self.divert is not None:
            yield self.divert
        yield self.bullseye
        yield from self.custom_waypoints


class SearchAreaFlightPlan(FormationFlightPlan, PatrollingFlightPlan[SearchAreaLayout]):
    """Flies the perimeter of a rectangular search area.

    The route departs, holds, and joins the package using the normal
    navigation convention, enters the box at the corner closest to the
    inbound route, tours the perimeter clockwise, and departs from the last
    corner through the normal split, refuel and recovery sequence. No
    engagement tasks are created; finding and engaging targets is left to
    the player. Both Recon and KICAS use this plan; the objective defines
    the box geometry.
    """

    @staticmethod
    def builder_type() -> Type[Builder]:
        return Builder

    @property
    def patrol_duration(self) -> timedelta:
        return self.flight.coalition.game.settings.desired_player_mission_duration

    @property
    def patrol_speed(self) -> Speed:
        return self.flight.unit_type.preferred_patrol_speed(
            self.layout.patrol_start.alt
        )

    @property
    def engagement_distance(self) -> Distance:
        # Unused by this plan: no search-then-engage tasks are created. Only
        # required to satisfy the patrol plan interface.
        return self.flight.coalition.doctrine.cap_engagement_range

    @property
    def package_speed_waypoints(self) -> set[FlightWaypoint]:
        # Either waypoint may be missing on plans restored from old saves.
        return {
            waypoint
            for waypoint in (self.layout.join, self.layout.split)
            if waypoint is not None
        }

    @property
    def join_time(self) -> datetime:
        if self.layout.join is None:
            # Degraded plans restored from old saves without package
            # waypoints have no join leg to schedule.
            return self.patrol_start_time
        travel_time = self.total_time_between_waypoints(
            self.layout.join, self.layout.patrol_start
        )
        return self.patrol_start_time - travel_time

    @property
    def split_time(self) -> datetime:
        # The flight leaves the box when the patrol ends; the split time adds
        # the travel from the last corner to the split point so the package
        # (and its escorts) departs on a schedule it can actually meet.
        if self.layout.split is None:
            return self.patrol_end_time
        return self.patrol_end_time + self.travel_time_between_waypoints(
            self.layout.patrol_end, self.layout.split
        )

    @property
    def push_time(self) -> datetime:
        if self.layout.hold is None:
            return self.join_time
        # The hold releases in time to fly the legs the route actually
        # emits between the hold and the join point; the nav route may
        # dogleg, so sum the emitted legs rather than the direct distance.
        hold_to_join = timedelta()
        outbound = False
        for previous, waypoint in self.edges(until=self.layout.join):
            if previous == self.layout.hold:
                outbound = True
            if outbound:
                hold_to_join += self.travel_time_between_waypoints(previous, waypoint)
        return self.join_time - hold_to_join

    @property
    def mission_begin_on_station_time(self) -> datetime | None:
        return self.patrol_start_time

    def tot_for_waypoint(self, waypoint: FlightWaypoint) -> datetime | None:
        if waypoint == self.layout.patrol_start:
            return self.patrol_start_time
        # FormationFlightPlan does not delegate to the patrol plan for other
        # waypoints, so handle the formation and patrol timings here.
        return super().tot_for_waypoint(waypoint)

    def depart_time_for_waypoint(self, waypoint: FlightWaypoint) -> datetime | None:
        if waypoint == self.layout.patrol_end:
            return self.patrol_end_time
        return super().depart_time_for_waypoint(waypoint)

    def ui_zone(self) -> UiZone:
        corners = [
            self.layout.patrol_start,
            *self.layout.patrol_corners,
            self.layout.patrol_end,
        ]
        return UiZone(
            [waypoint.position for waypoint in corners],
            nautical_miles(0),
            # Draw the search box exactly: the polygon through the corner
            # waypoints is the rectangle itself, with no buffered edge.
            polygon=True,
        )


def _corner_label(target: SearchArea, position: Point) -> str:
    """The compass label for a search area corner, from its actual position.

    Point x runs north-south and y runs east-west, so the label is derived
    from the corner's position relative to the box center rather than from
    its index in the corner list.
    """
    north = position.x > target.position.x
    east = position.y > target.position.y
    if north and east:
        return "NE"
    if north:
        return "NW"
    if east:
        return "SE"
    return "SW"


class Builder(IBuilder[SearchAreaFlightPlan, SearchAreaLayout]):
    def layout(self) -> SearchAreaLayout:
        target = self.package.target
        if not isinstance(target, SearchArea):
            raise InvalidObjectiveLocation(self.flight.flight_type, target)

        assert self.package.waypoints is not None

        builder = WaypointBuilder(self.flight)
        altitude = builder.get_patrol_altitude
        ingress_egress_altitude = builder.get_combat_altitude

        hold = None
        if not self.flight.is_helo:
            hold = builder.hold(self._hold_point())

        join = builder.join(self.package.waypoints.join)
        nav_to = builder.nav_path(
            hold.position if hold else self.flight.departure.position,
            join.position,
            ingress_egress_altitude,
        )

        # Enter the box at the corner closest to the inbound route: the last
        # navigation waypoint on the approach, or the join point when the
        # approach has no nav waypoints. Ties pick the first corner in
        # clockwise order, so the choice is deterministic.
        corners = target.corners()
        reference = nav_to[-1].position if nav_to else join.position
        distances = [reference.distance_to_point(corner) for corner in corners]
        entry_index = distances.index(min(distances))
        ordered_corners = [corners[(entry_index + i) % 4] for i in range(4)]

        def labeled_corner(position: Point) -> FlightWaypoint:
            label = _corner_label(target, position)
            waypoint = builder.search_area_corner(position, altitude)
            waypoint.name = f"SEARCH BOX {label}"
            waypoint.pretty_name = f"Search Box {label}"
            return waypoint

        patrol_start = labeled_corner(ordered_corners[0])
        patrol_corners = [
            labeled_corner(position) for position in ordered_corners[1:-1]
        ]
        patrol_end = labeled_corner(ordered_corners[-1])

        split = builder.split(self.package.waypoints.split)
        refuel = self._build_refuel(builder)

        return SearchAreaLayout(
            departure=builder.takeoff(self.flight.departure),
            hold=hold,
            nav_to=nav_to,
            join=join,
            nav_from=builder.nav_path(
                refuel.position if refuel else split.position,
                self.flight.arrival.position,
                ingress_egress_altitude,
            ),
            patrol_start=patrol_start,
            patrol_corners=patrol_corners,
            patrol_end=patrol_end,
            split=split,
            refuel=refuel,
            arrival=builder.land(self.flight.arrival),
            divert=builder.divert(self.flight.divert),
            bullseye=builder.bullseye(),
            custom_waypoints=list(),
        )

    def _build_refuel(self, builder: WaypointBuilder) -> FlightWaypoint | None:
        if self.flight.is_helo:
            return None
        if not self.flight.coalition.air_wing.can_auto_plan(FlightType.REFUELING):
            return None
        assert self.package.waypoints is not None
        return builder.refuel(self.package.waypoints.refuel)

    def _hold_point(self) -> Point:
        assert self.package.waypoints is not None
        origin = self.flight.departure.position
        target = self.package.target.position
        ip = self.package.waypoints.ingress
        join = self.package.waypoints.join
        return HoldZoneGeometry(
            target, origin, ip, join, self.coalition, self.theater
        ).find_best_hold_point()

    def build(self, dump_debug_info: bool = False) -> SearchAreaFlightPlan:
        return SearchAreaFlightPlan(self.flight, self.layout())
