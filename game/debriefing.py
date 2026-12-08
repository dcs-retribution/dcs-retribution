from __future__ import annotations

import itertools
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from typing import (
    Any,
    Dict,
    Iterator,
    List,
    Optional,
    TYPE_CHECKING,
    Union,
)
from uuid import UUID

from game.dcs.aircrafttype import AircraftType
from game.dcs.groundunittype import GroundUnitType
from game.collateral import CollateralResult, parse_collateral_records
from game.theater import Airfield, ControlPoint, Player

if TYPE_CHECKING:
    from game import Game
    from game.ato.flight import Flight
    from game.sim.simulationresults import SimulationResults
    from game.transfers import CargoShip
    from game.unitmap import (
        AirliftUnits,
        ConvoyUnit,
        FlyingUnit,
        FrontLineUnit,
        TheaterUnitMapping,
        UnitMap,
        SceneryObjectMapping,
    )

DEBRIEFING_LOG_EXTENSION = "log"


def _recon_reporting_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    """Extract the additive Recon/KICAS reporting payload defensively.

    Missing (old payloads), non-dict, or malformed values yield no records
    rather than an error: debrief processing must never corrupt old saves.
    """

    def raw_list(key: str) -> List[Any]:
        payload = data.get("recon_reporting")
        if not isinstance(payload, dict):
            return []
        entries = payload.get(key)
        return entries if isinstance(entries, list) else []

    return {
        "reports": raw_list("reports"),
        "targeted_sorties": raw_list("targeted_sorties"),
    }


@dataclass(frozen=True)
class AirLosses:
    player: list[FlyingUnit]
    enemy: list[FlyingUnit]

    @property
    def losses(self) -> Iterator[FlyingUnit]:
        return itertools.chain(self.player, self.enemy)

    def by_type(self, player: Player) -> Dict[AircraftType, int]:
        losses_by_type: Dict[AircraftType, int] = defaultdict(int)
        losses = self.player if player.is_blue else self.enemy
        for loss in losses:
            losses_by_type[loss.flight.unit_type] += 1
        return losses_by_type

    def surviving_flight_members(self, flight: Flight) -> int:
        losses = 0
        for loss in self.losses:
            if loss.flight == flight:
                losses += 1
        return flight.count - losses


@dataclass
class GroundLosses:
    player_front_line: List[FrontLineUnit] = field(default_factory=list)
    enemy_front_line: List[FrontLineUnit] = field(default_factory=list)

    player_motorpool: List[FrontLineUnit] = field(default_factory=list)
    enemy_motorpool: List[FrontLineUnit] = field(default_factory=list)

    player_convoy: List[ConvoyUnit] = field(default_factory=list)
    enemy_convoy: List[ConvoyUnit] = field(default_factory=list)

    player_cargo_ships: List[CargoShip] = field(default_factory=list)
    enemy_cargo_ships: List[CargoShip] = field(default_factory=list)

    player_airlifts: List[AirliftUnits] = field(default_factory=list)
    enemy_airlifts: List[AirliftUnits] = field(default_factory=list)

    player_ground_objects: List[TheaterUnitMapping] = field(default_factory=list)
    enemy_ground_objects: List[TheaterUnitMapping] = field(default_factory=list)

    player_scenery: List[SceneryObjectMapping] = field(default_factory=list)
    enemy_scenery: List[SceneryObjectMapping] = field(default_factory=list)

    player_airfields: List[Airfield] = field(default_factory=list)
    enemy_airfields: List[Airfield] = field(default_factory=list)


@dataclass(frozen=True)
class BaseCaptureEvent:
    control_point: ControlPoint
    captured_by_player: Player


#: Sentinel unit type the runtime reports for units no spotting rule has
#: identified. It is a payload contract value, never a real DCS type id.
UNKNOWN_UNIT_TYPE = "unknown"


@dataclass(frozen=True)
class ReportedUnitObservation:
    """One unit of a reported site as resolved through the unit map.

    ``alive`` and ``health_fraction`` are ``None`` when the runtime payload did
    not carry them (unknown), never defaults. ``unit_type`` is the type the
    runtime was allowed to know; ``"unknown"`` means unidentified.
    """

    name: str
    unit_id: int
    unit_type: str
    alive: Optional[bool]
    health_fraction: Optional[float]


@dataclass(frozen=True)
class ReportedSiteReport:
    """A player-submitted site report resolved to campaign identity.

    Units listed here resolved through the unit map to the claimed site.
    Units that did not resolve, or resolved to a different site, are dropped
    (never re-associated by proximity), and a report whose units all fail to
    resolve is not emitted at all.
    """

    site_id: UUID
    position: tuple[float, float]
    reporting_flights: tuple[str, ...]
    units: tuple[ReportedUnitObservation, ...]


@dataclass(frozen=True)
class TargetedSortie:
    """Runtime evidence that a flight actually executed against a site.

    Emitted by the runtime from actual mission participation (AI members flew,
    client members were occupied), never from the editable ATO. The record
    carries the runtime's end-state snapshot of the site when it could sample
    one; ``position`` and ``units`` may be empty/None in payloads from runtime
    versions that could not sample, and the intelligence refresh then only
    moves the freshness stamp.
    """

    group: str
    site_id: UUID
    position: Optional[tuple[float, float]]
    units: tuple[ReportedUnitObservation, ...]


@dataclass(frozen=True)
class SideLossCounts:
    aircraft: int
    front_line: int
    motorpool: int
    convoy: int
    cargo_ships: int
    airlift_cargo: int
    ground_objects: int
    scenery: int
    bases_captured: int
    bases_lost: int
    runways_destroyed: int


@dataclass(frozen=True)
class StateData:
    #: True if the mission ended. If False, the mission exited abnormally.
    mission_ended: bool

    #: Names of aircraft units that were killed during the mission.
    killed_aircraft: List[str]

    #: Names of vehicles, ships or buildings that were killed during the mission.
    killed_ground_units: List[str]

    #: List of descriptions of destroyed statics. Format of each element is a mapping of
    #: the coordinate type ("x", "y", "z", "type", "orientation") to the value.
    destroyed_statics: List[dict[str, Union[float, str]]]

    #: Mangled names of bases that were captured during the mission.
    base_capture_events: List[str]

    #: Raw Recon/KICAS reporting payloads (tk dr-vcrn). Empty for old state
    #: files that predate the key; resolution against the unit map happens in
    #: Debriefing, never here.
    recon_reporting: Dict[str, Any] = field(default_factory=dict)
    collateral: tuple[CollateralResult, ...] = ()

    @classmethod
    def from_json(cls, data: Dict[str, Any], unit_map: UnitMap) -> StateData:
        def clean_unit_list(unit_list: List[Any]) -> List[str]:
            # Cleans list of units in state.json by
            # - Removing duplicates. Airfields emit a new "dead" event every time a bomb
            #   is dropped on them when they've already dead.
            # - Normalise dead map objects (which are ints) to strings. The unit map
            #   only stores strings
            units = set()
            for unit in unit_list:
                units.add(str(unit))
            return list(units)

        killed_aircraft = []
        killed_ground_units = []

        # Process killed units from S_EVENT_UNIT_LOST, S_EVENT_CRASH, S_EVENT_DEAD & S_EVENT_KILL
        # Try to process every event that could indicate a unit was killed, even if it is
        # inefficient and results in duplication as the logic DCS uses to trigger the various
        # event types is not clear and may change over time.
        killed_units = clean_unit_list(
            data.get("unit_lost_events", [])
            + data.get("kill_events", [])
            + data.get("crash_events", [])
            + data.get("dead_events", [])
        )
        for unit in killed_units:  # organize killed units into aircraft vs ground
            if unit_map.flight(unit) is not None:
                killed_aircraft.append(unit)
            else:
                killed_ground_units.append(unit)

        return cls(
            mission_ended=data.get("mission_ended", False),
            killed_aircraft=killed_aircraft,
            killed_ground_units=killed_ground_units,
            destroyed_statics=data.get("destroyed_objects_positions", []),
            base_capture_events=data.get("base_capture_events", []),
            recon_reporting=_recon_reporting_payload(data),
            collateral=parse_collateral_records(
                data.get("recon_reporting", {}).get("collateral")
                if isinstance(data.get("recon_reporting"), dict)
                else None
            ),
        )


class Debriefing:
    def __init__(
        self, state_data: Dict[str, Any], game: Game, unit_map: UnitMap
    ) -> None:
        self.state_data = StateData.from_json(state_data, unit_map)
        self.game = game
        self.unit_map = unit_map

        self.player_country = game.blue.faction.country.name
        self.enemy_country = game.red.faction.country.name

        self.air_losses = self.dead_aircraft()
        self.ground_losses = self.dead_ground_units()
        self.base_captures = self.base_capture_events()
        self.collateral_results = self.state_data.collateral

    def merge_simulation_results(self, results: SimulationResults) -> None:
        for air_loss in results.air_losses:
            if air_loss.flight.squadron.player.is_blue:
                self.air_losses.player.append(air_loss)
            else:
                self.air_losses.enemy.append(air_loss)

    @property
    def front_line_losses(self) -> Iterator[FrontLineUnit]:
        yield from self.ground_losses.player_front_line
        yield from self.ground_losses.enemy_front_line

    @property
    def motorpool_losses(self) -> Iterator[FrontLineUnit]:
        yield from self.ground_losses.player_motorpool
        yield from self.ground_losses.enemy_motorpool

    @property
    def convoy_losses(self) -> Iterator[ConvoyUnit]:
        yield from self.ground_losses.player_convoy
        yield from self.ground_losses.enemy_convoy

    @property
    def cargo_ship_losses(self) -> Iterator[CargoShip]:
        yield from self.ground_losses.player_cargo_ships
        yield from self.ground_losses.enemy_cargo_ships

    @property
    def airlift_losses(self) -> Iterator[AirliftUnits]:
        yield from self.ground_losses.player_airlifts
        yield from self.ground_losses.enemy_airlifts

    @property
    def ground_object_losses(self) -> Iterator[TheaterUnitMapping]:
        yield from self.ground_losses.player_ground_objects
        yield from self.ground_losses.enemy_ground_objects

    @property
    def scenery_object_losses(self) -> Iterator[SceneryObjectMapping]:
        yield from self.ground_losses.player_scenery
        yield from self.ground_losses.enemy_scenery

    @property
    def damaged_runways(self) -> Iterator[Airfield]:
        yield from self.ground_losses.player_airfields
        yield from self.ground_losses.enemy_airfields

    @cached_property
    def _casualties_by_origin(self) -> Dict[ControlPoint, int]:
        # commit_front_line_battle_impact() calls casualty_count() twice per
        # front-line pair; computing this once avoids re-scanning every
        # front-line loss on each call (O(pairs x losses), thousands per mission).
        counts: Dict[ControlPoint, int] = defaultdict(int)
        for loss in self.front_line_losses:
            counts[loss.origin] += 1
        return counts

    def casualty_count(self, control_point: ControlPoint) -> int:
        return self._casualties_by_origin.get(control_point, 0)

    def front_line_losses_by_type(self, player: Player) -> dict[GroundUnitType, int]:
        losses_by_type: dict[GroundUnitType, int] = defaultdict(int)
        if player.is_blue:
            losses = self.ground_losses.player_front_line
        else:
            losses = self.ground_losses.enemy_front_line
        for loss in losses:
            losses_by_type[loss.unit_type] += 1
        return losses_by_type

    def motorpool_losses_by_type(self, player: Player) -> dict[GroundUnitType, int]:
        losses_by_type: dict[GroundUnitType, int] = defaultdict(int)
        if player.is_blue:
            losses = self.ground_losses.player_motorpool
        else:
            losses = self.ground_losses.enemy_motorpool
        for loss in losses:
            losses_by_type[loss.unit_type] += 1
        return losses_by_type

    def convoy_losses_by_type(self, player: Player) -> dict[GroundUnitType, int]:
        losses_by_type: dict[GroundUnitType, int] = defaultdict(int)
        if player.is_blue:
            losses = self.ground_losses.player_convoy
        else:
            losses = self.ground_losses.enemy_convoy
        for loss in losses:
            losses_by_type[loss.unit_type] += 1
        return losses_by_type

    def cargo_ship_losses_by_type(self, player: Player) -> dict[GroundUnitType, int]:
        losses_by_type: dict[GroundUnitType, int] = defaultdict(int)
        if player.is_blue:
            ships = self.ground_losses.player_cargo_ships
        else:
            ships = self.ground_losses.enemy_cargo_ships
        for ship in ships:
            for unit_type, count in ship.units.items():
                losses_by_type[unit_type] += count
        return losses_by_type

    def airlift_losses_by_type(self, player: Player) -> dict[GroundUnitType, int]:
        losses_by_type: dict[GroundUnitType, int] = defaultdict(int)
        if player.is_blue:
            losses = self.ground_losses.player_airlifts
        else:
            losses = self.ground_losses.enemy_airlifts
        for loss in losses:
            for unit_type in loss.cargo:
                losses_by_type[unit_type] += 1
        return losses_by_type

    def ground_object_losses_by_type(self, player: Player) -> Dict[str, int]:
        losses_by_type: Dict[str, int] = defaultdict(int)
        if player.is_blue:
            losses = self.ground_losses.player_ground_objects
        else:
            losses = self.ground_losses.enemy_ground_objects
        for loss in losses:
            losses_by_type[loss.theater_unit.type.id] += 1
        return losses_by_type

    def scenery_losses_by_type(self, player: Player) -> Dict[str, int]:
        losses_by_type: Dict[str, int] = defaultdict(int)
        if player.is_blue:
            losses = self.ground_losses.player_scenery
        else:
            losses = self.ground_losses.enemy_scenery
        for loss in losses:
            losses_by_type[loss.trigger_zone.name] += 1
        return losses_by_type

    def loss_counts(self, player: Player) -> SideLossCounts:
        gl = self.ground_losses
        if player.is_blue:
            air = self.air_losses.player
            front_line = gl.player_front_line
            motorpool = gl.player_motorpool
            convoy = gl.player_convoy
            cargo_ships = gl.player_cargo_ships
            airlifts = gl.player_airlifts
            ground_objects = gl.player_ground_objects
            scenery = gl.player_scenery
            airfields = gl.player_airfields
        else:
            air = self.air_losses.enemy
            front_line = gl.enemy_front_line
            motorpool = gl.enemy_motorpool
            convoy = gl.enemy_convoy
            cargo_ships = gl.enemy_cargo_ships
            airlifts = gl.enemy_airlifts
            ground_objects = gl.enemy_ground_objects
            scenery = gl.enemy_scenery
            airfields = gl.enemy_airfields
        return SideLossCounts(
            aircraft=len(air),
            front_line=len(front_line),
            motorpool=len(motorpool),
            convoy=len(convoy),
            cargo_ships=len(cargo_ships),
            airlift_cargo=sum(len(loss.cargo) for loss in airlifts),
            ground_objects=len(ground_objects),
            scenery=len(scenery),
            bases_captured=sum(
                1
                for capture in self.base_captures
                if capture.captured_by_player == player
            ),
            bases_lost=sum(
                1
                for capture in self.base_captures
                if capture.captured_by_player == player.opponent
            ),
            runways_destroyed=len(airfields),
        )

    def dead_aircraft(self) -> AirLosses:
        player_losses = []
        enemy_losses = []
        for unit_name in self.state_data.killed_aircraft:
            aircraft = self.unit_map.flight(unit_name)
            if aircraft is None:
                logging.error(f"Could not find Flight matching {unit_name}")
                continue
            if aircraft.flight.departure.captured.is_blue:
                player_losses.append(aircraft)
            else:
                enemy_losses.append(aircraft)
        return AirLosses(player_losses, enemy_losses)

    def dead_ground_units(self) -> GroundLosses:
        losses = GroundLosses()
        untracked: List[str] = []
        for unit_name in self.state_data.killed_ground_units:
            front_line_unit = self.unit_map.front_line_unit(unit_name)
            if front_line_unit is not None:
                if front_line_unit.origin.captured.is_blue:
                    losses.player_front_line.append(front_line_unit)
                else:
                    losses.enemy_front_line.append(front_line_unit)
                continue

            motorpool_unit = self.unit_map.motorpool_unit(unit_name)
            if motorpool_unit is not None:
                if motorpool_unit.origin.captured.is_blue:
                    losses.player_motorpool.append(motorpool_unit)
                else:
                    losses.enemy_motorpool.append(motorpool_unit)
                continue

            convoy_unit = self.unit_map.convoy_unit(unit_name)
            if convoy_unit is not None:
                if convoy_unit.convoy.player_owned.is_blue:
                    losses.player_convoy.append(convoy_unit)
                else:
                    losses.enemy_convoy.append(convoy_unit)
                continue

            cargo_ship = self.unit_map.cargo_ship(unit_name)
            if cargo_ship is not None:
                if cargo_ship.player_owned.is_blue:
                    losses.player_cargo_ships.append(cargo_ship)
                else:
                    losses.enemy_cargo_ships.append(cargo_ship)
                continue

            ground_object = self.unit_map.theater_units(unit_name)
            if ground_object is not None:
                if ground_object.theater_unit.ground_object.is_friendly(
                    to_player=Player.BLUE
                ):
                    losses.player_ground_objects.append(ground_object)
                else:
                    losses.enemy_ground_objects.append(ground_object)
                continue

            scenery_object = self.unit_map.scenery_object(unit_name)
            # Try appending object to the name, because we do this for building statics.
            if scenery_object is not None:
                if scenery_object.ground_unit.ground_object.is_friendly(
                    to_player=Player.BLUE
                ):
                    losses.player_scenery.append(scenery_object)
                else:
                    losses.enemy_scenery.append(scenery_object)
                continue

            airfield = self.unit_map.airfield(unit_name)
            if airfield is not None:
                if airfield.captured.is_blue:
                    losses.player_airfields.append(airfield)
                elif airfield.captured.is_red:
                    losses.enemy_airfields.append(airfield)
                continue

            # We don't track infantry or map/scenery objects, so a mission can
            # end with thousands of these unclaimed deaths. Collect them and log
            # one summary instead of a line each: per-unit logging here floods
            # the handlers (a file stat + flush per line, plus the log-window UI
            # hook) and froze the debrief for ~20s on busy missions.
            untracked.append(unit_name)

        if untracked:
            logging.debug(
                "%d untracked ground unit deaths had no effect (untracked "
                "infantry or map/scenery objects). First few: %s",
                len(untracked),
                ", ".join(untracked[:10]),
            )

        for unit_name in self.state_data.killed_aircraft:
            airlift_unit = self.unit_map.airlift_unit(unit_name)
            if airlift_unit is not None:
                if airlift_unit.transfer.player.is_blue:
                    losses.player_airlifts.append(airlift_unit)
                else:
                    losses.enemy_airlifts.append(airlift_unit)
                continue

        return losses

    def base_capture_events(self) -> List[BaseCaptureEvent]:
        """Keeps only the last instance of a base capture event for each base ID."""
        blue_coalition_id = 2
        seen = set()
        captures = []
        for capture in reversed(self.state_data.base_capture_events):
            # The ID string in the JSON file will be the UUID generated from retribution
            cp_id, new_owner_id_str, _name = capture.split("||")

            # Only the most recent capture event matters.
            if cp_id in seen:
                continue
            seen.add(cp_id)

            try:
                control_point = self.game.theater.find_control_point_by_id(UUID(cp_id))
            except (KeyError, ValueError):
                # Captured base is not a part of the campaign. This happens when neutral
                # bases are near the conflict. Nothing to do.
                continue
            if int(new_owner_id_str) == blue_coalition_id:
                captured_by_player = Player.BLUE
            else:
                captured_by_player = Player.RED
            if control_point.is_friendly(to_player=captured_by_player):
                # Base is currently friendly to the new owner. Was captured and
                # recaptured in the same mission. Nothing to do.
                continue

            captures.append(BaseCaptureEvent(control_point, captured_by_player))
        return captures

    @staticmethod
    def _recon_float(value: Any) -> Optional[float]:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        return None

    def _resolve_recon_units(
        self, site_id: UUID, units_raw: Any
    ) -> tuple[ReportedUnitObservation, ...]:
        """Resolve reported unit entries through the authoritative unit map.

        Units that did not resolve, or resolved to a different site than the
        payload claims, are dropped - never re-associated by proximity. Types
        the runtime could not identify are carried as ``"unknown"``; the
        intelligence integration keeps the previously reported type if one
        exists.
        """
        if not isinstance(units_raw, list):
            return ()
        resolved: List[ReportedUnitObservation] = []
        for unit_raw in units_raw:
            if not isinstance(unit_raw, dict):
                continue
            name = unit_raw.get("name")
            if not isinstance(name, str):
                continue
            mapping = self.unit_map.theater_units(name)
            if mapping is None:
                # Not a unit this campaign generated: drop it rather than
                # guessing a site for it.
                continue
            theater_unit = mapping.theater_unit
            if theater_unit.ground_object.id != site_id:
                # Resolved to a different site than claimed: the payload may be
                # stale or tampered. The unit map is authoritative.
                continue
            alive = unit_raw.get("alive")
            if not isinstance(alive, bool):
                alive = None
            health = self._recon_float(unit_raw.get("health"))
            unit_type = unit_raw.get("type")
            if not isinstance(unit_type, str) or not unit_type:
                unit_type = theater_unit.type.id
            resolved.append(
                ReportedUnitObservation(
                    name=name,
                    unit_id=theater_unit.id,
                    unit_type=unit_type,
                    alive=alive,
                    health_fraction=health,
                )
            )
        return tuple(resolved)

    def _resolve_recon_report(self, raw: Any) -> Optional[ReportedSiteReport]:
        if not isinstance(raw, dict):
            return None
        site_str = raw.get("site")
        if not isinstance(site_str, str):
            return None
        try:
            site_id = UUID(site_str)
        except ValueError:
            logging.error(f"Ignoring recon report with malformed site id {site_str}")
            return None

        x = self._recon_float(raw.get("x"))
        z = self._recon_float(raw.get("z"))
        if x is None or z is None:
            logging.error(f"Ignoring recon report for {site_str} with missing position")
            return None

        flights_raw = raw.get("flights")
        flights = (
            tuple(f for f in flights_raw if isinstance(f, str))
            if isinstance(flights_raw, list)
            else ()
        )

        resolved_units = self._resolve_recon_units(site_id, raw.get("units"))
        if not resolved_units:
            logging.error(
                f"Ignoring recon report for {site_str}: no units resolved to it"
            )
            return None
        return ReportedSiteReport(
            site_id=site_id,
            position=(x, z),
            reporting_flights=flights,
            units=resolved_units,
        )

    def recon_site_reports(self) -> List[ReportedSiteReport]:
        """Player-submitted site reports resolved to campaign identity."""
        reports = []
        for raw in self.state_data.recon_reporting.get("reports", []):
            report = self._resolve_recon_report(raw)
            if report is not None:
                reports.append(report)
        return reports

    def targeted_sorties(self) -> List[TargetedSortie]:
        """Executed targeted-sortie participation records from the runtime.

        Records keep their resolved end-state units; a record whose units do
        not resolve (stale or minimal payload) is still returned, and the
        intelligence integration refreshes only the freshness stamp for it.
        """
        sorties = []
        for raw in self.state_data.recon_reporting.get("targeted_sorties", []):
            if not isinstance(raw, dict):
                continue
            group = raw.get("group")
            site_str = raw.get("site")
            if not isinstance(group, str) or not isinstance(site_str, str):
                continue
            try:
                site_id = UUID(site_str)
            except ValueError:
                logging.error(
                    f"Ignoring targeted sortie record with malformed site id "
                    f"{site_str}"
                )
                continue
            x = self._recon_float(raw.get("x"))
            z = self._recon_float(raw.get("z"))
            position = None if x is None or z is None else (x, z)
            sorties.append(
                TargetedSortie(
                    group=group,
                    site_id=site_id,
                    position=position,
                    units=self._resolve_recon_units(site_id, raw.get("units")),
                )
            )
        return sorties
