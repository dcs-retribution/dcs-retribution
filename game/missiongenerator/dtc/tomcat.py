"""F-14B(U) DTC cartridge builder.

Sections emitted (schema mined from ``CoreMods/aircraft/F14/DTC``):

* ``NAV`` -- flight plan 1's lines and additional points: the front line and the
  tanker boxes as plot lines; the bullseye, the divert, the field a CAP covers,
  the flight's own orbit, the tanker/AEW&C orbits and enemy SAM sites as points.
  Plan 1's waypoints are the mission's own route, which the editor locks.
* ``TIS`` -- the package's other flights in the send-to list.
* ``JDAM`` -- empty slots. A pre-planned target needs its ground elevation, which
  the generator has no source for.
* ``CMDS`` -- the module's stock table.

All four sections are always written: the descriptor's ``setData`` ends by
indexing every one of them, and the import fails part way when one is missing.
A section that is switched off carries the editor's reset state.

The plain F-14B and the F-14As read no cartridge.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from dcs.mapping import Point

from game.ato.flighttype import FlightType
from game.ato.flightwaypointtype import FlightWaypointType
from game.missiongenerator.dtc.cartridge import DtcCartridge
from game.missiongenerator.dtc.common import (
    known_enemy_threat_sites,
    own_orbit_track,
    red_land_boundary,
    sanitize_short_name,
    support_boxes,
    support_tracks,
)

if TYPE_CHECKING:
    from game import Game
    from game.missiongenerator.aircraft.flightdata import FlightData
    from game.missiongenerator.missiondata import MissionData

TOMCAT_UNIT_TYPE = "F-14BU"

#: The ``DtcOptions`` sections this cartridge can carry, as the DTC tab names them.
TOMCAT_SECTIONS = {
    "comms": "Datalink send-to list (TIS)",
    "nav_aids": "Bullseye, divert and defended points",
    "flot_and_zones": "Front line",
    "friendly_orbits": "Own, tanker and AWACS orbits",
    "threat_rings": "Enemy SAM sites",
}

MAX_PLANS = 12
MAX_LINES = 4
MAX_LINE_POINTS = 9
#: Two each, so a long front still leaves room for the tankers.
MAX_BOUNDARY_LINES = 2
MAX_SUPPORT_BOXES = MAX_LINES - MAX_BOUNDARY_LINES
#: The descriptor's ``NAV_MAX_TOTAL_REFS``.
MAX_ADDITIONAL_POINTS = 20
#: Waypoints, line points and additional points share this per plan.
MAX_PLAN_POINTS = 50
POINT_NAME_LEN = 8
CARTRIDGE_NAME_LEN = 16
TIS_CALLSIGN_LEN = 6

JDAM_STATIONS = 4
JDAM_TARGETS_PER_STATION = 8

#: The jet types a point by the end of its name, and holds one of each: the
#: bullseye reference, the destination, the defended point and the hostile area.
BULLSEYE_CODE = "XB"
DIVERT_CODE = "XD"
DEFENDED_CODE = "XDP"
HOSTILE_CODE = "XHA"


def _dispenser(
    burst: int, interval: float, salvo: int, salvo_interval: float
) -> dict[str, Any]:
    return {
        "BurstQuantity": burst,
        "BurstInterval": interval,
        "SalvoQuantity": salvo,
        "SalvoInterval": salvo_interval,
    }


_NO_DISPENSE = _dispenser(0, 0, 0, 0)


def _program(
    priority: int, chaff: dict[str, Any], flare: dict[str, Any]
) -> dict[str, Any]:
    return {
        "Priority": priority,
        "Chaff": chaff,
        "Flare": flare,
        "Other1": dict(_NO_DISPENSE),
        "Other2": dict(_NO_DISPENSE),
    }


#: The descriptor's ``CMDS`` table, as the editor serializes it for an untouched
#: cartridge. ED's tuning, carried so ``init_CMDS`` has something to read -- not
#: a place for campaign values.
_CMDS_DEFAULTS: dict[str, Any] = {
    "CMDSBingoSettings": {
        "ChaffNum": 10,
        "FlaresNum": 10,
        "Other1Num": 0,
        "Other2Num": 0,
    },
    "CMDSAutoPrograms": {
        "SAM": {"Program": 5, "Threshold": 3},
        "AAA": {"Program": 2, "Threshold": 2},
        "Aircraft": {"Program": 4, "Threshold": 3},
        "Naval": {"Program": 5, "Threshold": 3},
        "Unknown": {"Program": 4, "Threshold": 3},
    },
    "CMDSAutoOverrides": [],
    "CMDSProgramSettings": {
        "PROG_1": _program(2, _dispenser(2, 0.2, 8, 1), _dispenser(2, 0.5, 8, 1)),
        "PROG_2": _program(0, _dispenser(3, 0.25, 3, 2), _dispenser(1, 1, 1, 1)),
        "PROG_3": _program(0, _dispenser(1, 1, 1, 1), _dispenser(2, 0.5, 4, 3)),
        "PROG_4": _program(0, _dispenser(2, 0.25, 4, 3), _dispenser(1, 1, 4, 3)),
        "PROG_5": _program(1, _dispenser(4, 0.2, 4, 2), _dispenser(1, 1, 2, 2)),
        "PROG_6": _program(1, _dispenser(1, 1, 2, 2), _dispenser(2, 0.5, 6, 2)),
        "PROG_7": _program(0, _dispenser(1, 1, 1, 1), _dispenser(1, 1, 1, 1)),
        "PROG_8": _program(0, _dispenser(1, 1, 1, 1), _dispenser(1, 1, 1, 1)),
    },
}


def _point(game: Game, x: float, y: float) -> dict[str, Any]:
    """A plotted point. The editor writes both coordinate pairs."""
    latlng = Point(x, y, game.theater.terrain).latlng()
    return {"x": x, "y": y, "lat": latlng.lat, "lon": latlng.lng, "elev": 0}


def _name(label: str, code: str = "") -> str:
    """``BATUMIXD``: the label gives way, never the code the jet reads."""
    return sanitize_short_name(label, POINT_NAME_LEN - len(code)) + code


def _number_duplicates(points: list[dict[str, Any]]) -> None:
    """Three tankers named ARCO become ARCO1, ARCO2 and ARCO3."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for point in points:
        groups.setdefault(point["name"], []).append(point)
    for name, members in groups.items():
        if len(members) < 2:
            continue
        for index, point in enumerate(members, start=1):
            digits = str(index)
            point["name"] = name[: POINT_NAME_LEN - len(digits)] + digits


def _additional_points(
    flight: FlightData, mission_data: MissionData, game: Game
) -> list[dict[str, Any]]:
    options = flight.dtc_options
    named: list[tuple[str, float, float]] = []
    if options.nav_aids:
        for waypoint in flight.waypoints:
            position = waypoint.position
            if waypoint.waypoint_type is FlightWaypointType.BULLSEYE:
                named.append((_name("BULLS", BULLSEYE_CODE), position.x, position.y))
            elif waypoint.waypoint_type is FlightWaypointType.DIVERT:
                field = flight.divert.airfield_name if flight.divert else "DIVERT"
                named.append((_name(field, DIVERT_CODE), position.x, position.y))
        if flight.flight_type in (FlightType.BARCAP, FlightType.TARCAP):
            target = flight.package.target
            named.append(
                (
                    _name(target.name, DEFENDED_CODE),
                    target.position.x,
                    target.position.y,
                )
            )
    if options.friendly_orbits:
        own = own_orbit_track(flight)
        for track in ([own] if own else []) + support_tracks(mission_data):
            named.append((_name(track.callsign), *track.center))
    if options.threat_rings:
        for index, site in enumerate(known_enemy_threat_sites(game)):
            label = f"SA{site.label}" if site.label.isdigit() else site.label
            # The longest-range site is the hostile area: the jet sets its
            # threat axis from the bullseye to that point.
            code = HOSTILE_CODE if index == 0 else ""
            named.append((_name(label, code), site.x, site.y))
    points = [
        {"name": name, **_point(game, x, y)}
        for name, x, y in named[:MAX_ADDITIONAL_POINTS]
    ]
    _number_duplicates(points)
    return points


def _lines(
    flight: FlightData, mission_data: MissionData, game: Game
) -> list[dict[str, Any]]:
    """The front line as open lines, then each tanker orbit as a closed one."""
    options = flight.dtc_options
    lines: list[dict[str, Any]] = []
    if options.flot_and_zones:
        for _, segment in red_land_boundary(game, MAX_BOUNDARY_LINES, MAX_LINE_POINTS):
            lines.append(
                {"points": [_point(game, x, y) for x, y in segment], "closed": False}
            )
    if options.friendly_orbits:
        for _, box in support_boxes(mission_data, MAX_SUPPORT_BOXES, flight):
            # The jet closes the line, so the repeated corner is dropped.
            lines.append(
                {"points": [_point(game, x, y) for x, y in box[:-1]], "closed": True}
            )
    return lines


def _empty_plan() -> dict[str, Any]:
    return {
        "name": "",
        "waypoints": [],
        "lines": [],
        "additional_points": [],
        "route_as_line": False,
    }


def _build_nav(
    flight: FlightData, mission_data: MissionData, game: Game
) -> list[dict[str, Any]]:
    plans = [_empty_plan() for _ in range(MAX_PLANS)]
    lines = _lines(flight, mission_data, game)
    points = _additional_points(flight, mission_data, game)
    # A closed line spends one more point on its closing corner.
    used = len(flight.route) + sum(
        len(line["points"]) + int(line["closed"]) for line in lines
    )
    plans[0]["lines"] = lines
    plans[0]["additional_points"] = points[: max(0, MAX_PLAN_POINTS - used)]
    return plans


def _empty_jdam_target() -> dict[str, Any]:
    """The editor's unused slot; the LAR numbers are its 20,000 ft, 450 kt ones."""
    return {
        "name": "",
        "elev": 0,
        "attack_heading": 0.0,
        "has_impact_heading": False,
        "impact_heading": 0,
        "has_impact_angle": False,
        "impact_angle": 65,
        "active": False,
        "drop_alt": 20000,
        "drop_spd": 450,
        "lar_rmin_nmi": 1.571,
        "lar_rmax_nmi": 7.251,
        "lar_half_angle_deg": 44.98,
    }


def _build_tis(flight: FlightData, mission_data: MissionData) -> dict[str, Any]:
    """The package's other flights, so the RIO can pass tracks without typing a
    callsign in. The module adds the flight's own wingmen."""
    send_to: list[str] = []
    if flight.dtc_options.comms:
        for other in mission_data.flights:
            if other is flight or other.package is not flight.package:
                continue
            callsign = sanitize_short_name(other.callsign, TIS_CALLSIGN_LEN)
            padded = callsign.ljust(TIS_CALLSIGN_LEN)
            if callsign and padded not in send_to:
                send_to.append(padded)
    return {
        "use_mission_callsign": True,
        "own_callsign": " " * TIS_CALLSIGN_LEN,
        "add_wingmen_to_list": True,
        "send_to_callsigns": send_to,
    }


def build_tomcat_cartridge(
    flight: FlightData, mission_data: MissionData, game: Game, name: str
) -> DtcCartridge:
    data: dict[str, Any] = {
        "type": TOMCAT_UNIT_TYPE,
        "name": name,
        # The label the CDNU shows for the loaded cartridge.
        "cartridge_name": sanitize_short_name(flight.callsign, CARTRIDGE_NAME_LEN),
        "NAV": _build_nav(flight, mission_data, game),
        "JDAM": {
            "stations": [
                {
                    "targets": [
                        _empty_jdam_target() for _ in range(JDAM_TARGETS_PER_STATION)
                    ]
                }
                for _ in range(JDAM_STATIONS)
            ]
        },
        "TIS": _build_tis(flight, mission_data),
        "CMDS": _CMDS_DEFAULTS,
    }
    return DtcCartridge(
        name=name,
        unit_type=TOMCAT_UNIT_TYPE,
        terrain=game.theater.terrain.name,
        data=data,
    )
