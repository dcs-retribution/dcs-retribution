from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from dcs import Mission
from dcs.action import DoScript, DoScriptFile
from dcs.translation import String
from dcs.triggers import TriggerStart

from game.ato import FlightType
from game.data.units import UnitClass
from game.dcs.aircrafttype import AircraftType
from game.missiongenerator.aircraft.waypoints.csarpickup import (
    HOVER_ALTITUDE,
    HOVER_DURATION_SECONDS,
)
from game.missiongenerator.csargenerator import EMBARK_ZONE_RADIUS
from game.missiongenerator.csarbeacon import (
    alloc_survivor_beacon_frequency,
    survivor_beacon_frequency_hertz,
)
from game.plugins import LuaPluginManager
from game.radio.radios import RadioRegistry
from game.theater import TheaterGroundObject
from game.theater.iadsnetwork.iadsrole import IadsRole
from game.utils import escape_string_for_lua
from .missiondata import MissionData

if TYPE_CHECKING:
    from game import Game


class LuaGenerator:
    def __init__(
        self,
        game: Game,
        mission: Mission,
        mission_data: MissionData,
        radio_registry: RadioRegistry,
    ) -> None:
        self.game = game
        self.mission = mission
        self.mission_data = mission_data
        self.radio_registry = radio_registry
        self.plugin_scripts: list[str] = []

    def generate(self) -> None:
        ewrj_triggers = [
            x for x in self.mission.triggerrules.triggers if isinstance(x, TriggerStart)
        ]
        self.generate_plugin_data()
        self.inject_plugins()
        for t in ewrj_triggers:
            self.mission.triggerrules.triggers.remove(t)
            self.mission.triggerrules.triggers.append(t)

    def generate_plugin_data(self) -> None:
        lua_data = LuaData("dcsRetribution")

        install_path = lua_data.add_item("installPath")
        install_path.set_value(os.path.abspath("."))

        airbases_object = lua_data.add_item("Airbases")
        for runway in self.mission_data.runways:
            if runway.tacan is not None:
                airbase_item = airbases_object.add_item()
                airbase_item.add_key_value("name", runway.airfield_name)
                airbase_item.add_key_value("tacan", str(runway.tacan))
                airbase_item.add_key_value(
                    "tacan_callsign", runway.tacan_callsign or ""
                )

        carriers_object = lua_data.add_item("Carriers")

        for carrier in self.mission_data.carriers:
            carrier_item = carriers_object.add_item()
            carrier_item.add_key_value("dcsGroupName", carrier.group_name)
            carrier_item.add_key_value("unit_name", carrier.unit_name)
            carrier_item.add_key_value("callsign", carrier.callsign)
            carrier_item.add_key_value("radio", str(carrier.freq.mhz))
            carrier_item.add_key_value(
                "tacan", str(carrier.tacan.number) + carrier.tacan.band.name
            )
            carrier_item.add_key_value("tacan_channel", str(carrier.tacan.number))
            carrier_item.add_key_value("tacan_band", carrier.tacan.band.name)
            if carrier.icls_channel:
                carrier_item.add_key_value("icls", str(carrier.icls_channel))

        tankers_object = lua_data.add_item("Tankers")
        for tanker in self.mission_data.tankers:
            tanker_item = tankers_object.add_item()
            tanker_item.add_key_value("dcsGroupName", tanker.group_name)
            tanker_item.add_key_value("callsign", tanker.callsign)
            tanker_item.add_key_value("variant", tanker.variant)
            tanker_item.add_key_value("radio", str(tanker.freq.mhz))
            if tanker.tacan:
                tanker_item.add_key_value("tacan", str(tanker.tacan))

        awacs_object = lua_data.add_item("AWACs")
        for awacs in self.mission_data.awacs:
            awacs_item = awacs_object.add_item()
            awacs_item.add_key_value("dcsGroupName", awacs.group_name)
            awacs_item.add_key_value("callsign", awacs.callsign)
            awacs_item.add_key_value("radio", str(awacs.freq.mhz))

        jtacs_object = lua_data.add_item("JTACs")
        for jtac in self.mission_data.jtacs:
            jtac_item = jtacs_object.add_item()
            jtac_item.add_key_value("dcsGroupName", jtac.group_name)
            jtac_item.add_key_value("callsign", jtac.callsign)
            jtac_item.add_key_value("zone", jtac.region)
            jtac_item.add_key_value("dcsUnit", jtac.unit_name)
            jtac_item.add_key_value("laserCode", jtac.code)
            jtac_item.add_key_value("radio", str(jtac.freq.mhz))
            jtac_item.add_key_value("modulation", jtac.freq.modulation.name)

        logistics_object = lua_data.add_item("Logistics")
        logistics_flights = logistics_object.add_item("flights")
        crates_object = logistics_object.add_item("crates")
        spawnable_crates: dict[str, str] = {}
        transports: list[AircraftType] = []
        for logistic_info in self.mission_data.logistics:
            if logistic_info.transport not in transports:
                transports.append(logistic_info.transport)
            coalition_color = "blue" if logistic_info.blue.is_blue else "red"
            logistics_item = logistics_flights.add_item()
            logistics_item.add_data_array("pilot_names", logistic_info.pilot_names)
            logistics_item.add_key_value("pickup_zone", logistic_info.pickup_zone)
            logistics_item.add_key_value("drop_off_zone", logistic_info.drop_off_zone)
            logistics_item.add_key_value("target_zone", logistic_info.target_zone)
            logistics_item.add_key_value(
                "side", str(2 if logistic_info.blue.is_blue else 1)
            )
            logistics_item.add_key_value("logistic_unit", logistic_info.logistic_unit)
            logistics_item.add_key_value(
                "aircraft_type", logistic_info.transport.dcs_id
            )
            logistics_item.add_key_value(
                "preload", "true" if logistic_info.preload else "false"
            )
            for cargo in logistic_info.cargo:
                if cargo.unit_type not in spawnable_crates:
                    spawnable_crates[cargo.unit_type] = str(200 + len(spawnable_crates))
                crate_weight = spawnable_crates[cargo.unit_type]
                for i in range(cargo.amount):
                    cargo_item = crates_object.add_item()
                    cargo_item.add_key_value("weight", crate_weight)
                    cargo_item.add_key_value("coalition", coalition_color)
                    cargo_item.add_key_value("zone", cargo.spawn_zone)
        transport_object = logistics_object.add_item("transports")
        for transport in transports:
            transport_item = transport_object.add_item()
            transport_item.add_key_value("aircraft_type", transport.dcs_id)
            transport_item.add_key_value("cabin_size", str(transport.cabin_size))
            transport_item.add_key_value(
                "troops", "true" if transport.cabin_size > 0 else "false"
            )
            transport_item.add_key_value(
                "crates", "true" if transport.can_carry_crates else "false"
            )
        spawnable_crates_object = logistics_object.add_item("spawnable_crates")
        for unit, weight in spawnable_crates.items():
            crate_item = spawnable_crates_object.add_item()
            crate_item.add_key_value("unit", unit)
            crate_item.add_key_value("weight", weight)

        target_points = lua_data.add_item("TargetPoints")
        for flight in self.mission_data.flights:
            if flight.friendly.is_blue and flight.flight_type in [
                FlightType.ANTISHIP,
                FlightType.DEAD,
                FlightType.SEAD,
                FlightType.STRIKE,
            ]:
                flight_type = str(flight.flight_type)
                flight_target = flight.package.target
                if flight_target:
                    flight_target_name = None
                    flight_target_type = None
                    if isinstance(flight_target, TheaterGroundObject):
                        flight_target_name = flight_target.obj_name
                        flight_target_type = (
                            flight_type + f" TGT ({flight_target.category})"
                        )
                    elif hasattr(flight_target, "name"):
                        flight_target_name = flight_target.name
                        flight_target_type = flight_type + " TGT (Airbase)"
                    target_item = target_points.add_item()
                    if flight_target_name:
                        target_item.add_key_value("name", flight_target_name)
                    if flight_target_type:
                        target_item.add_key_value("type", flight_target_type)
                    target_item.add_key_value(
                        "positionX", str(flight_target.position.x)
                    )
                    target_item.add_key_value(
                        "positionY", str(flight_target.position.y)
                    )

        for cp in self.game.theater.controlpoints:
            coalition_object = (
                lua_data.get_or_create_item("BlueAA")
                if cp.captured.is_blue
                else lua_data.get_or_create_item("RedAA")
            )
            for ground_object in cp.ground_objects:
                for g in ground_object.groups:
                    threat_range = g.max_threat_range()

                    if not threat_range:
                        continue

                    aa_item = coalition_object.add_item()
                    aa_item.add_key_value("name", ground_object.name)
                    aa_item.add_key_value("range", str(threat_range.meters))
                    aa_item.add_key_value("positionX", str(ground_object.position.x))
                    aa_item.add_key_value("positionY", str(ground_object.position.y))

        # Generate IADS Lua Item
        iads_object = lua_data.add_item("IADS")
        # These should always be created even if they are empty.
        iads_object.get_or_create_item("BLUE")
        iads_object.get_or_create_item("RED")
        # Should probably do the same with all the roles... but the script is already
        # tolerant of those being empty.
        for node in self.game.theater.iads_network.skynet_nodes(self.game):
            coalition = iads_object.get_or_create_item(
                "BLUE" if node.player.is_blue else "RED"
            )
            iads_type = coalition.get_or_create_item(node.iads_role.value)
            iads_element = iads_type.add_item()
            iads_element.add_key_value("dcsGroupName", node.dcs_name)
            if node.iads_role in [IadsRole.SAM, IadsRole.SAM_AS_EWR]:
                # add additional SkynetProperties to SAM Sites
                for property, value in node.properties.items():
                    iads_element.add_key_value(property, value)
            for role, connections in node.connections.items():
                iads_element.add_data_array(role, connections)

        # Add artillery and support units info
        artillery_object = lua_data.add_item("artilleryGroups")
        ground_artillery_group_collection = artillery_object.get_or_create_item(
            "groundArtillery"
        )
        ship_artillery_group_collection = artillery_object.get_or_create_item(
            "shipArtillery"
        )

        # First add all artillery units that are theater objects (mostly ships)
        for ground_object in self.game.theater.ground_objects:
            for group in ground_object.groups:
                # Check if first unit in group is ground-based or ship artillery
                group_first_unit = group.units[0]
                if group_first_unit.unit_type is None:
                    continue
                if group_first_unit.unit_type.unit_class == UnitClass.ARTILLERY:
                    ground_artillery_group = (
                        ground_artillery_group_collection.add_item()
                    )
                    ground_artillery_group.add_key_value("groupName", group.group_name)
                elif group_first_unit.unit_type.unit_class in (
                    UnitClass.CRUISER,
                    UnitClass.DESTROYER,
                    UnitClass.FRIGATE,
                ):
                    # TODO: we assume that these ship classes have guns... Which might not be the case.
                    ship_artillery_group = ship_artillery_group_collection.add_item()
                    ship_artillery_group.add_key_value("groupName", group.group_name)

        # Add artillery that are frontline groups
        for frontline_group in (
            self.mission_data.player_frontline_groups
            + self.mission_data.enemy_frontline_groups
        ):
            if frontline_group.unit_type.unit_class == UnitClass.ARTILLERY:
                ground_artillery_group = ground_artillery_group_collection.add_item()
                ground_artillery_group.add_key_value(
                    "groupName", frontline_group.group_name
                )

        # Add forward observer (FO) (TODO: maybe adding new flight type "Foward Observer"?)
        forward_observer_object = lua_data.add_item("forwardObserverUnits")
        for flight in self.mission_data.flights:
            if len(flight.client_units) == 0:
                continue
            if flight.flight_type != FlightType.ARMED_RECON:
                continue

            for client_unit in flight.client_units:
                forward_observer = forward_observer_object.add_item()
                forward_observer.add_key_value("unitName", client_unit.name)

        escorts_object = lua_data.add_item("Escorts")
        for escort in self.mission_data.escorts:
            escort_item = escorts_object.add_item()
            escort_item.add_key_value("escortGroupId", str(escort.escort_group_id))
            escort_item.add_key_value("escortedGroupId", str(escort.escorted_group_id))
            escort_item.add_key_value(
                "engagementRangeMeters", str(escort.engagement_range_meters)
            )

        self.generate_csar_data(lua_data)

        trigger = TriggerStart(comment="Set DCS Retribution data")
        trigger.add_action(DoScript(String(lua_data.create_operations_lua())))
        self.mission.triggerrules.triggers.append(trigger)

    def generate_csar_data(self, lua_data: LuaData) -> None:
        """Injects Ops.CSAR data into the dcsRetribution table.

        Exposes downed pilots (so the OpsCSAR.lua plugin can spawn them for pickup)
        and the CSAR-capable aircraft whitelist (so MOOSE will accept transport
        types it doesn't ship a default capacity for, like the Hercules).
        """
        settings = self.game.settings
        csar_object = lua_data.add_item("CSAR")
        # NB: LuaData serializes a node as *either* scalar key/values or nested
        # items, never both, and always quotes string values. So the flags are
        # emitted as individual leaf items (string "true"/"false", compared as
        # strings in OpsCSAR.lua) alongside the downedPilots/rescueTypes arrays.
        templates = self.mission_data.csar_pilot_templates
        flags = {
            "blueEnabled": "true" if settings.csar_enabled else "false",
            "redEnabled": "true" if settings.csar_enabled_red else "false",
            "rescueAI": "true" if settings.csar_rescue_ai_pilots else "false",
            # Ops.CSAR's pilotmustopendoors. Player pickups only -- the AI paths
            # don't model doors at all.
            "requireOpenDoors": (
                "true" if settings.csar_require_open_doors else "false"
            ),
            # Ops.CSAR's rescuehoverheight/rescuehoverdistance, for player hoists.
            "playerHoverHeight": str(settings.csar_player_hover_height),
            "playerHoverDistance": str(settings.csar_player_hover_distance),
            # Survivors this close together come out on the same lift.
            "clusterRadius": str(settings.csar_cluster_radius),
            # Landing mode leaves the pickup to DCS's native embark; hover mode
            # needs OpsCSAR.lua to extract the pilot by script.
            "hoverExtraction": ("true" if settings.csar_hover_extraction else "false"),
            # How the scripted hoist is flown. Both come from csarpickup.py so the
            # waypoint and the script that holds the flight over it agree.
            "hoverDurationSeconds": str(HOVER_DURATION_SECONDS),
            "hoverAltitudeMeters": str(round(HOVER_ALTITUDE.meters)),
            # Shared with the pilot's EmbarkToTransport task so the smoke the
            # survivor pops matches the zone they can actually be picked up in.
            "embarkZoneRadius": str(round(EMBARK_ZONE_RADIUS.meters)),
            "blueTemplate": templates.get("blue", ""),
            "redTemplate": templates.get("red", ""),
            # MOOSE defaults its CSAR countries to USA/Russia and applies them
            # via InitCountry() when spawning the pilot. DCS derives coalition
            # membership from country, so a faction that doesn't field those
            # countries would get its downed pilots on the wrong side.
            "blueCountry": str(self.game.blue.faction.country.id),
            "redCountry": str(self.game.red.faction.country.id),
        }
        for key, value in flags.items():
            csar_object.add_item(key).set_value(value)

        downed_object = csar_object.get_or_create_item("downedPilots")
        for coalition in (self.game.blue, self.game.red):
            enabled = (
                settings.csar_enabled
                if coalition.player.is_blue
                else settings.csar_enabled_red
            )
            if not enabled:
                continue
            side = "blue" if coalition.player.is_blue else "red"
            for downed in coalition.downed_pilots:
                pilot_group = self.mission_data.csar_pilot_groups.get(str(downed.id))
                if pilot_group is None:
                    # CsarGenerator skipped it (CSAR disabled for this side).
                    continue
                # One clear ADF channel per survivor, >10 kHz from every terrain
                # beacon and already-reserved mission frequency. Chosen at
                # generation time so preplaced survivors have plannable
                # assignments; the reservation also blocks later flights and any
                # dynamically spawned survivor from landing nearby. None means
                # the band is exhausted: OpsCSAR.lua emits no beacon and the
                # survivor stays recoverable without an advertised frequency.
                beacon = alloc_survivor_beacon_frequency(
                    self.game, self.radio_registry.allocated_channels
                )
                if beacon is not None:
                    self.radio_registry.reserve(beacon)
                item = downed_object.add_item()
                item.add_key_value("id", str(downed.id))
                item.add_key_value("x", str(downed.position.x))
                item.add_key_value("z", str(downed.position.y))
                item.add_key_value("coalition", side)
                item.add_key_value("description", downed.pilot.name)
                item.add_key_value("aircraft", downed.aircraft_name)
                # The pilot is already placed in the mission (with an
                # EmbarkToTransport task for the native AI pickup). OpsCSAR.lua
                # hands this same group to Ops.CSAR so players can rescue it too.
                item.add_key_value("groupName", pilot_group.group_name)
                # How OpsCSAR.lua tells whether the survivor is still standing
                # there: Unit.getByName is a live registry lookup, where a group's
                # unit handles can outlive the units and never report the pickup.
                item.add_key_value("unitName", pilot_group.unit_name)
                # Per pilot, not per mission: a survivor in the water is hoisted
                # out whatever the setting says, because nothing can land there.
                item.add_key_value(
                    "hoverExtraction",
                    "true" if downed.needs_hover_extraction(settings) else "false",
                )
                # The clear ADF channel chosen above, in Hz. 0 means no clear
                # channel: no beacon is emitted and no frequency is advertised.
                item.add_key_value(
                    "beaconHertz", str(survivor_beacon_frequency_hertz(beacon))
                )

        rescue_types = csar_object.get_or_create_item("rescueTypes")
        seen: set[str] = set()
        for aircraft in AircraftType.priority_list_for_task(FlightType.CSAR):
            if aircraft.dcs_id in seen:
                continue
            seen.add(aircraft.dcs_id)
            type_item = rescue_types.add_item()
            type_item.add_key_value("dcs_id", aircraft.dcs_id)
            type_item.add_key_value("capacity", str(max(1, aircraft.cabin_size)))

        # The groups that carry client slots, by DCS group name. DCS gives the
        # scripting engine no way to tell an unoccupied client slot from an AI
        # aircraft, but an empty client is an abandoned airframe -- the one a
        # pilot just walked out of, and any other empty slot on the flight --
        # not a rescue helicopter sent for the survivor. OpsCSAR.lua uses this
        # list to keep them out of the AI rescue paths; a crewed client flight
        # is Ops.CSAR's to handle either way.
        client_flights = csar_object.get_or_create_item("clientFlights")
        for flight in self.mission_data.flights:
            if not flight.client_units:
                continue
            item = client_flights.add_item()
            item.add_key_value("groupName", flight.group_name)

        # Readable pilot identity for the AI aircraft, by DCS unit name. A
        # Retribution unit name identifies the package target rather than the
        # crew and the scripting engine has no other name for an AI pilot, so
        # without this the mayday and SAR calls would announce the raw unit
        # name. Human pilots are not listed: DCS reports a player's own name,
        # and Ops.CSAR already uses it.
        ai_pilots = csar_object.get_or_create_item("aiPilots")
        for flight in self.mission_data.flights:
            for unit_name, pilot_name in flight.ai_pilot_names.items():
                item = ai_pilots.add_item()
                item.add_key_value("unitName", unit_name)
                item.add_key_value("pilot", pilot_name)

    def inject_lua_trigger(self, contents: str, comment: str) -> None:
        trigger = TriggerStart(comment=comment)
        trigger.add_action(DoScript(String(contents)))
        self.mission.triggerrules.triggers.append(trigger)

    def bypass_plugin_script(self, mnemonic: str) -> None:
        self.plugin_scripts.append(mnemonic)

    def inject_plugin_script(
        self, plugin_mnemonic: str, script: str, script_mnemonic: str
    ) -> None:
        if script_mnemonic in self.plugin_scripts:
            logging.debug(f"Skipping already loaded {script} for {plugin_mnemonic}")
            return

        self.plugin_scripts.append(script_mnemonic)

        plugin_path = Path("./resources/plugins", plugin_mnemonic)

        script_path = Path(plugin_path, script)
        if not script_path.exists():
            logging.error(f"Cannot find {script_path} for plugin {plugin_mnemonic}")
            return

        trigger = TriggerStart(comment=f"Load {script_mnemonic}")
        filename = script_path.resolve()
        fileref = self.mission.map_resource.add_resource_file(filename)
        trigger.add_action(DoScriptFile(fileref))
        self.mission.triggerrules.triggers.append(trigger)

    def inject_other_plugin_resources(self, plugin_mnemonic: str, file: str) -> None:
        plugin_path = Path("./resources/plugins", plugin_mnemonic)

        resource_path = Path(plugin_path, file)
        if not resource_path.exists():
            logging.error(f"Cannot find {resource_path} for plugin {plugin_mnemonic}")
            return

        filename = resource_path.resolve()
        self.mission.map_resource.add_resource_file(filename)

    def inject_plugins(self) -> None:
        for plugin in LuaPluginManager.plugins():
            if plugin.enabled:
                plugin.inject_scripts(self)
                plugin.inject_configuration(self)
                plugin.inject_other_resource_files(self)


class LuaValue:
    key: Optional[str]
    value: str | list[str]

    def __init__(self, key: Optional[str], value: str | list[str]):
        self.key = key
        self.value = value

    def serialize(self) -> str:
        serialized_value = self.key + " = " if self.key else ""
        if isinstance(self.value, str):
            serialized_value += f'"{escape_string_for_lua(self.value)}"'
        else:
            escaped_values = [f'"{escape_string_for_lua(v)}"' for v in self.value]
            serialized_value += "{" + ", ".join(escaped_values) + "}"
        return serialized_value


class LuaItem(ABC):
    value: LuaValue | list[LuaValue]
    name: Optional[str]

    def __init__(self, name: Optional[str]):
        self.value = []
        self.name = name

    def set_value(self, value: str) -> None:
        self.value = LuaValue(None, value)

    def set_data_array(self, values: list[str]) -> None:
        self.value = LuaValue(None, values)

    def add_data_array(self, key: str, values: list[str]) -> None:
        self._add_value(LuaValue(key, values))

    def add_key_value(self, key: str, value: str) -> None:
        self._add_value(LuaValue(key, value))

    def _add_value(self, value: LuaValue) -> None:
        if isinstance(self.value, list):
            self.value.append(value)
        else:
            self.value = value

    @abstractmethod
    def add_item(self, item_name: Optional[str] = None) -> LuaItem:
        """adds a new item to the LuaArray without checking the existence"""
        raise NotImplementedError

    @abstractmethod
    def get_item(self, item_name: str) -> Optional[LuaItem]:
        """gets item from LuaArray. Returns None if it does not exist"""
        raise NotImplementedError

    @abstractmethod
    def get_or_create_item(self, item_name: Optional[str] = None) -> LuaItem:
        """gets item from the LuaArray or creates one if it does not exist already"""
        raise NotImplementedError

    @abstractmethod
    def serialize(self) -> str:
        if isinstance(self.value, LuaValue):
            return self.value.serialize()
        else:
            serialized_data = [d.serialize() for d in self.value]
            return "{" + ", ".join(serialized_data) + "}"


class LuaData(LuaItem):
    objects: list[LuaData]
    base_name: Optional[str]

    def __init__(self, name: Optional[str], is_base_name: bool = True):
        self.objects = []
        self.base_name = name if is_base_name else None
        super().__init__(name)

    def add_item(self, item_name: Optional[str] = None) -> LuaItem:
        item = LuaData(item_name, False)
        self.objects.append(item)
        return item

    def get_item(self, item_name: str) -> Optional[LuaItem]:
        for lua_object in self.objects:
            if lua_object.name == item_name:
                return lua_object
        return None

    def get_or_create_item(self, item_name: Optional[str] = None) -> LuaItem:
        if item_name:
            item = self.get_item(item_name)
            if item:
                return item
        return self.add_item(item_name)

    def serialize(self, level: int = 0) -> str:
        """serialize the LuaData to a string"""
        serialized_data: list[str] = []
        serialized_name = ""
        linebreak = "\n"
        tab = "\t"
        tab_end = ""
        for _ in range(level):
            tab += "\t"
            tab_end += "\t"
        if self.base_name:
            # Only used for initialization of the object in lua
            serialized_name += self.base_name + " = "
        if self.objects:
            # nested objects
            serialized_objects = [o.serialize(level + 1) for o in self.objects]
            if self.name:
                if self.name is not self.base_name:
                    serialized_name += self.name + " = "
            serialized_data.append(
                serialized_name
                + "{"
                + linebreak
                + tab
                + ("," + linebreak + tab).join(serialized_objects)
                + linebreak
                + tab_end
                + "}"
            )
        else:
            # key with value
            if self.name:
                serialized_data.append(self.name + " = " + super().serialize())
            # only value
            else:
                serialized_data.append(super().serialize())

        return "\n".join(serialized_data)

    def create_operations_lua(self) -> str:
        """crates the liberation lua script for the dcs mission"""
        lua_prefix = """
-- setting configuration table
env.info("DCSRetribution|: setting configuration table")
"""

        return lua_prefix + self.serialize()
