from __future__ import annotations

import logging
import typing
from datetime import timedelta
from itertools import chain
from typing import TYPE_CHECKING, Any

from dcs.countries import countries_by_name
from dcs.terrain import Airport, Terrain

from game.ato import FlightType
from game.ato.flightplans.formation import FormationLayout
from game.ato.flightplans.waypointbuilder import WaypointBuilder
from game.ato.packagewaypoints import PackageWaypoints
from game.ato.starttype import StartType
from game.data.doctrine import MODERN_DOCTRINE, COLDWAR_DOCTRINE, WWII_DOCTRINE
from game.theater import ParkingType, SeasonalConditions, Airfield
from game.theater.player import Player
from game.theater.theatergroundobject import ShipGroundObject

if TYPE_CHECKING:
    from game import Game
    from game.ato import Flight


def try_set_attr(obj: Any, attr_name: str, val: Any = None) -> None:
    if not hasattr(obj, attr_name):
        setattr(obj, attr_name, val)


class Migrator:
    def __init__(self, game: Game, is_liberation: bool):
        self.game = game
        self.is_liberation = is_liberation
        self._migrate_game()

    def _migrate_game(self) -> None:
        self._update_doctrine()
        self._update_control_points()
        self._update_packagewaypoints()
        self._update_package_attributes()
        self._update_factions()
        self._update_flights()
        self._update_squadrons()
        self._update_transfers()
        self._release_untasked_flights()
        self._update_weather()
        self._update_tgos()
        try_set_attr(self.game.settings, "motorpool_enabled", True)
        try_set_attr(self.game.settings, "motorpool_spawn_cap", 10)
        try_set_attr(self.game.settings, "csar_enabled", True)
        try_set_attr(self.game.settings, "csar_enabled_red", True)
        try_set_attr(self.game.settings, "csar_ejection_chance", 40)
        try_set_attr(self.game.settings, "csar_control_point_radius", 15)
        try_set_attr(self.game.settings, "csar_capture_radius", 30)
        try_set_attr(self.game.settings, "csar_cluster_radius", 1000)
        try_set_attr(self.game.settings, "csar_survival_turns", 3)
        try_set_attr(self.game.settings, "csar_survival_turns_hostile", 2)
        try_set_attr(self.game.settings, "csar_ai_recovery_turns", 2)
        try_set_attr(self.game.settings, "csar_player_recovery_turns", 1)
        try_set_attr(self.game.settings, "csar_start_type", StartType.WARM)
        try_set_attr(self.game.settings, "csar_rescue_ai_pilots", True)
        try_set_attr(self.game.settings, "csar_require_open_doors", False)
        try_set_attr(self.game.settings, "csar_player_hover_height", 20)
        try_set_attr(self.game.settings, "csar_player_hover_distance", 10)
        try_set_attr(self.game.settings, "csar_single_flight", False)
        try_set_attr(self.game.settings, "max_csar_flights", 2)
        try_set_attr(self.game.settings, "csar_hover_extraction", False)
        self._ensure_motorpool_tgos()
        self._reload_terrain()
        self._update_theater()
        self._update_campaign_name()

        # TODO: remove in due time as this is supposedly fixed
        self.game.settings.nevatim_parking_fix = False

        from game.missiongenerator.motorpoolpopulator import MotorpoolPopulator

        MotorpoolPopulator(self.game).populate()

    def _update_doctrine(self) -> None:
        doctrines = [
            MODERN_DOCTRINE,
            COLDWAR_DOCTRINE,
            WWII_DOCTRINE,
        ]
        for c in self.game.coalitions:
            if c.faction.doctrine.__dict__ in [d.__dict__ for d in doctrines]:
                continue
            found = False
            for d in doctrines:
                if c.faction.doctrine.max_patrol_altitude == d.max_patrol_altitude:
                    c.faction.doctrine = d
                    found = True
                    break
            if not found:
                c.faction.doctrine = MODERN_DOCTRINE

    def _update_packagewaypoints(self) -> None:
        for c in self.game.coalitions:
            for p in c.ato.packages:
                if p.waypoints and not hasattr(p.waypoints, "initial"):
                    p.waypoints = PackageWaypoints.create(p, c, False)

    def _update_package_attributes(self) -> None:
        for c in self.game.coalitions:
            for p in c.ato.packages:
                try_set_attr(p, "custom_name")
                try_set_attr(p, "frequency")
                if isinstance(p.time_over_target, timedelta):  # type: ignore
                    p.time_over_target = (  # type: ignore
                        p.time_over_target + self.game.conditions.start_time
                    )

    def _update_control_points(self) -> None:
        is_sinai = self.game.theater.terrain.name == "SinaiMap"
        for cp in self.game.theater.controlpoints:
            cp.release_parking_slots()
            is_carrier = cp.is_carrier
            is_lha = cp.is_lha
            is_fob = cp.category == "fob"
            radio_configurable = is_carrier or is_lha or is_fob
            if radio_configurable:
                try_set_attr(cp, "frequency")
            if is_carrier or is_lha:
                try_set_attr(cp, "tacan")
                try_set_attr(cp, "tcn_name")
                try_set_attr(cp, "icls_channel")
                try_set_attr(cp, "icls_name")
                try_set_attr(cp, "link4")
            try_set_attr(cp, "convoy_spawns", {})
            try_set_attr(cp, "ground_spawns", [])
            try_set_attr(cp, "ground_spawns_roadbase", [])
            try_set_attr(cp, "helipads_quad", [])
            try_set_attr(cp, "helipads_invisible", [])
            try_set_attr(cp, "ground_spawns_large", [])
            try_set_attr(cp.preset_locations, "motorpools", [])
            if (
                cp.dcs_airport and is_sinai and cp.dcs_airport.id == 20
            ):  # fix for Hatzor
                beacons = cp.dcs_airport.beacons
                faulty_beacon = [x for x in beacons if x.id == "airfield20_0"]
                if faulty_beacon:
                    beacons.remove([x for x in beacons if x.id == "airfield20_0"][0])
            if isinstance(cp, Airfield) and issubclass(cp.airport.__class__, Airport):
                cp.airport = cp.airport.__class__(self.game.theater.terrain)  # type: ignore

    def _update_flight_plan(self, f: Flight) -> None:
        layout = f.flight_plan.layout
        try_set_attr(layout, "nav_to", [])
        try_set_attr(layout, "nav_from", [])
        try_set_attr(layout, "custom_waypoints", [])
        if f.flight_type == FlightType.CAS:
            try_set_attr(layout, "ingress", None)
        if isinstance(layout, FormationLayout):
            if not layout.join and f.package.waypoints:
                builder = WaypointBuilder(f, [])
                layout.join = builder.join(f.package.waypoints.join)

    def _update_flights(self) -> None:
        to_remove = []
        for f in self.game.db.flights.objects.values():
            try_set_attr(f, "frequency")
            try_set_attr(f, "tacan")
            try_set_attr(f, "tcn_name")
            try_set_attr(f, "fuel", f.unit_type.max_fuel)
            try_set_attr(f, "plane_altitude_offset", 0)
            try_set_attr(f, "use_same_livery_for_all_members", True)
            if f.package in f.squadron.coalition.ato.packages:
                self._update_flight_plan(f)
            else:
                to_remove.append(f.id)
            for m in f.roster.members:
                try_set_attr(m, "livery", None)
        for fid in to_remove:
            self.game.db.flights.remove(fid)

    def _release_untasked_flights(self) -> None:
        for cp in self.game.theater.controlpoints:
            for s in cp.squadrons:
                count = 0
                for f in s.flight_db.objects.values():
                    if f.squadron == s:
                        count += f.count
                s.return_all_pilots_and_aircraft()
                new_claim = min(count, s.owned_aircraft)
                s.claim_inventory(new_claim)
                for i in range(new_claim):
                    s.claim_available_pilot()

    def _update_squadrons(self) -> None:
        country_dict = {
            "Netherlands": "The Netherlands",
            "CHN": "China",
        }
        # Squadrons
        for cp in self.game.theater.controlpoints:
            for s in cp.squadrons:
                preferred_task = max(
                    s.aircraft.task_priorities,
                    key=lambda x: s.aircraft.task_priorities[x],
                )
                try_set_attr(s, "primary_task", preferred_task)
                try_set_attr(s, "max_size", 12)
                try_set_attr(s, "radio_presets", {})
                try_set_attr(s, "livery_set", [])
                try_set_attr(s, "_livery_pool", [])
                if isinstance(s.country, str):
                    c = country_dict.get(s.country, s.country)
                    s.country = countries_by_name[c]()

                # code below is used to fix corruptions wrt overpopulation
                parking_type = ParkingType().from_squadron(s)
                if (
                    s.owned_aircraft < 0
                    or s.location.unclaimed_parking(parking_type) < 0
                ):
                    s.owned_aircraft = max(
                        0, s.location.unclaimed_parking(parking_type) + s.owned_aircraft
                    )

                if self.is_liberation:
                    s.set_auto_assignable_mission_types(s.auto_assignable_mission_types)

                # One-time opt-in of existing squadrons to CSAR. Guarded by a flag
                # so a player who later turns CSAR off for a squadron doesn't get
                # it re-enabled on every subsequent load.
                try_set_attr(s, "csar_auto_assign_seeded", False)
                if not s.csar_auto_assign_seeded:
                    s.enable_csar_if_capable()
                    s.csar_auto_assign_seeded = True
        # SquadronDefs
        for coa in self.game.coalitions:
            for ac, sdefs in coa.air_wing.squadron_defs.items():
                for sdef in sdefs:
                    try_set_attr(sdef, "radio_presets", {})

    def _update_transfers(self) -> None:
        # Transfers are owned by the coalition whose collections hold them.
        # Old or corrupted saves can hold the same transfer in both
        # coalitions, or carry an owner that conflicts with its container;
        # repair both instead of failing to load.
        claimed: set[int] = set()
        for coalition in self.game.coalitions:
            self._strip_transfers_held_by_other_coalitions(coalition, claimed)
            self._repair_transfer_owners(coalition)
            for transfer in self._reachable_transfers(coalition):
                claimed.add(id(transfer))

    @staticmethod
    def _reachable_transfers(coalition: Any) -> list[Any]:
        """Every transfer reachable from the coalition, deduplicated by identity.

        The same object can be referenced by the pending list and by a
        transport that is carrying it this turn.
        """
        transfers = coalition.transfers
        aliased = chain.from_iterable(c.transfers for c in transfers.convoys)
        shipped = chain.from_iterable(c.transfers for c in transfers.cargo_ships)
        seen: set[int] = set()
        reachable: list[Any] = []
        for transfer in chain(transfers.pending_transfers, aliased, shipped):
            if id(transfer) not in seen:
                seen.add(id(transfer))
                reachable.append(transfer)
        return reachable

    def _strip_transfers_held_by_other_coalitions(
        self, coalition: Any, claimed: set[int]
    ) -> None:
        """Remove references to transfers already owned by an earlier coalition.

        The first coalition that holds a transfer keeps it; every reference in
        this coalition's pending list and transport collections is dropped so
        the transfer cannot be processed (or duplicated) by both sides.
        """
        transfers = coalition.transfers
        stripped: list[Any] = []

        duplicates = [t for t in transfers.pending_transfers if id(t) in claimed]
        for transfer in duplicates:
            logging.info(
                f"Transfer {transfer} is also held by another coalition; "
                f"removing the duplicate from the {coalition.player} "
                "coalition's pending transfers."
            )
        stripped.extend(duplicates)
        transfers.pending_transfers = [
            t for t in transfers.pending_transfers if id(t) not in claimed
        ]

        for transport in chain(transfers.convoys, transfers.cargo_ships):
            riders = [t for t in transport.transfers if id(t) in claimed]
            if not riders:
                continue
            for transfer in riders:
                logging.info(
                    f"Transfer {transfer} is also held by another coalition; "
                    f"removing it from {transport.description()}."
                )
            stripped.extend(riders)
            transport.transfers = [
                t for t in transport.transfers if id(t) not in claimed
            ]

        # A stripped transfer must not keep pointing at a transport it is no
        # longer riding. Only convoys and cargo ships track their riders in a
        # transfers list, so a pointer at one of this coalition's transports is
        # stale once the transfer is stripped. Any other transport pointer is
        # left alone: an Airlift (the kept copy of a duplicated transfer may be
        # mid-airlift) has no transfers list to inspect, and another
        # coalition's transport may still validly carry the kept copy.
        own_transports = list(chain(transfers.convoys, transfers.cargo_ships))
        for transfer in stripped:
            transport = transfer.transport
            if transport is None:
                continue
            if not any(transport is t for t in own_transports):
                continue
            carrier = self._transport_still_carrying(transfer)
            if carrier is None:
                logging.info(
                    f"Transfer {transfer} no longer has a transport after "
                    "removing its duplicate; the owning coalition will replan it."
                )
                transfer.transport = None
            elif carrier is not transport:
                logging.info(
                    f"Transfer {transfer} is still carried by "
                    f"{carrier.description()}; restoring its transport."
                )
                transfer.transport = carrier

    def _transport_still_carrying(self, transfer: Any) -> Any:
        """The convoy or cargo ship of any coalition still carrying transfer."""
        for coalition in self.game.coalitions:
            for transport in chain(
                coalition.transfers.convoys, coalition.transfers.cargo_ships
            ):
                if any(t is transfer for t in transport.transfers):
                    return transport
        return None

    @staticmethod
    def _repair_transfer_owners(coalition: Any) -> None:
        """Backfill missing or legacy owners and repair conflicting ones.

        The coalition that holds the transfer wins: a transfer whose persisted
        owner disagrees with the collections holding it is reassigned to this
        coalition so loading proceeds instead of failing.
        """
        for transfer in Migrator._reachable_transfers(coalition):
            owner = getattr(transfer, "player", None)
            if owner is None or isinstance(owner, bool):
                transfer.player = coalition.player
            elif owner != coalition.player:
                logging.info(
                    f"Transfer {transfer} has owner {owner} but is held by the "
                    f"{coalition.player} coalition; repairing its owner."
                )
                transfer.player = coalition.player

    @typing.no_type_check
    def _update_factions(self) -> None:
        for c in self.game.coalitions:
            if isinstance(c.faction.country, str):
                c.faction.country = countries_by_name[c.faction.country]()
            if getattr(c.faction, "aircraft", None) and isinstance(
                c.faction.aircraft, list
            ):
                c.faction.aircraft = set(c.faction.aircraft)
            elif getattr(c.faction, "aircrafts", None) and isinstance(
                c.faction.aircrafts, list
            ):
                c.faction.aircraft = set(c.faction.aircrafts)
            if isinstance(c.faction.awacs, list):
                c.faction.awacs = set(c.faction.awacs)
            if isinstance(c.faction.tankers, list):
                c.faction.tankers = set(c.faction.tankers)
            if isinstance(c.faction.frontline_units, list):
                c.faction.frontline_units = set(c.faction.frontline_units)
            if isinstance(c.faction.artillery_units, list):
                c.faction.artillery_units = set(c.faction.artillery_units)
            if isinstance(c.faction.infantry_units, list):
                c.faction.infantry_units = set(c.faction.infantry_units)
            if isinstance(c.faction.logistics_units, list):
                c.faction.logistics_units = set(c.faction.logistics_units)
            if isinstance(c.faction.air_defense_units, list):
                c.faction.air_defense_units = set(c.faction.air_defense_units)
            if isinstance(c.faction.missiles, list):
                c.faction.missiles = set(c.faction.missiles)
            if isinstance(c.faction.naval_units, list):
                c.faction.naval_units = set(c.faction.naval_units)
            if isinstance(c.faction.building_set, list):
                c.faction.building_set = set(c.faction.building_set)

    def _update_weather(self) -> None:
        a = self.game.conditions.weather.atmospheric
        try_set_attr(a, "turbulence_per_10cm", 0.1)
        sc = self.game.theater.seasonal_conditions
        if not hasattr(
            self.game.theater.seasonal_conditions, "high_avg_yearly_turbulence_per_10cm"
        ):
            self.game.theater.seasonal_conditions = SeasonalConditions(
                summer_avg_pressure=sc.summer_avg_pressure,
                winter_avg_pressure=sc.winter_avg_pressure,
                summer_avg_temperature=sc.summer_avg_temperature,
                winter_avg_temperature=sc.winter_avg_temperature,
                temperature_day_night_difference=sc.temperature_day_night_difference,
                high_avg_yearly_turbulence_per_10cm=1.2,
                low_avg_yearly_turbulence_per_10cm=0.1,
                solar_noon_turbulence_per_10cm=0.8,
                midnight_turbulence_per_10cm=0.4,
                weather_type_chances=sc.weather_type_chances,
            )

    def _update_tgos(self) -> None:
        for go in self.game.theater.ground_objects:
            try_set_attr(go, "task", None)
            try_set_attr(go, "hide_on_mfd", False)
            # Movable-ship state added after some saves were written; pickle
            # bypasses __init__, so back-fill it or finish_turn's movement pass
            # raises AttributeError on pre-feature saves.
            if isinstance(go, ShipGroundObject):
                try_set_attr(go, "target_position", None)

    def _ensure_motorpool_tgos(self) -> None:
        from game.data.groups import GroupTask
        from game.naming import namegen
        from game.theater.controlpoint import warn_if_motorpool_inside_capture_zone
        from game.theater.theatergroundobject import MotorpoolGroundObject

        # Motorpools created by this migration in earlier versions were never
        # registered, so the map could not open them. Register them whether or
        # not motorpools are enabled, since they stay on the map either way.
        registry = self.game.db.tgos
        for cp in self.game.theater.controlpoints:
            for go in cp.connected_objectives:
                if (
                    isinstance(go, MotorpoolGroundObject)
                    and go.id not in registry.objects
                ):
                    registry.add(go.id, go)

        if not self.game.settings.motorpool_enabled:
            return
        for cp in self.game.theater.controlpoints:
            locations = getattr(cp.preset_locations, "motorpools", [])
            if not locations:
                continue
            if any(isinstance(go, MotorpoolGroundObject) for go in cp.ground_objects):
                continue
            for location in locations:
                name = namegen.random_objective_name()
                warn_if_motorpool_inside_capture_zone(name, location, cp)
                tgo = MotorpoolGroundObject(
                    # Codename like every other TGO; the "motorpool" category
                    # label already says what it is.
                    name,
                    location,
                    cp,
                    GroupTask.MOTORPOOL,
                )
                cp.connected_objectives.append(tgo)
                registry.add(tgo.id, tgo)

    def _reload_terrain(self) -> None:
        t = self.game.theater.terrain
        if issubclass(t.__class__, Terrain):
            self.game.theater.terrain = type(t)()  # type: ignore

    def _update_theater(self) -> None:
        if not hasattr(self.game.theater, "rebel_zones"):
            self.game.theater.rebel_zones = []

    def _update_campaign_name(self) -> None:
        if not hasattr(self.game, "campaign_name"):
            self.game.campaign_name = None
