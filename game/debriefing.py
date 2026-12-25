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
from game.theater import Airfield, ControlPoint, Player

if TYPE_CHECKING:
    from dcs.mapping import Point
    from game import Game
    from game.ato.flight import Flight
    from game.squadrons.csarservice import CapturedPilot
    from game.squadrons.downedpilot import DownedPilot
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
    pilots_rescued: int


@dataclass(frozen=True)
class RescuedPilot:
    """A downed pilot recovered by CSAR during this mission."""

    name: str
    aircraft: str
    squadron: str
    player: Player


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

    #: Maps an aircraft unit name to the (x, z) DCS-world position where its pilot
    #: came down, for pilots that ejected during the mission.
    ejections: Dict[str, tuple[float, float]]

    #: UUID strings of downed pilots confirmed rescued in-mission by Ops.CSAR.
    rescued_pilot_ids: List[str]

    #: Rescues of pilots who ejected this same mission, mapping the downed pilot
    #: UUID to the aircraft unit name the person ejected from. Absent for
    #: preplaced survivors and for older state files.
    rescued_ejectees: Dict[str, str]

    #: Unit names of recorded ejections, even those without a usable position.
    ejected_unit_names: set[str] = field(default_factory=set)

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

        ejections: Dict[str, tuple[float, float]] = {}
        # Unit names of recorded ejections, kept even when the exporter could
        # not read a position for the event: delivery attribution is matched
        # by name, and a confirmed delivery must not be discarded because the
        # aircraft's coordinates were unavailable at the moment it ejected.
        ejected_unit_names: set[str] = set()
        for event in data.get("ejection_events", []):
            try:
                unit = str(event["unit"])
                ejected_unit_names.add(unit)
            except (KeyError, TypeError, ValueError):
                logging.warning("Ignoring malformed ejection event: %s", event)
                continue
            try:
                ejections[unit] = (float(event["x"]), float(event["z"]))
            except (KeyError, TypeError, ValueError):
                logging.warning(
                    "Ejection of %s has no usable position; rescue attribution "
                    "still works, but no downed pilot can be placed from it.",
                    unit,
                )

        rescued_ejectees: Dict[str, str] = {}
        for detail in data.get("csar_rescued_details", []):
            try:
                uuid = str(detail["uuid"])
                ejectee = str(detail["ejectee"])
            except (KeyError, TypeError, ValueError):
                logging.warning("Ignoring malformed rescue detail: %s", detail)
                continue
            rescued_ejectees[uuid] = ejectee

        return cls(
            mission_ended=data.get("mission_ended", False),
            killed_aircraft=killed_aircraft,
            killed_ground_units=killed_ground_units,
            destroyed_statics=data.get("destroyed_objects_positions", []),
            base_capture_events=data.get("base_capture_events", []),
            ejections=ejections,
            ejected_unit_names=ejected_unit_names,
            rescued_pilot_ids=[str(x) for x in data.get("csar_rescued", [])],
            rescued_ejectees=rescued_ejectees,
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
        self.ejected_pilot_positions = self._ejected_pilot_positions()
        #: Downed pilots recovered this mission, keyed by their DownedPilot id so
        #: repeated state.json polls (and the AI-flight fallback added later by
        #: MissionResultsProcessor) can't double-count the same rescue.
        self.rescued_pilots: Dict[UUID, RescuedPilot] = {}
        self._collect_reported_rescues()

    def _collect_reported_rescues(self) -> None:
        """Records rescues confirmed in-mission and reported via state.json."""
        reported = self.state_data.rescued_pilot_ids
        if not reported:
            return
        for uuid_str in reported:
            try:
                downed = self.game.db.downed_pilots.get(UUID(uuid_str))
            except ValueError:
                logging.warning(
                    "Mission reported a rescued pilot id that isn't a UUID: %r. "
                    "The rescue will not be credited.",
                    uuid_str,
                )
                continue
            except KeyError:
                # Expected once the results have been committed, since committing
                # a rescue removes the pilot from the database. Anything else
                # means the mission and the campaign disagree about who was down,
                # which would silently lose a rescue, so say so.
                logging.info(
                    "Mission reported rescued pilot %s, who is not (or no longer) "
                    "a tracked downed pilot. Not credited.",
                    uuid_str,
                )
                continue
            self.record_rescue(downed)
        logging.info(
            "Mission reported %d rescued pilot(s); %d credited.",
            len(reported),
            len(self.rescued_pilots),
        )

    def record_rescue(self, downed: DownedPilot) -> None:
        """Records a downed pilot as rescued for reporting purposes.

        Idempotent: the same pilot may be reported by both the in-mission
        Ops.CSAR result and the AI-flight fallback in the results processor.
        """
        self.rescued_pilots[downed.id] = RescuedPilot(
            name=downed.pilot.name,
            aircraft=downed.aircraft_name,
            squadron=str(downed.squadron),
            player=downed.player,
        )

    def rescued_pilots_for(self, player: Player) -> list[RescuedPilot]:
        return [p for p in self.rescued_pilots.values() if p.player == player]

    def captured_pilots_for(self, player: Player) -> list[CapturedPilot]:
        """Pilots taken prisoner this turn.

        Read from the game rather than stored here, because captures also happen
        while the turn advances -- after results are committed but before the
        debriefing is shown -- and this is evaluated when the window is drawn.
        """
        return [p for p in self.game.pilots_captured_this_turn if p.player == player]

    def _ejected_pilot_positions(self) -> Dict[int, "Point"]:
        """Maps ``id(pilot)`` to the world position where they came down.

        Resolved from the ejection unit names in the same way :meth:`dead_aircraft`
        resolves killed aircraft, so the loss-processing code can look up an
        ejection by the pilot object it already has in hand.
        """
        from dcs.mapping import Point

        positions: Dict[int, Point] = {}
        terrain = self.game.theater.terrain
        for unit_name, (x, z) in self.state_data.ejections.items():
            flying_unit = self.unit_map.flight(unit_name)
            if flying_unit is None or flying_unit.pilot is None:
                continue
            positions[id(flying_unit.pilot)] = Point(x, z, terrain)
        return positions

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
            pilots_rescued=len(self.rescued_pilots_for(player)),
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
