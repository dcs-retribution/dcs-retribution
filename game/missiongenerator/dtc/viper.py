"""F-16C DTC cartridge builder.

Sections emitted (schema mined from ``CoreMods/aircraft/F-16C/DTC``):

* No ``COMM``: the Viper's channel schema has no name field, so the section
  could only mirror the ``Radio`` table upstream's channel allocator already
  writes into the unit. Dropped 2026-08-22 -- the presets come from the miz.
* ``MPD.NAV_PTS`` -- empty and mirrored (``mirror_NAV_PTS``, the editor's mirror
  checkbox), so the steerpoints stay the mission's own.
* ``MPD.GEO_LINES`` -- the front lines chained into one continuous boundary on
  line set L1, a box on a CAS or SEAD flight's working area, and a box around
  each tanker orbit, nearest to the target first. The four sets share the
  partition's 25 points.
* ``MPD.THREAT_PTS`` -- enemy SAM rings ("Custom" type, radius in meters,
  <= 15).
* ``MPD.DEST`` -- friendly recovery fields as Destination steerpoints 81-99,
  labelled with the HSD's 3-character Destination text, plus the hostile field
  the flight is working over when there is one within 10 NM of the target.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Optional

from game.ato.flighttype import FlightType
from game.missiongenerator.dtc.cartridge import DtcCartridge
from game.missiongenerator.dtc.common import (
    SUPPORT_BOX_POINTS,
    red_land_boundary,
    support_boxes,
    is_target_waypoint,
    known_enemy_threat_sites,
)

if TYPE_CHECKING:
    from game import Game
    from game.missiongenerator.aircraft.flightdata import FlightData
    from game.missiongenerator.missiondata import MissionData

VIPER_UNIT_TYPE = "F-16C_50"

#: The ``DtcOptions`` sections this cartridge can carry, as the DTC tab names them.
VIPER_SECTIONS = {
    "destinations": "Recovery fields as destinations",
    "flot_and_zones": "Front line and CAS/SEAD working area",
    "friendly_orbits": "Tanker boxes",
    "threat_rings": "Enemy SAM rings",
}

MAX_GEO_LINE_SETS = 4
#: GEO_LINES owns steerpoints 31-55: ``GEO_LINES.lua`` refuses a 26th point,
#: which would land in the pre-planned-threat partition at 56. The 25 are shared
#: across the four line sets with no per-set cap.
MAX_GEO_POINTS = 25
MAX_THREAT_POINTS = 15
#: DEST owns steerpoints 81-99, and the editor refuses a 20th.
MAX_DESTINATIONS = 19
#: A hostile field within this of the target is the one the flight is working
#: over, so it goes on the DEST page beside the recovery options.
TARGET_AIRFIELD_RADIUS_M = 18520.0  # 10 NM

#: The flights that get a box on their working area, and its note.
WORK_BOX_NOTES = {
    FlightType.CAS: "CAS",
    FlightType.SEAD: "SEAD",
    FlightType.SEAD_SWEEP: "SEAD",
}

#: The Custom threat type's stock ceiling (meters; 30,000 ft) from
#: THREAT_PTS_defs.
_CUSTOM_THREAT_ALT = 9144


def _dest_label(name: str, taken: set[str]) -> str:
    """The HSD draws a Destination as up to 3 alphanumerics (EA guide p203)."""
    base = "".join(c for c in name.upper() if c.isalnum())[:3] or "DST"
    label, suffix = base, 2
    while label in taken and suffix < 100:
        tail = str(suffix)
        label = f"{base[: 3 - len(tail)]}{tail}"
        suffix += 1
    taken.add(label)
    return label


def _dest_reference(flight: FlightData) -> Any:
    """Sort destinations by distance from the target, else the last waypoint."""
    for waypoint in flight.waypoints:
        if is_target_waypoint(waypoint):
            return waypoint.position
    return flight.waypoints[-1].position if flight.waypoints else None


def _target_airfield(flight: FlightData, game: Game) -> Any:
    """The hostile field the flight is working over, if there is one.

    Not a recovery option -- it earns a Destination slot because the HSD is
    where the crew wants the field they are attacking or fighting above, and
    only the DEST partition draws an airfield. Keep it out of the divert slot.
    """
    reference = _dest_reference(flight)
    if reference is None:
        return None
    nearest = None
    closest = TARGET_AIRFIELD_RADIUS_M
    for cp in game.theater.controlpoints:
        if not cp.captured.is_red or cp.is_fleet:
            continue
        distance = cp.position.distance_to_point(reference)
        if distance <= closest:
            nearest, closest = cp, distance
    return nearest


def _build_dest(flight: FlightData, game: Game) -> list[dict[str, Any]]:
    """Recovery fields as Destination steerpoints, plus the target's field.

    The briefed divert leads the list, the hostile field the flight is working
    over follows it so the cap can never squeeze it out, and the rest sort by
    distance from the target so the nearest alternates fill the 19 slots.
    """
    reference = _dest_reference(flight)
    divert_name = flight.divert.airfield_name if flight.divert else None
    fields = []
    for cp in game.theater.controlpoints:
        if cp.captured.is_red or not cp.runway_is_operational():
            continue
        distance = (
            cp.position.distance_to_point(reference) if reference is not None else 0.0
        )
        fields.append((cp.name != divert_name, distance, cp))
    fields.sort(key=lambda entry: (entry[0], entry[1]))
    ordered = [cp for _, _, cp in fields]

    hostile = _target_airfield(flight, game)
    if hostile is not None:
        ordered.insert(1 if ordered else 0, hostile)

    taken: set[str] = set()
    return [
        {
            "number": index,
            "id": f"DEST{80 + index}",
            "x": cp.position.x,
            "y": cp.position.y,
            # The generator has no terrain height source; the jet reads 0.
            "alt": 0,
            "text": _dest_label(cp.name, taken),
            "note": cp.name,
        }
        for index, cp in enumerate(ordered[:MAX_DESTINATIONS], start=1)
    ]


def _work_box(flight: FlightData) -> Optional[list[tuple[float, float]]]:
    """A closed box around the zone the map draws for a CAS or SEAD flight: its
    engagement range either side of the track and past each end."""
    zone = flight.work_zone
    if flight.flight_type not in WORK_BOX_NOTES or zone is None or not zone.points:
        return None
    radius = zone.radius.meters
    (ax, ay), (bx, by) = (
        (zone.points[0].x, zone.points[0].y),
        (zone.points[-1].x, zone.points[-1].y),
    )
    length = math.hypot(bx - ax, by - ay)
    ux, uy = ((bx - ax) / length, (by - ay) / length) if length else (1.0, 0.0)
    nx, ny = -uy, ux
    corners = [
        (px + along * ux + side * nx, py + along * uy + side * ny)
        for (px, py), along, side in (
            ((ax, ay), -radius, -radius),
            ((bx, by), radius, -radius),
            ((bx, by), radius, radius),
            ((ax, ay), -radius, radius),
        )
    ]
    return corners + corners[:1]


def _build_geo_lines(
    game: Game, mission_data: MissionData, flight: FlightData
) -> list[dict[str, Any]]:
    """The boundary with red on L1, then the working-area box, then tanker
    boxes, to L4.

    A box keeps all five points and the boundary takes what is left, so three
    boxes thin the boundary to 10 points rather than cost a box a corner.
    """
    options = flight.dtc_options
    line_sets: list[tuple[str, list[tuple[float, float]]]] = []
    work: list[tuple[str, list[tuple[float, float]]]] = []
    work_corners = _work_box(flight) if options.flot_and_zones else None
    if work_corners is not None:
        work.append((WORK_BOX_NOTES[flight.flight_type], work_corners))
    boxes = work + (
        support_boxes(mission_data, MAX_GEO_LINE_SETS - 1 - len(work), flight)
        if options.friendly_orbits
        else []
    )
    if options.flot_and_zones:
        boundary_budget = MAX_GEO_POINTS - len(boxes) * SUPPORT_BOX_POINTS
        if boundary_budget >= 2:
            line_sets.extend(red_land_boundary(game, 1, boundary_budget))
    line_sets.extend(boxes)
    geo_points: list[dict[str, Any]] = []
    for set_index, (name, points) in enumerate(line_sets[:MAX_GEO_LINE_SETS]):
        flags = {f"L{i}": i == set_index + 1 for i in range(1, 5)}
        for x, y in points:
            if len(geo_points) >= MAX_GEO_POINTS:
                return geo_points
            number = len(geo_points) + 1
            entry: dict[str, Any] = {
                "number": number,
                "id": f"GEO_LINES{30 + number}",
                "x": x,
                "y": y,
                "alt": 0,
                "note": name,
            }
            entry.update(flags)
            geo_points.append(entry)
    return geo_points


def _build_threat_pts(flight: FlightData, game: Game) -> list[dict[str, Any]]:
    threats: list[dict[str, Any]] = []
    for site in known_enemy_threat_sites(game)[:MAX_THREAT_POINTS]:
        number = len(threats) + 1
        threats.append(
            {
                "number": number,
                "id": f"THREAT_PTS{55 + number}",
                "x": site.x,
                "y": site.y,
                "threatName": "Custom",
                "radius": site.range_m,
                "alt": _CUSTOM_THREAT_ALT,
                "elev": 0,
                "text": site.label,
                "ring": True,
                "def_num": 1,
            }
        )
    return threats


def build_viper_cartridge(
    flight: FlightData, mission_data: MissionData, game: Game, name: str
) -> DtcCartridge:
    terrain = game.theater.terrain.name
    options = flight.dtc_options
    data: dict[str, Any] = {
        "type": VIPER_UNIT_TYPE,
        "name": name,
        "terrain": terrain,
    }
    # A section the planner turned off is omitted entirely so the jet's own
    # defaults stand.
    if (
        options.friendly_orbits
        or options.flot_and_zones
        or options.threat_rings
        or options.destinations
    ):
        data["MPD"] = {
            "terrain": terrain,
            "mirror_NAV_PTS": True,
            "NAV_PTS": [],
            "mirror_GEO_LINES": False,
            "GEO_LINES": _build_geo_lines(game, mission_data, flight),
            "mirror_THREAT_PTS": False,
            "THREAT_PTS": (
                _build_threat_pts(flight, game) if options.threat_rings else []
            ),
            "mirror_DEST": False,
            "DEST": _build_dest(flight, game) if options.destinations else [],
        }
    return DtcCartridge(
        name=name, unit_type=VIPER_UNIT_TYPE, terrain=terrain, data=data
    )
