"""Runtime metadata for Recon/KICAS contact reporting.

Builds the ``dcsRetribution.ReconReporting`` table injected into generated
missions. It is the stable campaign/runtime identity bridge for the runtime
reporting script (``resources/plugins/base/recon_reporting.lua``):

* ``Sites`` map every generated enemy theater-object unit to its campaign
  ground object (the stable TGO UUID) and theater unit id, with the exact
  runtime DCS unit name and runtime DCS unit id. Each unit also carries its
  DCS unit class and a coarse threat category (aaa/sam/armor/other) so later
  KICAS combat can pick eligible tasking targets per site. The runtime uses
  these explicit names; there is no nearest-site guessing anywhere in the
  system.
* ``Flights`` list the player-coalition Recon/KICAS flights that have at least
  one client slot, their DCS group id, their role (Recon/KICAS), their package
  target when that is a site, and which units are client slots. Only these
  flights get contact menus.
* ``TargetedFlights`` list every player-coalition flight whose package target
  is a site, including Recon/KICAS and ordinary strike flights (AI-only
  included). They never get menus; the runtime uses them purely as
  executed-targeted-sortie participation records with end-state sampling for
  the intelligence refresh.

All values are serialized as strings, matching the existing LuaData
convention; the runtime converts numeric fields explicitly.

A site is included when the mission generated at least one of its units and
the ground object is not friendly to the player coalition (neutral ground
objects are excluded from reporting on purpose). Types are the DCS type ids;
the runtime only reveals them once a spotting rule actually identifies the
unit.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from uuid import UUID
from typing import TYPE_CHECKING, Final

from game.ato import FlightType
from game.ato.flightwaypointtype import FlightWaypointType
from game.data.units import UnitClass
from game.theater import TheaterGroundObject
from game.theater.player import Player

if TYPE_CHECKING:
    from game.missiongenerator.luagenerator import LuaItem
    from game.missiongenerator.missiondata import FlightData, MissionData
    from game.unitmap import UnitMap


@dataclass(frozen=True)
class SiteUnitMetadata:
    dcs_name: str
    theater_unit_id: int
    dcs_unit_id: int
    dcs_type: str
    unit_class: str
    category: str
    sam: bool


@dataclass
class SiteMetadata:
    site_id: UUID
    x: float
    z: float
    units: list[SiteUnitMetadata] = field(default_factory=list)


@dataclass(frozen=True)
class FlightUnitMetadata:
    dcs_name: str
    client: bool


@dataclass
class FlightMetadata:
    group_id: int
    callsign: str
    target_site_id: UUID | None
    role: str
    units: list[FlightUnitMetadata] = field(default_factory=list)
    join_x: float | None = None
    join_z: float | None = None


# Coarse per-unit threat categories for later KICAS combat tasking. The exact
# DCS unit class is emitted alongside, so combat can refine eligibility beyond
# these buckets.
AAA_UNIT_CLASSES: Final[frozenset[UnitClass]] = frozenset({UnitClass.AAA})
SAM_UNIT_CLASSES: Final[frozenset[UnitClass]] = frozenset(
    {
        UnitClass.SHORAD,
        UnitClass.MANPAD,
        UnitClass.LAUNCHER,
        UnitClass.TELAR,
        UnitClass.TRACK_RADAR,
        UnitClass.SEARCH_RADAR,
        UnitClass.SEARCH_TRACK_RADAR,
        UnitClass.OPTICAL_TRACKER,
    }
)
ARMOR_UNIT_CLASSES: Final[frozenset[UnitClass]] = frozenset(
    {
        UnitClass.TANK,
        UnitClass.APC,
        UnitClass.IFV,
        UnitClass.ATGM,
        UnitClass.RECON,
        UnitClass.ARTILLERY,
    }
)


def _threat_category(unit_class: UnitClass | None) -> str:
    if unit_class in AAA_UNIT_CLASSES:
        return "aaa"
    if unit_class in SAM_UNIT_CLASSES:
        return "sam"
    if unit_class in ARMOR_UNIT_CLASSES:
        return "armor"
    return "other"


class ReportingMetadataGenerator:
    """Collects site and flight metadata and appends it to the Lua data."""

    def __init__(self, mission_data: MissionData, unit_map: UnitMap) -> None:
        self.mission_data = mission_data
        self.unit_map = unit_map
        self.sites: dict[UUID, SiteMetadata] = {}
        self.flights: list[FlightMetadata] = []
        self.targeted_flights: list[FlightMetadata] = []
        self.frequency = mission_data.recon_kicas_frequency

    def generate(self) -> None:
        self._collect_sites()
        self._collect_flights()

    def _collect_sites(self) -> None:
        for mapping in self.unit_map.theater_objects.values():
            theater_unit = mapping.theater_unit
            ground_object = theater_unit.ground_object
            if ground_object.is_friendly(to_player=Player.BLUE):
                continue
            site = self.sites.get(ground_object.id)
            if site is None:
                site = SiteMetadata(
                    site_id=ground_object.id,
                    x=ground_object.position.x,
                    z=ground_object.position.y,
                )
                self.sites[ground_object.id] = site
            unit_class = (
                theater_unit.unit_type.unit_class
                if theater_unit.unit_type is not None
                else None
            )
            site.units.append(
                SiteUnitMetadata(
                    dcs_name=str(mapping.dcs_unit.name),
                    theater_unit_id=theater_unit.id,
                    dcs_unit_id=mapping.dcs_unit.id,
                    dcs_type=theater_unit.type.id,
                    unit_class=unit_class.value if unit_class is not None else "",
                    category=_threat_category(unit_class),
                    sam=theater_unit.is_anti_air,
                )
            )

    def _collect_flights(self) -> None:
        for flight_data in self.mission_data.flights:
            self._collect_flight(flight_data)

    def _join_point(self, flight_data: FlightData) -> tuple[float | None, float | None]:
        """Map position of the flight's JOIN waypoint, if one exists.

        The runtime uses it to prompt the flight's Overlord check-in once,
        when the occupied players depart the JOIN point. Flights without a
        JOIN waypoint (e.g. airstarts near the patrol area) get no prompt
        position and the runtime never prompts.
        """
        join_waypoint = next(
            (
                waypoint
                for waypoint in getattr(flight_data, "waypoints", None) or ()
                if waypoint.waypoint_type is FlightWaypointType.JOIN
            ),
            None,
        )
        if join_waypoint is None:
            return None, None
        return join_waypoint.position.x, join_waypoint.position.y

    def _collect_flight(self, flight_data: FlightData) -> None:
        if not flight_data.friendly.is_blue:
            return
        if not flight_data.units:
            return

        first = self.unit_map.flight(str(flight_data.units[0].name))
        if first is None:
            logging.warning(
                "Recon flight %s has no unit map entry; skipping reporting "
                "metadata for it",
                flight_data.callsign,
            )
            return

        target_site_id: UUID | None = None
        target = flight_data.package.target
        if isinstance(target, TheaterGroundObject):
            target_site_id = target.id

        units = [
            FlightUnitMetadata(dcs_name=str(unit.name), client=unit.is_human())
            for unit in flight_data.units
        ]

        # Reporting eligibility: Recon/KICAS flights with at least one client
        # slot (a flight without one can never be occupied, so it can never
        # spot or submit reports; planning already rejects such flights).
        if flight_data.flight_type in (FlightType.RECON, FlightType.KICAS):
            if flight_data.client_units:
                join_x, join_z = self._join_point(flight_data)
                self.flights.append(
                    FlightMetadata(
                        group_id=first.flight.group_id,
                        callsign=flight_data.callsign,
                        target_site_id=target_site_id,
                        role=flight_data.flight_type.value,
                        units=units,
                        join_x=join_x,
                        join_z=join_z,
                    )
                )
            else:
                logging.debug(
                    "Recon flight %s has no client slot; not report-eligible",
                    flight_data.callsign,
                )

        # Execution tracking: every player-coalition flight targeting a site,
        # including ordinary strike flights and AI-only flights, records
        # targeted-sortie participation. The runtime deduplicates against the
        # reporting list by group id.
        if target_site_id is not None:
            self.targeted_flights.append(
                FlightMetadata(
                    group_id=first.flight.group_id,
                    callsign=flight_data.callsign,
                    target_site_id=target_site_id,
                    role=flight_data.flight_type.value,
                    units=units,
                )
            )

    def add_to(self, lua_data: LuaItem) -> None:
        """Append the ``ReconReporting`` item to the mission's Lua data."""
        root = lua_data.add_item("ReconReporting")
        if self.frequency is not None:
            root.add_key_value("audioFrequency", str(self.frequency.mhz))
            origin_flight = next(
                (
                    flight
                    for flight in self.mission_data.flights
                    if flight.friendly.is_blue
                    and flight.client_units
                    and flight.flight_type in (FlightType.RECON, FlightType.KICAS)
                ),
                None,
            )
            if origin_flight is not None:
                # DCS world coordinates: X/Z are the map position, Y is
                # altitude. pydcs FlyingUnit carries the assigned altitude.
                aircraft = origin_flight.units[0]
                position = aircraft.position
                root.add_key_value("audioOriginX", str(position.x))
                root.add_key_value("audioOriginY", str(aircraft.alt))
                root.add_key_value("audioOriginZ", str(position.y))

        sites = root.add_item("Sites")
        for site in self.sites.values():
            site_item = sites.add_item()
            site_item.add_key_value("uuid", str(site.site_id))
            site_item.add_key_value("x", str(site.x))
            site_item.add_key_value("z", str(site.z))
            units_item = site_item.add_item("units")
            for unit in site.units:
                unit_item = units_item.add_item()
                unit_item.add_key_value("name", unit.dcs_name)
                unit_item.add_key_value("id", str(unit.theater_unit_id))
                unit_item.add_key_value("unitId", str(unit.dcs_unit_id))
                unit_item.add_key_value("type", unit.dcs_type)
                unit_item.add_key_value("class", unit.unit_class)
                unit_item.add_key_value("threatClass", unit.category)
                unit_item.add_key_value("sam", "true" if unit.sam else "false")

        flights = root.add_item("Flights")
        for flight in self.flights:
            flight_item = flights.add_item()
            flight_item.add_key_value("groupId", str(flight.group_id))
            flight_item.add_key_value("name", flight.callsign)
            flight_item.add_key_value("role", flight.role)
            if flight.target_site_id is not None:
                flight_item.add_key_value("target", str(flight.target_site_id))
            if flight.join_x is not None and flight.join_z is not None:
                flight_item.add_key_value("joinX", str(flight.join_x))
                flight_item.add_key_value("joinZ", str(flight.join_z))
            units_item = flight_item.add_item("units")
            for flight_unit in flight.units:
                unit_item = units_item.add_item()
                unit_item.add_key_value("name", flight_unit.dcs_name)
                unit_item.add_key_value(
                    "client", "true" if flight_unit.client else "false"
                )

        targeted_flights = root.add_item("TargetedFlights")
        for flight in self.targeted_flights:
            flight_item = targeted_flights.add_item()
            flight_item.add_key_value("groupId", str(flight.group_id))
            flight_item.add_key_value("name", flight.callsign)
            flight_item.add_key_value("role", flight.role)
            flight_item.add_key_value("target", str(flight.target_site_id))
            units_item = flight_item.add_item("units")
            for flight_unit in flight.units:
                unit_item = units_item.add_item()
                unit_item.add_key_value("name", flight_unit.dcs_name)
                unit_item.add_key_value(
                    "client", "true" if flight_unit.client else "false"
                )
