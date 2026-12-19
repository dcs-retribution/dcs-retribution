from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import dcs.lua
from dcs import Mission, Point
from dcs.coalition import Coalition
from dcs.countries import country_dict
from dcs.point import MovingPoint
from dcs.task import OptReactOnThreat, SetImmortalCommand, SetInvisibleCommand
from dcs.terrain import Airport
from dcs.unit import Static
from dcs.unitgroup import Group
from dcs.vehicles import Unarmed

from game.atcdata import AtcData
from game.ato.flighttype import FlightType
from game.dcs.beacons import Beacons
from game.dcs.helpers import unit_type_from_name
from game.missiongenerator.aircraft.aircraftgenerator import (
    AircraftGenerator,
)
from game.missiongenerator.countryassigner import CountryAssigner
from game.naming import namegen
from game.spatialindex import LiveUnitIndex
from game.radio.radios import RadioFrequency, RadioRegistry, MHz
from game.radio.tacan import TacanRegistry
from game.theater import Airfield
from game.theater.bullseye import Bullseye
from game.unitmap import UnitMap
from .briefinggenerator import BriefingGenerator, MissionInfoGenerator
from .cargoshipgenerator import CargoShipGenerator
from .convoygenerator import ConvoyGenerator
from .drawingsgenerator import DrawingsGenerator
from .environmentgenerator import EnvironmentGenerator
from .flotgenerator import FlotGenerator
from .forcedoptionsgenerator import ForcedOptionsGenerator
from .frontlineconflictdescription import FrontLineConflictDescription
from .kneeboard import KneeboardGenerator
from .luagenerator import LuaGenerator
from .missiondata import MissionData
from .rebelliongenerator import RebellionGenerator
from .motorpoolpopulator import MotorpoolPopulator
from .tgogenerator import TgoGenerator
from .triggergenerator import TriggerGenerator
from .visualsgenerator import VisualsGenerator
from ..radio.TacanContainer import TacanContainer
from ..radio.datalink import DataLinkRegistry

if TYPE_CHECKING:
    from game import Game

CARCASS_SUPPRESS_RADIUS_M = 5.0


class MissionGenerator:
    def __init__(self, game: Game, time: datetime) -> None:
        self.game = game
        self.time = time
        self.mission = Mission(game.theater.terrain)
        self.unit_map = UnitMap()

        self.mission_data = MissionData()

        self.radio_registry = RadioRegistry()
        self.tacan_registry = TacanRegistry()
        self.datalink_registry = DataLinkRegistry()

        self.generation_started = False

        # Resolves the DCS country each squadron's units spawn under so that
        # mixed-nation (CJTF) sides get nation-specific voiceovers/comms (#627).
        self.country_assigner = CountryAssigner(self.game)
        self.p_country = self.country_assigner.primary_blue
        self.e_country = self.country_assigner.primary_red

        with open("resources/default_options.lua", "r", encoding="utf-8") as f:
            options = dcs.lua.loads(f.read())["options"]
            ext_view = game.settings.external_views_allowed
            options["miscellaneous"]["f11_free_camera"] = ext_view
            options["miscellaneous"]["f5_nearest_ac"] = ext_view
            options["difficulty"]["spectatorExternalViews"] = ext_view
            sc_deck_crew = game.settings.supercarrier_deck_crew
            options["plugins"]["Supercarrier"]["deck_crew"] = sc_deck_crew
            self.mission.options.load_from_dict(options)

    def generate_miz(self, output: Path) -> UnitMap:
        if self.generation_started:
            raise RuntimeError(
                "Mission has already begun generating. To reset, create a new "
                "MissionSimulation."
            )
        self.generation_started = True

        self.setup_mission_coalitions()
        self.add_airfields_to_unit_map()
        self.initialize_registries()

        auto_fog = self.game.settings.use_auto_fog
        EnvironmentGenerator(
            self.mission, self.game.conditions, self.time, auto_fog
        ).generate()

        tgo_generator = TgoGenerator(
            self.mission,
            self.game,
            self.radio_registry,
            self.tacan_registry,
            self.unit_map,
            self.mission_data,
        )
        MotorpoolPopulator(self.game).populate()
        tgo_generator.generate()

        ConvoyGenerator(self.mission, self.game, self.unit_map).generate()
        CargoShipGenerator(self.mission, self.game, self.unit_map).generate()

        self.generate_destroyed_units()

        # Generate ground conflicts first so the JTACs get the first laser code (1688)
        # rather than the first player flight with a TGP.
        self.generate_ground_conflicts()
        self.generate_air_units(tgo_generator)

        RebellionGenerator(self.mission, self.game).generate()
        TriggerGenerator(self.mission, self.game).generate()
        ForcedOptionsGenerator(self.mission, self.game).generate()
        VisualsGenerator(self.mission, self.game).generate()
        LuaGenerator(
            self.game, self.mission, self.mission_data, self.unit_map
        ).generate()
        DrawingsGenerator(self.mission, self.game).generate()

        self.setup_combined_arms()

        self.notify_info_generators()

        namegen.reset_numbers()
        self.generate_warehouses()
        output.parent.mkdir(parents=True, exist_ok=True)
        self.mission.save(output)

        return self.unit_map

    @staticmethod
    def _configure_react_to_threat_for_ew_jamming_packages(
        gen: AircraftGenerator,
    ) -> None:
        for groups in gen.ewrj_package_dict.values():
            for group in groups:
                start_point = [
                    p for p in group.points if p.name in ["JOIN", "RACETRACK START"]
                ]
                if not start_point:
                    sp = group.points[0]
                else:
                    sp = start_point[0]
                MissionGenerator.set_react_to_threat(
                    OptReactOnThreat.Values.PassiveDefense, sp
                )
                stop_point = [
                    p for p in group.points if p.name in ["SPLIT", "RACETRACK END"]
                ]
                if not stop_point:
                    sp = group.points[0]
                else:
                    sp = stop_point[0]
                MissionGenerator.set_react_to_threat(
                    OptReactOnThreat.Values.EvadeFire, sp
                )

    @staticmethod
    def set_react_to_threat(
        optrot: OptReactOnThreat.Values, start_point: MovingPoint
    ) -> None:
        tasks = start_point.tasks
        for i in range(len(tasks)):
            if isinstance(tasks[i], OptReactOnThreat):
                tasks[i] = OptReactOnThreat(optrot)
                return
        tasks.append(OptReactOnThreat(optrot))

    def setup_mission_coalitions(self) -> None:
        self.mission.coalition["blue"] = Coalition(
            "blue", bullseye=self.game.blue.bullseye.to_pydcs()
        )
        self.mission.coalition["red"] = Coalition(
            "red", bullseye=self.game.red.bullseye.to_pydcs()
        )
        self.mission.coalition["neutrals"] = Coalition(
            "neutrals", bullseye=Bullseye(Point(0, 0, self.mission.terrain)).to_pydcs()
        )

        for country in self.country_assigner.blue_countries:
            self.mission.coalition["blue"].add_country(country)
        for country in self.country_assigner.red_countries:
            self.mission.coalition["red"].add_country(country)

        belligerents = self.country_assigner.belligerent_ids
        for country_id in country_dict.keys():
            if country_id not in belligerents:
                c = country_dict[country_id]()
                self.mission.coalition["neutrals"].add_country(c)

    def add_airfields_to_unit_map(self) -> None:
        for control_point in self.game.theater.controlpoints:
            if isinstance(control_point, Airfield):
                self.unit_map.add_airfield(control_point)

    def initialize_registries(self) -> None:
        unique_map_frequencies: set[RadioFrequency] = set()
        self.initialize_tacan_registry(unique_map_frequencies)
        self.initialize_radio_registry(unique_map_frequencies)
        # Allocate UHF/VHF Guard Freq first!
        unique_map_frequencies.add(MHz(243))
        unique_map_frequencies.add(MHz(121, 500))
        for frequency in unique_map_frequencies:
            self.radio_registry.reserve(frequency)

    def initialize_tacan_registry(
        self, unique_map_frequencies: set[RadioFrequency]
    ) -> None:
        """
        Dedup beacon/radio frequencies, since some maps have some frequencies
        used multiple times.
        """
        for beacon in Beacons.iter_theater(self.game.theater):
            unique_map_frequencies.add(beacon.frequency)
            if beacon.occupies_tacan_channel:
                if (channel := beacon.tacan_channel) is None:
                    logging.warning(f"TACAN beacon has no channel: {beacon.callsign}")
                else:
                    self.tacan_registry.mark_unavailable(channel)
        for cp in self.game.theater.controlpoints:
            if isinstance(cp, TacanContainer) and cp.tacan is not None:
                self.tacan_registry.mark_unavailable(cp.tacan)

    def initialize_radio_registry(
        self, unique_map_frequencies: set[RadioFrequency]
    ) -> None:
        for airport in self.game.theater.terrain.airport_list():
            if (atc := AtcData.from_pydcs(airport)) is not None:
                unique_map_frequencies.add(atc.hf)
                unique_map_frequencies.add(atc.vhf_fm)
                unique_map_frequencies.add(atc.vhf_am)
                unique_map_frequencies.add(atc.uhf)
                # No need to reserve ILS or TACAN because those are in the
                # beacon list.

    def generate_ground_conflicts(self) -> None:
        """Generate FLOTs and JTACs for each active front line."""
        for front_line in self.game.theater.conflicts():
            player_cp = front_line.blue_cp
            enemy_cp = front_line.red_cp
            conflict = FrontLineConflictDescription.frontline_cas_conflict(
                front_line, self.game.theater
            )
            # Generate frontline ops
            player_gp = self.game.ground_planners[player_cp.id].units_per_cp[
                enemy_cp.id
            ]
            enemy_gp = self.game.ground_planners[enemy_cp.id].units_per_cp[player_cp.id]
            ground_conflict_gen = FlotGenerator(
                self.mission,
                conflict,
                self.game,
                player_gp,
                enemy_gp,
                player_cp.stances[enemy_cp.id],
                enemy_cp.stances[player_cp.id],
                self.unit_map,
                self.radio_registry,
                self.mission_data,
            )
            ground_conflict_gen.generate()

    def generate_air_units(self, tgo_generator: TgoGenerator) -> None:
        """Generate the air units for the Operation"""

        # Generate Aircraft Activity on the map
        aircraft_generator = AircraftGenerator(
            self.mission,
            self.game.settings,
            self.game,
            self.time,
            self.radio_registry,
            self.tacan_registry,
            self.datalink_registry,
            self.unit_map,
            mission_data=self.mission_data,
            helipads=tgo_generator.helipads,
            ground_spawns_roadbase=tgo_generator.ground_spawns_roadbase,
            ground_spawns_large=tgo_generator.ground_spawns_large,
            ground_spawns=tgo_generator.ground_spawns,
            country_assigner=self.country_assigner,
        )

        aircraft_generator.clear_parking_slots()

        aircraft_generator.generate_flights(
            self.game.blue.ato,
            tgo_generator.runways,
        )
        aircraft_generator.generate_flights(
            self.game.red.ato,
            tgo_generator.runways,
        )
        aircraft_generator.spawn_unused_aircraft()

        self.mission_data.flights = aircraft_generator.flights
        if any(
            flight.friendly.is_blue
            and flight.client_units
            and flight.flight_type in {FlightType.RECON, FlightType.KICAS}
            for flight in aircraft_generator.flights
        ):
            self.mission_data.recon_kicas_frequency = self.radio_registry.alloc_uhf()
            self.create_warden_relay()

        for flight in aircraft_generator.flights:
            if not flight.client_units:
                continue
            flight.aircraft_type.assign_channels_for_flight(flight, self.mission_data)

        if self.game.settings.plugins.get("ewrj"):
            self._configure_react_to_threat_for_ew_jamming_packages(aircraft_generator)

    def create_warden_relay(self) -> None:
        """Create the one stationary Warden sender for this mission, if land exists."""
        # Use friendly control-point land only. Aircraft starts may be airborne,
        # over water, or otherwise unsuitable and must not determine relay placement.
        candidates = [
            control_point.position
            for control_point in self.game.theater.controlpoints
            if control_point.captured.is_blue
        ]
        for candidate in candidates:
            if not self.game.theater.is_on_land(candidate):
                continue
            group = self.mission.vehicle_group(
                self.p_country,
                "Warden Radio Relay",
                Unarmed.M_818,
                position=candidate,
                group_size=1,
            )
            group.units[0].name = "Warden Radio Relay"
            group.points[0].tasks.append(SetInvisibleCommand(True))
            group.points[0].tasks.append(SetImmortalCommand(True))
            self.mission_data.warden_relay_unit_name = group.units[0].name
            return
        logging.warning(
            "No valid friendly land position for Warden relay; radio audio is disabled"
        )

    def _live_unit_positions(self) -> list[tuple[float, float]]:
        # World (x, z) of every live unit already spawned (TGO SAM/BAI, FARP depots,
        # motorpool, convoys, cargo). pydcs Point.y is world z. Dead groups excluded
        # so a wreck doesn't suppress itself. Frontline units aren't spawned yet.
        positions: list[tuple[float, float]] = []
        for coalition in self.mission.coalition.values():
            for country in coalition.countries.values():
                groups: list[Group[Any, Any]] = [
                    *country.vehicle_group,
                    *country.static_group,
                ]
                for group in groups:
                    # Only StaticGroup carries a 'dead' flag; VehicleGroups have no
                    # such attribute and are always live at prune time.
                    if getattr(group, "dead", False):
                        continue
                    for unit in group.units:
                        positions.append((unit.position.x, unit.position.y))
        return positions

    def generate_destroyed_units(self) -> None:
        """Add destroyed units to the Mission"""
        # Prune before the perf gate so stale carcasses are cleaned even when wreck
        # spawning is disabled.
        self.game.prune_destroyed_units(
            LiveUnitIndex(self._live_unit_positions(), CARCASS_SUPPRESS_RADIUS_M)
        )
        if not self.game.settings.perf_destroyed_units:
            return

        for d in self.game.get_destroyed_units():
            try:
                type_name = d["type"]
                if not isinstance(type_name, str):
                    raise TypeError(
                        "Expected the type of the destroyed static to be a string"
                    )
                utype = unit_type_from_name(type_name)
            except KeyError:
                logging.warning(f"Destroyed unit has no type: {d}")
                continue

            pos = Point(cast(float, d["x"]), cast(float, d["z"]), self.mission.terrain)
            if utype is not None and not self.game.position_culled(pos):
                self.mission.static_group(
                    country=self.p_country,
                    name="",
                    _type=utype,
                    hidden=True,
                    position=pos,
                    heading=d["orientation"],
                    dead=True,
                )

    def notify_info_generators(
        self,
    ) -> None:
        """Generates subscribed MissionInfoGenerator objects."""
        mission_data = self.mission_data
        gens: list[MissionInfoGenerator] = [
            KneeboardGenerator(self.mission, self.game),
            BriefingGenerator(self.mission, self.game),
        ]
        for gen in gens:
            if mission_data.recon_kicas_frequency is not None:
                gen.add_comm(
                    "Overlord (Recon/KICAS)", mission_data.recon_kicas_frequency
                )
            for dynamic_runway in mission_data.runways:
                gen.add_dynamic_runway(dynamic_runway)

            for tanker in mission_data.tankers:
                if tanker.blue.is_blue:
                    gen.add_tanker(tanker)

            for aewc in mission_data.awacs:
                if aewc.blue.is_blue:
                    gen.add_awacs(aewc)

            for jtac in mission_data.jtacs:
                if jtac.blue.is_blue:
                    gen.add_jtac(jtac)

            for flight in mission_data.flights:
                gen.add_flight(flight)
            gen.generate()

    def setup_combined_arms(self) -> None:
        settings = self.game.settings
        commanders = settings.tactical_commander_count
        self.mission.groundControl.pilot_can_control_vehicles = commanders > 0

        self.mission.groundControl.blue_game_masters = settings.game_masters_count
        self.mission.groundControl.blue_tactical_commander = commanders
        self.mission.groundControl.blue_jtac = settings.jtac_count
        self.mission.groundControl.blue_observer = settings.observer_count

    def generate_warehouses(self) -> None:
        settings = self.game.settings
        for tmu in self.unit_map.theater_objects.values():
            if (
                tmu.theater_unit.is_ship
                or isinstance(tmu.dcs_unit, Static)
                and tmu.dcs_unit.category in ["Warehouses", "Heliports"]
            ):
                # We'll serialize more than is actually necessary
                # DCS will filter out warehouses as dynamic spawns so no need to worry there
                # thus, if we serialize a ship as a warehouse that's not supported, DCS will filter it out
                warehouse = Airport(
                    tmu.theater_unit.position,
                    self.mission.terrain,
                ).dict()
                if tmu.theater_unit.ground_object.coalition.player.is_neutral:
                    warehouse["coalition"] = "neutral"
                elif tmu.theater_unit.ground_object.coalition.player.is_blue:
                    warehouse["coalition"] = "blue"
                else:
                    warehouse["coalition"] = "red"
                warehouse["dynamicCargo"] = settings.dynamic_cargo
                if tmu.theater_unit.is_ship or tmu.dcs_unit.category == "Heliports":  # type: ignore
                    warehouse["dynamicSpawn"] = settings.dynamic_slots
                    warehouse["allowHotStart"] = settings.dynamic_slots_hot
                self.mission.warehouses.warehouses[tmu.dcs_unit.id] = warehouse

        # configure dynamic spawn, hot start of DS & dynamic cargo for airfields
        for ap in self.mission.terrain.airports.values():
            ap.dynamic_spawn = settings.dynamic_slots
            ap.allow_hot_start = settings.dynamic_slots_hot
            ap.dynamic_cargo = settings.dynamic_cargo
