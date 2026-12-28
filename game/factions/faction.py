from __future__ import annotations

import itertools
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from typing import Optional, Dict, Type, List, Any, Iterator, TYPE_CHECKING, Set

import dcs
from dcs.country import Country
from dcs.unittype import ShipType, StaticType, UnitType as DcsUnitType

from game.armedforces.forcegroup import ForceGroup
from game.data.building_data import (
    WW2_ALLIES_BUILDINGS,
    DEFAULT_AVAILABLE_BUILDINGS,
    WW2_GERMANY_BUILDINGS,
    WW2_FREE,
    REQUIRED_BUILDINGS,
    IADS_BUILDINGS,
)
from game.data.doctrine import (
    Doctrine,
    MODERN_DOCTRINE,
    COLDWAR_DOCTRINE,
    WWII_DOCTRINE,
)
from game.data.groups import GroupRole
from game.data.units import UnitClass
from game.dcs.aircrafttype import AircraftType
from game.dcs.countries import country_with_name
from game.dcs.groundunittype import GroundUnitType
from game.dcs.shipunittype import ShipUnitType
from game.dcs.unittype import UnitType
from pydcs_extensions import inject_F15I, eject_F15I, eject_F4E, inject_F4E
from pydcs_extensions.f16i_idf.f16i_idf import inject_F16I, eject_F16I

if TYPE_CHECKING:
    from game.theater.start_generator import ModSettings


@dataclass
class Faction:
    #: List of locales to use when generating random names. If not set, Faker will
    #: choose the default locale.
    locales: Optional[List[str]]

    # The unit type to spawn for cargo shipping.
    cargo_ship: ShipUnitType

    # Country used by this faction
    country: Country

    # Nice name of the faction
    name: str = field(default="")

    # List of faction file authors
    authors: str = field(default="")

    # A description of the faction
    description: str = field(default="")

    # Available aircraft
    aircraft: Set[AircraftType] = field(default_factory=set)

    # Available awacs aircraft
    awacs: Set[AircraftType] = field(default_factory=set)

    # Available tanker aircraft
    tankers: Set[AircraftType] = field(default_factory=set)

    # Available frontline units
    frontline_units: Set[GroundUnitType] = field(default_factory=set)

    # Available artillery units
    artillery_units: Set[GroundUnitType] = field(default_factory=set)

    # Infantry units used
    infantry_units: Set[GroundUnitType] = field(default_factory=set)

    # Logistics units used
    logistics_units: Set[GroundUnitType] = field(default_factory=set)

    # Possible Air Defence units, Like EWRs
    air_defense_units: Set[GroundUnitType] = field(default_factory=set)

    # A list of all supported sets of units
    preset_groups: list[ForceGroup] = field(default_factory=list)

    # Possible Missile site generators for this faction
    missiles: Set[GroundUnitType] = field(default_factory=set)

    # Required mods or asset packs
    requirements: Dict[str, str] = field(default_factory=dict)

    # Possible carrier units mapped to names
    carriers: Dict[ShipUnitType, Set[str]] = field(default_factory=dict)

    # Available Naval Units
    naval_units: Set[ShipUnitType] = field(default_factory=set)

    # Whether this faction has JTAC access
    has_jtac: bool = field(default=False)

    # Unit to use as JTAC for this faction
    jtac_unit: Optional[AircraftType] = field(default=None)

    # doctrine
    doctrine: Doctrine = field(default=MODERN_DOCTRINE)

    # List of available building layouts for this faction
    building_set: Set[str] = field(default_factory=set)

    # List of default livery overrides
    liveries_overrides: Dict[AircraftType, List[str]] = field(default_factory=dict)

    # List of default livery overrides for ground vehicles
    liveries_overrides_ground_forces: Dict[str, List[str]] = field(default_factory=dict)

    #: Set to True if the faction should force the "Unrestricted satnav" option
    #: for the mission. This option enables GPS for capable aircraft regardless
    #: of the time period or operator. For example, the CJTF "countries" don't
    #: appear to have GPS capability, so they need this.
    #:
    #: Note that this option cannot be set per-side. If either faction needs it,
    #: both will use it.
    unrestricted_satnav: bool = False

    # Store mod settings so mod properties can be injected again on game load,
    # in case mods like CJS F/A-18E/F/G or IDF F-16I are selected by the player
    mod_settings: Optional[ModSettings] = field(default=None)
    #: Overrides default weapons introduction years for faction. Maps names of
    #: weapons groups to their introduction years.
    weapons_introduction_year_overrides: Dict[str, int] = field(default_factory=dict)

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)
        if not hasattr(self, "weapons_introduction_year_overrides"):
            self.weapons_introduction_year_overrides = {}

    def has_access_to_dcs_type(self, unit_type: Type[DcsUnitType]) -> bool:
        # Vehicle and Ship Units
        if any(unit_type == u.dcs_unit_type for u in self.accessible_units):
            return True

        # Statics
        if issubclass(unit_type, StaticType):
            # TODO Improve the statics checking
            # We currently do not have any list or similar to check if a faction has
            # access to a specific static. There we accept any static here
            return True
        return False

    def has_access_to_unit_class(self, unit_class: UnitClass) -> bool:
        return any(unit.unit_class is unit_class for unit in self.accessible_units)

    @cached_property
    def accessible_units(self) -> list[UnitType[Any]]:
        all_units: Iterator[UnitType[Any]] = itertools.chain(
            self.ground_units,
            self.infantry_units,
            self.air_defense_units,
            self.naval_units,
            self.missiles,
            (
                unit
                for preset_group in self.preset_groups
                for unit in preset_group.units
            ),
        )
        return list(set(all_units))

    @property
    def air_defenses(self) -> list[str]:
        """Returns the Air Defense types"""
        # This is used for the faction overview in NewGameWizard
        air_defenses = [a.variant_id for a in self.air_defense_units]
        air_defenses.extend(
            [
                pg.name
                for pg in self.preset_groups
                if any(task.role == GroupRole.AIR_DEFENSE for task in pg.tasks)
            ]
        )
        return sorted(air_defenses)

    @cached_property
    def all_aircrafts(self) -> list[UnitType[Any]]:
        # Migrator can't cope with this, so we need to do it here...
        self.aircraft = set(self.aircraft)
        self.awacs = set(self.awacs)
        self.tankers = set(self.tankers)
        return list(self.aircraft.union(self.awacs.union(self.tankers)))

    @classmethod
    def from_dict(cls: Type[Faction], json: Dict[str, Any]) -> Faction:
        try:
            country = country_with_name(json["country"])
        except KeyError as ex:
            raise KeyError(
                f'Faction\'s country ("{json.get("country")}") is not a valid DCS '
                "country ID"
            ) from ex

        faction = Faction(
            locales=json.get("locales"),
            country=country,
            cargo_ship=ShipUnitType.named(json.get("cargo_ship", "Bulker Handy Wind")),
        )

        faction.name = json.get("name", "")
        if not faction.name:
            raise AssertionError("Faction has no valid name")

        faction.authors = json.get("authors", "")
        faction.description = json.get("description", "")

        faction.aircraft = {AircraftType.named(n) for n in json.get("aircrafts", [])}
        faction.awacs = {AircraftType.named(n) for n in json.get("awacs", [])}
        faction.tankers = {AircraftType.named(n) for n in json.get("tankers", [])}

        faction.frontline_units = {
            GroundUnitType.named(n) for n in json.get("frontline_units", [])
        }
        faction.artillery_units = {
            GroundUnitType.named(n) for n in json.get("artillery_units", [])
        }
        faction.infantry_units = {
            GroundUnitType.named(n) for n in json.get("infantry_units", [])
        }
        faction.logistics_units = {
            GroundUnitType.named(n) for n in json.get("logistics_units", [])
        }
        faction.air_defense_units = {
            GroundUnitType.named(n) for n in json.get("air_defense_units", [])
        }
        faction.missiles = {GroundUnitType.named(n) for n in json.get("missiles", [])}

        faction.naval_units = {
            ShipUnitType.named(n) for n in json.get("naval_units", [])
        }

        faction.preset_groups = [
            ForceGroup.from_preset_group(g) for g in json.get("preset_groups", [])
        ]

        faction.requirements = json.get("requirements", {})

        # First try to load the carriers in the new format which
        # specifies different names for different carrier types
        loaded_carriers = load_carriers(json)

        carriers: List[ShipUnitType] = [
            unit
            for unit in faction.naval_units
            if unit.unit_class
            in [
                UnitClass.AIRCRAFT_CARRIER,
                UnitClass.HELICOPTER_CARRIER,
            ]
        ]
        carrier_names = json.get("carrier_names", [])
        helicopter_carrier_names = json.get("helicopter_carrier_names", [])
        for c in carriers:
            if c.variant_id not in loaded_carriers:
                if c.unit_class == UnitClass.AIRCRAFT_CARRIER:
                    loaded_carriers[c] = carrier_names
                elif c.unit_class == UnitClass.HELICOPTER_CARRIER:
                    loaded_carriers[c] = helicopter_carrier_names

        faction.carriers = loaded_carriers
        faction.naval_units.union(faction.carriers.keys())

        faction.has_jtac = json.get("has_jtac", False)
        jtac_name = json.get("jtac_unit", None)
        if jtac_name is not None:
            faction.jtac_unit = AircraftType.named(jtac_name)
        else:
            faction.jtac_unit = None

        # Load doctrine
        doctrine = json.get("doctrine", "modern")
        if doctrine == "modern":
            faction.doctrine = MODERN_DOCTRINE
        elif doctrine == "coldwar":
            faction.doctrine = COLDWAR_DOCTRINE
        elif doctrine == "ww2":
            faction.doctrine = WWII_DOCTRINE
        else:
            faction.doctrine = MODERN_DOCTRINE

        # Load the building set
        faction.building_set = set()
        building_set = json.get("building_set", "default")
        if building_set == "default":
            faction.building_set.update(DEFAULT_AVAILABLE_BUILDINGS)
        elif building_set == "ww2free":
            faction.building_set.update(WW2_FREE)
        elif building_set == "ww2ally":
            faction.building_set.update(WW2_ALLIES_BUILDINGS)
        elif building_set == "ww2germany":
            faction.building_set.update(WW2_GERMANY_BUILDINGS)
        else:
            faction.building_set.update(DEFAULT_AVAILABLE_BUILDINGS)

        # Add required buildings for the game logic (e.g. ammo, factory..)
        faction.building_set.update(REQUIRED_BUILDINGS)
        faction.building_set.update(IADS_BUILDINGS)

        # Load liveries override
        faction.liveries_overrides = {}
        liveries_overrides = json.get("liveries_overrides", {})
        for name, livery in liveries_overrides.items():
            aircraft = AircraftType.named(name)
            faction.liveries_overrides[aircraft] = [s.lower() for s in livery]

        # Load liveries override for ground forces
        faction.liveries_overrides_ground_forces = {}
        liveries_overrides_ground_forces = json.get(
            "liveries_overrides_ground_forces", {}
        )
        for vehicle_type, livery in liveries_overrides_ground_forces.items():
            faction.liveries_overrides_ground_forces[vehicle_type] = [
                s.lower() for s in livery
            ]

        faction.unrestricted_satnav = json.get("unrestricted_satnav", False)

        faction.weapons_introduction_year_overrides = json.get(
            "weapons_introduction_year_overrides", {}
        )

        return faction

    def to_dict(self) -> dict[str, Any]:
        return {
            "country": self.country.name,
            "name": self.name,
            "description": self.description,
            "authors": self.authors,
            "aircrafts": [ac.variant_id for ac in self.aircraft],
            "awacs": [ac.variant_id for ac in self.awacs],
            "tankers": [ac.variant_id for ac in self.tankers],
            "frontline_units": [unit.variant_id for unit in self.frontline_units],
            "artillery_units": [unit.variant_id for unit in self.artillery_units],
            "logistics_units": [unit.variant_id for unit in self.logistics_units],
            "infantry_units": [unit.variant_id for unit in self.infantry_units],
            "preset_groups": [group.name for group in self.preset_groups],
            "air_defense_units": [unit.variant_id for unit in self.air_defense_units],
            "naval_units": [unit.variant_id for unit in self.naval_units],
            "missiles": [unit.variant_id for unit in self.missiles],
            "has_jtac": self.has_jtac,
            "jtac_unit": self.jtac_unit.variant_id if self.jtac_unit else None,
            "doctrine": self.doctrine.name,
            "building_set": list(self.building_set),
            "liveries_overrides": {
                ac.variant_id: livery for ac, livery in self.liveries_overrides.items()
            },
            "liveries_overrides_ground_forces": self.liveries_overrides_ground_forces,
            "unrestricted_satnav": self.unrestricted_satnav,
            "requirements": self.requirements,
            "carriers": {
                carrier.variant_id: names for carrier, names in self.carriers.items()
            },
        }

    @property
    def ground_units(self) -> Iterator[GroundUnitType]:
        yield from self.artillery_units
        yield from self.frontline_units
        yield from self.logistics_units

    def infantry_with_class(self, unit_class: UnitClass) -> Iterator[GroundUnitType]:
        for unit in self.infantry_units:
            if unit.unit_class is unit_class:
                yield unit

    def apply_mod_settings(self, mod_settings: Optional[ModSettings] = None) -> None:
        if mod_settings is None:
            if self.mod_settings is None:
                # No mod settings were provided and none were saved for this faction
                # so stop here
                return
            elif self.mod_settings is not None:
                # Saved mod settings were found for this faction,
                # so load them for use
                mod_settings = self.mod_settings
        else:
            # Update the mod settings of this faction
            # so the settings can be applied again on load, if needed
            self.mod_settings = mod_settings

        # aircraft
        if not mod_settings.a4_skyhawk:
            self.remove_aircraft("A-4E-C")
        if not mod_settings.hercules:
            self.remove_aircraft("Hercules")
        if not mod_settings.oh_6:
            self.remove_aircraft("OH-6A")
        # Vietnam Asset Pack ground objects -- the pack is maintained inside
        # Vietnam War Vessels these days, so the VWV toggle owns them.
        if not mod_settings.vietnamwarvessels:
            self.remove_vehicle("vap_mutt_gun")
            self.remove_vehicle("vap_type63_mlrs")
            self.remove_vehicle("vap_vc_bicycle_mortar")
            self.remove_vehicle("vap_zis_150_aa")
            self.remove_vehicle("vap_us_hooch_LP")
            self.remove_vehicle("vap_ammo_50cal_line")
            self.remove_vehicle("vap_ammo_50cal_pack")
            self.remove_vehicle("vap_barrels_line")
            self.remove_vehicle("vap_barrels")
            self.remove_vehicle("vap_ammo_box_pile")
            self.remove_vehicle("vap_ammo_box_wood_long")
            self.remove_vehicle("vap_ammo_box_wood_small")
            self.remove_vehicle("vap_barrel_red")
            self.remove_vehicle("vap_barrel_green")
            self.remove_vehicle("vap_mre_boxes")
            self.remove_vehicle("vap_mixed_cargo_1")
            self.remove_vehicle("vap_mixed_cargo_2")
            self.remove_vehicle("vap_watchtower")
            self.remove_vehicle("vap_house_high")
            self.remove_vehicle("vap_house_long")
            self.remove_vehicle("vap_house_small")
            self.remove_vehicle("vap_house_T")
            self.remove_vehicle("vap_house_tiny")
            self.remove_vehicle("vap_house1")
            self.remove_vehicle("vap_us_hooch_radio")
            self.remove_vehicle("vap_us_hooch_closed")
            self.remove_vehicle("vap_vc_bunker_single")
            self.remove_vehicle("vap_vc_mg_nest")
            self.remove_vehicle("vap_mule")
            self.remove_vehicle("vap_mutt")
            self.remove_vehicle("vap_m35_truck")
            self.remove_vehicle("vap_vc_zis")
            self.remove_vehicle("vap_vc_bicycle")
            self.remove_vehicle("vap_vc_zil")
            self.remove_vehicle("vap_vc_bicycle_ak")
            self.remove_ship("vap_us_seafloat")
        if not mod_settings.uh_60l:
            self.remove_aircraft("UH-60L")
            self.remove_aircraft("UH-60L_DAP")
            self.remove_aircraft("KC130J")
        if not mod_settings.fa18ef_tanker:
            self.remove_aircraft("FA-18ET")
            self.remove_aircraft("FA-18FT")
        if not mod_settings.f4bc_phantom:
            self.remove_aircraft("VSN_F4B")
            self.remove_aircraft("VSN_F4C")
        if not mod_settings.f9f_panther:
            self.remove_aircraft("VSN_F9F")
        if not mod_settings.f15d_baz:
            self.remove_aircraft("F-15D")
        if not mod_settings.f_15_idf:
            eject_F15I()
            if AircraftType.named("F-15I Ra'am") in self.aircraft:
                self.aircraft.remove(AircraftType.named("F-15I Ra'am"))
        else:
            inject_F15I()
            if AircraftType.named("F-15E Strike Eagle (Suite 4+)") in self.aircraft:
                self.aircraft.add(AircraftType.named("F-15I Ra'am"))
        if not mod_settings.f_16_idf:
            self.remove_aircraft("F-16I")
            self.remove_aircraft("F-16D_52")
            self.remove_aircraft("F-16D_50")
            self.remove_aircraft("F-16D_50_NS")
            self.remove_aircraft("F-16D_52_NS")
            self.remove_aircraft("F-16D_Barak_30")
            self.remove_aircraft("F-16D_Barak_40")
            eject_F16I()
        else:
            inject_F16I()
        # F-4E expanded weapons mod
        if not mod_settings.f4e_expanded_weapons:
            eject_F4E()
        else:
            inject_F4E()
        if not mod_settings.f22_raptor:
            self.remove_aircraft("F-22A")
        if not mod_settings.f84g_thunderjet:
            self.remove_aircraft("VSN_F84G")
        if not mod_settings.f100_supersabre:
            self.remove_aircraft("VSN_F100")
        if not mod_settings.f104_starfighter:
            self.remove_aircraft("VSN_F104C")
            self.remove_aircraft("VSN_F104G")
            self.remove_aircraft("VSN_F104S")
            self.remove_aircraft("VSN_F104S_AG")
        if not mod_settings.f105_thunderchief:
            self.remove_aircraft("VSN_F105D")
            self.remove_aircraft("VSN_F105G")
        if not mod_settings.f106_deltadart:
            self.remove_aircraft("VSN_F106A")
            self.remove_aircraft("VSN_F106B")
        if not mod_settings.a6a_intruder:
            self.remove_aircraft("VSN_A6A")
        if not mod_settings.ea6b_prowler:
            self.remove_aircraft("EA_6B")
        if not mod_settings.jas39_gripen:
            self.remove_aircraft("JAS39Gripen")
            self.remove_aircraft("JAS39Gripen_BVR")
            self.remove_aircraft("JAS39Gripen_AG")
        if not mod_settings.mirage_3:
            self.remove_aircraft("VSN_MirageIIIC")
            self.remove_aircraft("VSN_MirageIIIC_AG")
            self.remove_aircraft("VSN_MirageIIIS")
        if not mod_settings.super_etendard:
            self.remove_aircraft("VSN_SEM")
        if not mod_settings.sk_60:
            self.remove_aircraft("SK-60")
        if not mod_settings.su15_flagon:
            self.remove_aircraft("Su_15")
            self.remove_aircraft("Su_15TM")
        if not mod_settings.su30_flanker_h:
            self.remove_aircraft("Su-30MKA")
            self.remove_aircraft("Su-30MKI")
            self.remove_aircraft("Su-30MKM")
            self.remove_aircraft("Su-30SM")
        if not mod_settings.su35s_flanker_m:
            self.remove_aircraft("Su-35S")
            self.remove_aircraft("Su-35S_AG")
        if not mod_settings.su57_felon:
            self.remove_aircraft("Su-57")
        if not mod_settings.ov10a_bronco:
            self.remove_aircraft("Bronco-OV-10A")
        if not mod_settings.a7e_corsair2:
            self.remove_aircraft("A-7E")
        # frenchpack
        if not mod_settings.frenchpack:
            self.remove_vehicle("AMX10RCR")
            self.remove_vehicle("SEPAR")
            self.remove_vehicle("ERC")
            self.remove_vehicle("M120")
            self.remove_vehicle("AA20")
            self.remove_vehicle("TRM2000")
            self.remove_vehicle("TRM2000_Citerne")
            self.remove_vehicle("TRM2000_AA20")
            self.remove_vehicle("TRMMISTRAL")
            self.remove_vehicle("VABH")
            self.remove_vehicle("VAB_RADIO")
            self.remove_vehicle("VAB_50")
            self.remove_vehicle("VIB_VBR")
            self.remove_vehicle("VAB_HOT")
            self.remove_vehicle("VAB_MORTIER")
            self.remove_vehicle("VBL50")
            self.remove_vehicle("VBLANF1")
            self.remove_vehicle("VBL-radio")
            self.remove_vehicle("VBAE")
            self.remove_vehicle("VBAE_MMP")
            self.remove_vehicle("AMX-30B2")
            self.remove_vehicle("Tracma")
            self.remove_vehicle("JTACFP")
            self.remove_vehicle("SHERIDAN")
            self.remove_vehicle("Leclerc_XXI")
            self.remove_vehicle("Toyota_bleu")
            self.remove_vehicle("Toyota_vert")
            self.remove_vehicle("Toyota_desert")
            self.remove_vehicle("Kamikaze")
            self.remove_vehicle("AMX1375")
            self.remove_vehicle("AMX1390")
            self.remove_vehicle("VBCI")
            self.remove_vehicle("T62")
            self.remove_vehicle("T64BV")
            self.remove_vehicle("T72M")
            self.remove_vehicle("KORNET")
        # high digit sams
        if not mod_settings.high_digit_sams:
            self.remove_preset("SA-10B/S-300PS")
            self.remove_preset("SA-12/S-300V")
            self.remove_preset("SA-20/S-300PMU-1")
            self.remove_preset("SA-20B/S-300PMU-2")
            self.remove_preset("SA-23/S-300VM")
            self.remove_preset("SA-17")
            self.remove_preset("KS-19_HDS")
            self.remove_preset("HQ-2")
            self.remove_preset("SA-2/S-75 V-759/5V23")
            self.remove_preset("SA-3/S-125 V-601P/5V27")
            self.remove_vehicle("SAM SA-14 Strela-3 manpad")
            self.remove_vehicle("SAM SA-24 Igla-S manpad")
            self.remove_vehicle("Polyana-D4M1 C2 node")
        # CJS FA-18E/F/G Super Hornet Mod
        if not mod_settings.fa_18efg:
            self.remove_aircraft("FA-18E")
            self.remove_aircraft("FA-18F")
            self.remove_aircraft("EA-18G")
        # spanish naval assets pack
        if not mod_settings.spanishnavypack:
            self.remove_ship("L61")
            self.remove_ship("F100")
            self.remove_ship("F105")
            self.remove_ship("L52")
            self.remove_ship("L02")
            self.remove_ship("DDG39")
        if not mod_settings.irondome:
            self.remove_vehicle("Iron_Dome_David_Sling_CP")
            self.remove_vehicle("IRON_DOME_LN")
            self.remove_vehicle("DAVID_SLING_LN")
            self.remove_vehicle("ELM2084_MMR_AD_RT")
            self.remove_vehicle("ELM2084_MMR_AD_SC")
            self.remove_vehicle("ELM2084_MMR_WLR")
            self.remove_preset("Iron Dome")
            self.remove_preset("Iron Dome (Semicircle)")
            self.remove_preset("David's Sling")
            self.remove_preset("David's Sling (Semicircle)")
        # swedish military assets pack
        if not mod_settings.swedishmilitaryassetspack:
            self.remove_vehicle("Grkpbv90")
            self.remove_vehicle("Artillerisystem08_SGR77B")
            self.remove_vehicle("Artillerisystem08_M982")
            self.remove_vehicle("LvKv9040")
            self.remove_vehicle("LvS_103_Lavett103_Rb103A")
            self.remove_vehicle("LvS_103_Lavett103_Rb103B")
            self.remove_vehicle("LvS_103_Lavett103_HX_Rb103A")
            self.remove_vehicle("LvS_103_Lavett103_HX_Rb103B")
            self.remove_vehicle("LvS_103_StriE103")
            self.remove_vehicle("LvS_103_PM103")
            self.remove_vehicle("LvS_103_PM103_HX")
            self.remove_vehicle("LvS_103_Elverk103")
            self.remove_vehicle("RBS-70")
            self.remove_vehicle("RBS-90")
            self.remove_vehicle("RBS-98")
            self.remove_vehicle("UndE23")
            self.remove_vehicle("SwedishinfantryAK4")
            self.remove_vehicle("SwedishinfantryAK5")
            self.remove_vehicle("SwedishinfantryAK5GT")
            self.remove_vehicle("SwedishinfantryKSP90")
            self.remove_vehicle("SwedishinfantryKSP58")
            self.remove_vehicle("SwedishinfantryPskott86")
            self.remove_vehicle("RBS-57")
            self.remove_vehicle("RBS-58")
            self.remove_vehicle("AG-90")
            self.remove_vehicle("CV9040")
            self.remove_vehicle("CH_Strf9040C")
            self.remove_vehicle("Strv103")
            self.remove_vehicle("Strv2000")
            self.remove_vehicle("Volvo740")
            self.remove_vehicle("CH_BVS10")
            self.remove_vehicle("CH_CV9050")
            self.remove_vehicle("CH_Ikv91")
            self.remove_vehicle("CH_Strv123")
            self.remove_vehicle("CH_Strv122")
            self.remove_vehicle("CH_SisuGTP")
            self.remove_vehicle("RBS-15KA")
            self.remove_ship("Strb90")
            self.remove_ship("HSwMS_Visby")
            self.remove_aircraft("HKP15B")
            self.remove_aircraft("CH_JAS39C")
            self.remove_preset("LvS-103 Rb103A")
            self.remove_preset("LvS-103 Rb103A Mobile")
            self.remove_preset("LvS-103 Rb103B")
            self.remove_preset("LvS-103 Rb103B Mobile")
            self.remove_preset("RBS-15")
            self.remove_preset("RBS-70")
            self.remove_preset("RBS-90")
            self.remove_preset("RBS-98")
        if not mod_settings.coldwarassets:
            self.remove_aircraft("B_47")
            self.remove_aircraft("B_58")
            self.remove_aircraft("Tu-4K")
            self.remove_aircraft("Tu-16")
            self.remove_aircraft("tu_22D")
            self.remove_aircraft("tu_22KD")
            self.remove_aircraft("Tu_95K")
            self.remove_aircraft("Tu_126")
            self.remove_aircraft("Tu_128M")
            self.remove_aircraft("Yak_28")
        # SWPack
        if not mod_settings.SWPack:
            self.remove_aircraft("AWINGA")
            self.remove_aircraft("AWING")
            self.remove_aircraft("XWING")
            self.remove_aircraft("XWINGAI")
            self.remove_aircraft("TIE_BA")
            self.remove_aircraft("tie_bomber_2")
            self.remove_aircraft("YWINGA")
            self.remove_aircraft("YWING")
            self.remove_aircraft("CORVETTE")
            self.remove_aircraft("CORVETTEA")
            self.remove_aircraft("FAUCON")
            self.remove_aircraft("FAUCON_AI")
            self.remove_aircraft("TIE")
            self.remove_aircraft("TIE_AI")
            self.remove_aircraft("HUNTER")
            self.remove_aircraft("HUNTERA")
            self.remove_aircraft("TIE_INTER")
            self.remove_aircraft("TIE_INTERA")
            self.remove_aircraft("naboo_starfighter")
            self.remove_aircraft("naboo_starfighter_AI")
            self.remove_vehicle("MBT9_REBEL")
            self.remove_vehicle("MBT9_AAA EMPIRE")
            self.remove_vehicle("MBT9_EMPIRE")
            self.remove_vehicle("MBT9_AAA REBEL")
            self.remove_vehicle("Jugger")
            self.remove_vehicle("TB_TT")
            self.remove_vehicle("TR_TT")
            self.remove_vehicle("Gozanti")
            self.remove_ship("Destroyer_carrier")
        # vietnamwarvessels
        if not mod_settings.vietnamwarvessels:
            self.remove_ship("PBR_MKII")  # "[VWV] Patrol Boat, River MkII"
            self.remove_ship("USS Sumner")  # "[VWV] DD-692 USS Allen M. Sumner"
            self.remove_ship("USS Fletcher")  # "USS Fletcher FRAM II Destroyer"
            self.remove_ship("USS Laffey")  # "[VWV] DD-724 USS Laffey"
            self.remove_ship("USS Maddox")  # "USS Maddox (DD-731)"
            self.remove_ship("USS Maddox T")  # "USS Maddox Tonkin Incident (DD-731)"
            self.remove_ship("USS The Sullivans")  # "USS The Sullivans (DD-537)"
            self.remove_ship("P4")  # "P 4 Torpedo Boat"
            self.remove_ship("ATCH")  # "[VWV] ATC(H) Tango"
            self.remove_ship("ATCH_Heavy")  # "[VWV] ATC(H) Tango Heavy"
            self.remove_ship("CCB")  # "[VWV] CCB Charlie"
            self.remove_ship("USS New Jersey")  # "[VWV] BB-62 USS New Jersey 1968"
            self.remove_ship("USS Oklahoma City")  # "[VWV] CLG-5 USS Oklahoma City"
            self.remove_ship(
                "USS Bon Homme Richard"
            )  # "[VWV] CVA-31 Bon Homme Richard"
            self.remove_ship("essex_scb125")  # "[VWV] CV Essex Class SCB-125"
            self.remove_ship(
                "USS Enterprise 1966"
            )  # "[VWV] CVAN-65 USS Enterprise '66"
            self.remove_ship(
                "USS Enterprise 1969"
            )  # "[VWV] CVAN-65 USS Enterprise '69"
            self.remove_ship("USS Mullany")  # "[VWV] DD-528 USS Mullany"
            self.remove_ship(
                "USS Forrest Sherman"
            )  # "[VWV] DD-931 USS Forrest Sherman"
            self.remove_ship("USS Bigelow")  # "[VWV] DD-942 USS Bigelow"
            self.remove_ship("USS Knox")  # "[VWV] DE-1052 USS Knox"
            self.remove_ship("USS Gray")  # "[VWV] DE-1054 USS Gray"
            self.remove_ship("USS Kirk")  # "[VWV] DE-1087 USS Kirk"
            self.remove_ship("USS Bradley 1969")  # "[VWV] DE-1041 USS Bradley 1969"
            self.remove_ship("USS Sample 1969")  # "[VWV] DE-1048 USS Sample 1969"
            self.remove_ship("USS Brooke 1969")  # "[VWV] DEG-1 USS Brooke 1969"
            self.remove_ship("USS Sacramento 1968")  # "[VWV] AOE-1 USS Sacramento"
            self.remove_ship("ATC_Cargo")  # "[VWV] ATC(C) Tango"
            self.remove_ship("[VWV] IX514 (unarmed)")  # "[VWV] IX514 (unarmed)"
            self.remove_ship("[VWV]IX514")  # "[VWV] IX514"
            self.remove_ship("USS Radford")  # "[VWV] DD-446 USS Radford"
            self.remove_ship("USS Epperson")  # "[VWV] DD-719 USS Epperson"
            self.remove_ship(
                "USS Everett F Larson"
            )  # "[VWV] DD-830 USS Everett F. Larson"
            self.remove_ship("AD-30 Solon Turman")  # "[VWV] AD-30 Solon Turman"
            self.remove_ship("USNS Card")  # "[VWV] T-AKV-40 USNS Card"
            self.remove_ship("sampan_open")  # "[VWV] Sampan"
            self.remove_ship("SAMPAN_CANOPY")  # "[VWV] Sampan, Canopy"
            self.remove_ship("SAMPAN_COVERED")  # "[VWV] Sampan, Covered"
            self.remove_ship("sampan_covered_ak47")  # "[VWV] Sampan, Covered, AK47"
            self.remove_ship("sampan_open_box")  # "[VWV] Sampan, Open, Ammo Box"
            self.remove_ship("Junk")  # "[VWV] Vietnam Junk"
            self.remove_aircraft("vwv_a1_skyraider")  # "A-1H Skyraider"
            self.remove_aircraft("a_37_dragonfly")  # "A-37 Dragonfly"
            self.remove_aircraft("vwv_ad4_skyraider")  # "AD-4 Skyraider"
            self.remove_aircraft("vwv_ra-5")  # "RA-5C Vigilante"
            self.remove_aircraft("vwv_crusader")  # "F-8E Crusader"
            self.remove_aircraft("vwv_crusader_np")  # "F-8E(FN) Crusader"
            self.remove_aircraft("vwv_mig17f")  # "MiG-17F Fresco-C"
            self.remove_aircraft("vwv_mig21mf")  # "MiG-21MF Fishbed-J"
            self.remove_aircraft("vwv_o-1")  # "O-1E Bird Dog"
            self.remove_aircraft("vwv_ec-121")  # "EC-121 Warning Star"
            self.remove_aircraft("vwv_l-1049")  # "L-1049G Constellation"
            self.remove_aircraft("vwv_rf101b")  # "RF-101B Voodoo"
            self.remove_aircraft("vwv_b-57g")  # "B-57G Canberra"
            self.remove_aircraft("sh2f")  # "SH-2F Seasprite"
            self.remove_aircraft("uh2a")  # "UH-2A Seasprite"
            self.remove_aircraft("uh2b")  # "UH-2B Seasprite"
            self.remove_aircraft("uh2c")  # "UH-2C Seasprite"
            self.remove_aircraft("vwv_ch46d")  # "CH-46D Sea Knight"
            self.remove_aircraft("vwv_ch46d_late")  # "CH-46D Sea Knight (Late)"
            self.remove_vehicle("vwv_vn_guardTower")
            self.remove_vehicle("VWV_DSHK_HMG")
            self.remove_vehicle("vap_m35_gun_truck")
            self.remove_vehicle("vap_vc_tunnel")
            self.remove_vehicle("vap_civ_zis_150")
            self.remove_vehicle("_vap_loudspeakersVietnam")
            self.remove_vehicle("vwv_cgo_usConex")
            self.remove_vehicle("vwv_cgo_usBlu82C130")
            self.remove_vehicle("vwv_farp_marsdenmat")
            self.remove_vehicle("vap_oh6_cargo")
            self.remove_vehicle("vap_us_farp_1")
            self.remove_vehicle("vap_us_farp_2")
            self.remove_vehicle("vap_us_farp_3")
            self.remove_vehicle("vap_us_farp_4")
        # Chinese Military Assets Pack
        if not mod_settings.chinesemilitaryassetspack:
            self.remove_vehicle("CH_PCL181_155")
            self.remove_vehicle("CH_PCL181_GP155")
            self.remove_vehicle("CH_PHL11_HE")
            self.remove_vehicle("CH_PHL11_DPICM")
            self.remove_vehicle("CH_PHL16_FD280")
            self.remove_vehicle("CH_PLZ07")
            self.remove_vehicle("HQ17A")
            self.remove_vehicle("CH_HQ22_LN")
            self.remove_vehicle("CH_HQ22_STR")
            self.remove_vehicle("CH_HQ22_SR")
            self.remove_vehicle("CH_LD3000")
            self.remove_vehicle("CH_LD3000_stationary")
            self.remove_vehicle("PGL_625")
            self.remove_vehicle("CH_PGZ09")
            self.remove_vehicle("CH_PGZ95")
            self.remove_vehicle("CH_SX2190")
            self.remove_vehicle("ZTZ_99A2")
            self.remove_vehicle("CH_ZBD04A-AT")
            self.remove_vehicle("CH_ZTQ_15")
            self.remove_vehicle("CH_ZTL11")
            self.remove_vehicle("CH_ZBL09")
            self.remove_vehicle("CH_CJ10")
            self.remove_vehicle("CH_YJ12B")
            self.remove_vehicle("CH_DF21D")
            self.remove_ship("CH_Type022")
            self.remove_ship("Type052D")
            self.remove_ship("Type055")
            self.remove_ship("CH_Type056A")
            self.remove_ship("CH_Type054B")
            self.remove_preset("HQ-22")
            self.remove_preset("DF-21D LBASM")
            self.remove_preset("YJ-12B LBASM")
        # Iran Military Assets Pack
        if not mod_settings.iranmilitaryassetspack:
            self.remove_vehicle("CH_Shahed136")
            self.remove_ship("IranFAC_MG")
            self.remove_ship("IranFAC_MG_AShM")
        # Russian Military Assets Pack
        if not mod_settings.russianmilitaryassetspack:
            self.remove_vehicle("CH_2S35")
            self.remove_vehicle("CH_2S1")
            self.remove_vehicle("CH_2S3")
            self.remove_vehicle("CH_DSHK_HMG_RUS")
            self.remove_vehicle("CH_DSHK_HMG_UKR")
            self.remove_vehicle("CH_9M133")
            self.remove_vehicle("CH_RussianInfantry_Kord")
            self.remove_vehicle("CH_2S38_LG")
            self.remove_vehicle("CH_2S38")
            self.remove_vehicle("CH_PantsirS2")
            self.remove_vehicle("CH_S350_50P6_9M96D")
            self.remove_vehicle("CH_S350_50P6_9M100")
            self.remove_vehicle("CH_S350_50N6")
            self.remove_vehicle("CH_S350_50K6")
            self.remove_vehicle("CH_S350_96L6")
            self.remove_vehicle("CH_TorM2K")
            self.remove_vehicle("CH_BukM3_9A317M")
            self.remove_vehicle("CH_BukM3_9A317MA")
            self.remove_vehicle("CH_BukM3_9S36M")
            self.remove_vehicle("CH_BukM3_9S510M")
            self.remove_vehicle("CH_BukM3_9S18M13")
            self.remove_vehicle("CH_TM62_AT_Mine")
            self.remove_vehicle("CH_T14")
            self.remove_vehicle("CH_TigrM")
            self.remove_vehicle("CH_T80BVM")
            self.remove_vehicle("CH_BMD2")
            self.remove_vehicle("CH_BMD4")
            self.remove_vehicle("CH_3K60_BAL")
            self.remove_vehicle("CH_K300P")
            self.remove_vehicle("CH_MonolitB")
            self.remove_vehicle("CH_IskanderK")
            self.remove_vehicle("CH_T72A")
            self.remove_vehicle("CH_T72B")
            self.remove_vehicle("CH_MTLB")
            self.remove_vehicle("CH_BTR50PK")
            self.remove_vehicle("CH_PT76B")
            self.remove_vehicle("CH_BMP1")
            self.remove_vehicle("CH_BMP1P")
            self.remove_vehicle("CH_ASU85")
            self.remove_vehicle("CH_T62M")
            self.remove_vehicle("CH_9K35")
            self.remove_vehicle("CH_ZSU234")
            self.remove_vehicle("CH_T54A")
            self.remove_ship("CH_Admiral_Gorshkov")
            self.remove_ship("CH_Grigorovich_AShM")
            self.remove_ship("CH_Grigorovich_LACM")
            self.remove_ship("CH_Karakurt_AShM")
            self.remove_ship("CH_Karakurt_LACM")
            self.remove_ship("CH_Steregushchiy")
            self.remove_ship("CH_Gremyashchiy_AShM")
            self.remove_ship("CH_Gremyashchiy_LACM")
            self.remove_aircraft("CH_Tu-160M2")
            self.remove_aircraft("CH_Ka52")
            self.remove_aircraft("CH_Ka52K")
            self.remove_preset("BAL LBASM")
            self.remove_preset("BUK M3")
            self.remove_preset("Bastion-P LBASM")
            self.remove_preset("S-350")
        if not mod_settings.usamilitaryassetspack:
            self.remove_vehicle("CH_M270A1_GLSDB")
            self.remove_vehicle("CH_M270A1_ATACMS")
            self.remove_vehicle("CH_M270A1_GMLRS")
            self.remove_vehicle("CH_M777LTH_M982")
            self.remove_vehicle("CH_M777LTH_M795")
            self.remove_vehicle("CH_M777LTH_MTVR_M982")
            self.remove_vehicle("CH_M777LTH_MTVR_M795")
            self.remove_vehicle("CH_USInfantry_FGM148")
            self.remove_vehicle("CH_USInfantry_M136")
            self.remove_vehicle("CH_USInfantry_M2")
            self.remove_vehicle("CH_USInfantry_M82")
            self.remove_vehicle("CH_USInfantry_MK19")
            self.remove_vehicle("CH_USInfantry_M4")
            self.remove_vehicle("CH_USInfantry_M240")
            self.remove_vehicle("CH_USInfantry_M249")
            self.remove_vehicle("CH_USInfantry_M4M203")
            self.remove_vehicle("CH_USInfantry_FIM92")
            self.remove_vehicle("CH_USInfantry_M120")
            self.remove_vehicle("CH_NASAMS3_LN_AMRAAM_ER")
            self.remove_vehicle("CH_NASAMS3_LN_AIM9X2")
            self.remove_vehicle("CH_NASAMS3_SR")
            self.remove_vehicle("CH_NASAMS3_CP")
            self.remove_vehicle("CH_Centurion_C_RAM")
            self.remove_vehicle("CH_LAVAD")
            self.remove_vehicle("CH_MIM104_M903_PAC2")
            self.remove_vehicle("CH_MIM104_M903_PAC3")
            self.remove_vehicle("CH_MIM104_ECS")
            self.remove_vehicle("CH_MIM104_ANMPQ65")
            self.remove_vehicle("CH_MIM104_ANMPQ65A")
            self.remove_vehicle("CH_MIM104_LTAMDS")
            self.remove_vehicle("CH_MIM104_EPP")
            self.remove_vehicle("CH_MIM104_M903_PAC2_HEMTT")
            self.remove_vehicle("CH_MIM104_M903_PAC3_HEMTT")
            self.remove_vehicle("CH_MIM104_ANMPQ65_HEMTT")
            self.remove_vehicle("CH_MIM104_ANMPQ65A_HEMTT")
            self.remove_vehicle("CH_MIM104_LTAMDS_HEMTT")
            self.remove_vehicle("CH_MIM104_M901_PAC2_KAT1")
            self.remove_vehicle("CH_MIM104_ANMPQ53_KAT1")
            self.remove_vehicle("CH_MIM104_ECS_KAT1")
            self.remove_vehicle("CH_MIM104_EPP_KAT1")
            self.remove_vehicle("CH_THAAD_ANTPY2")
            self.remove_vehicle("CH_THAAD_M1120")
            self.remove_vehicle("CH_THAAD_TFCC")
            self.remove_vehicle("CH_MTVR")
            self.remove_vehicle("CH_HEMTT_M977")
            self.remove_vehicle("CH_HEMTT_M983")
            self.remove_vehicle("CH_OshkoshLATV_M2")
            self.remove_vehicle("CH_OshkoshLATV_MK19")
            self.remove_vehicle("CH_M1A2SEPV3")
            self.remove_vehicle("CH_M10")
            self.remove_vehicle("CH_M551")
            self.remove_vehicle("CH_OshkoshMATV_MK19")
            self.remove_vehicle("CH_M2A3")
            self.remove_vehicle("CH_AbramsX")
            self.remove_ship("CH_Constellation")
            self.remove_ship("CH_Arleigh_Burke_IIA")
            self.remove_ship("CH_Arleigh_Burke_III")
            self.remove_ship("CH_Ticonderoga")
            self.remove_ship("CH_Ticonderoga_CMP")
            self.remove_aircraft("CH_B-21")
            self.remove_preset("MIM-104 Patriot (Mobile)")
            self.remove_preset("MIM-104 Patriot (Stationary)")
            self.remove_preset("NASAMS 3")
            self.remove_preset("THAAD")
        if not mod_settings.ukmilitaryassetspack:
            self.remove_vehicle("CH_Ajax")
            self.remove_vehicle("CH_AS90")
            self.remove_vehicle("CH_Challenger2")
            self.remove_vehicle("CH_Challenger3")
            self.remove_vehicle("CH_LandRoverWolf")
            self.remove_vehicle("CH_LandRoverWMIK_M2")
            self.remove_vehicle("CH_LandRoverWMIK_MK19")
            self.remove_vehicle("CH_Scimitar")
            self.remove_vehicle("CH_Scorpion")
            self.remove_vehicle("CH_SkySabreC2")
            self.remove_vehicle("CH_SkySabreGiraffe")
            self.remove_vehicle("CH_SkySabreLN")
            self.remove_vehicle("CH_StormerHVM")
            self.remove_vehicle("CH_Warrior")
            self.remove_ship("CH_Type26")
            self.remove_ship("Type45")
            self.remove_preset("Sky Sabre Battery")
            self.remove_preset("Sky Sabre Battery (Mobile)")
            self.remove_preset("Stormer HVM Battery")
        if not mod_settings.ukrainemilitaryassetspack:
            self.remove_aircraft("CH_Su-24MU")
            self.remove_aircraft("CH_MiG-29MU2")
            self.remove_aircraft("CH_Su-27P1M")
            self.remove_vehicle("CH_BTR-4")
            self.remove_vehicle("CH_Kozak5")
            self.remove_vehicle("CH_KrAZSpartan")
            self.remove_vehicle("CH_BRDM2L1")
            self.remove_vehicle("CH_Alligator_Sniper")
            self.remove_vehicle("CH_Stugna_P")
            self.remove_vehicle("CH_KrAZ6322")
        # CLP E7a Wedgetail Mod
        if not mod_settings.e7a_wedgetail:
            self.remove_aircraft("CLP_E7a")
        # MiG-31BM
        if not mod_settings.mig31bm_foxhound:
            self.remove_aircraft("MiG-31BM")
        # Mlitary Aircraft Mod 1.7.1
        if not mod_settings.mam:
            self.remove_aircraft("A400M_Atlas")
            self.remove_aircraft("B2_Spirit")
            self.remove_aircraft("C2A_Greyhound")
            self.remove_aircraft("C5_Galaxy")
            self.remove_aircraft("KC_10_Extender")
            self.remove_aircraft("KC_10_Extender_D")
            self.remove_aircraft("P3C_Orion")
            self.remove_aircraft("V22_Osprey")
        # Tornado f.3 ADV (1.0)
        if not mod_settings.tornado_adv:
            self.remove_aircraft("Tornado_ADV")
        # VSN F35A/B/C
        if not mod_settings.VSN_F35:
            self.remove_aircraft("VSN_F35A")
            self.remove_aircraft("VSN_F35B")
            self.remove_aircraft("VSN_F35C")
            self.remove_aircraft("VSN_F35A_AG")
            self.remove_aircraft("VSN_F35B_AG")
            self.remove_aircraft("VSN_F35C_AG")
        # Warpig Productions F-111C v2.260103
        if not mod_settings.f111c:
            self.remove_aircraft("F111C")

    def remove_aircraft(self, name: str) -> None:
        for aircraft_set in [self.aircraft, self.awacs, self.tankers]:
            for i in list(aircraft_set):
                if i.dcs_unit_type.id == name:
                    aircraft_set.remove(i)

    def remove_aircraft_by_name(self, name: str) -> None:
        for aircraft_set in [self.aircraft, self.awacs, self.tankers]:
            for i in list(aircraft_set):
                if i.display_name == name:
                    aircraft_set.remove(i)

    def remove_preset(self, name: str) -> None:
        for pg in self.preset_groups:
            if pg.name == name:
                self.preset_groups.remove(pg)

    def remove_vehicle(self, name: str) -> None:
        for sequence in [
            self.frontline_units,
            self.infantry_units,
            self.air_defense_units,
            self.artillery_units,
            self.logistics_units,
            self.missiles,
        ]:
            for i in list(sequence):
                if i.dcs_unit_type.id == name:
                    sequence.remove(i)

    def remove_ship(self, name: str) -> None:
        for i in list(self.naval_units):
            if i.dcs_unit_type.id == name:
                self.naval_units.remove(i)


def load_ship(name: str) -> Optional[Type[ShipType]]:
    if (ship := getattr(dcs.ships, name, None)) is not None:
        return ship
    logging.error(f"FACTION ERROR : Unable to find {name} in dcs.ships")
    return None


def load_all_ships(data: list[str]) -> List[Type[ShipType]]:
    items = []
    for name in data:
        item = load_ship(name)
        if item is not None:
            items.append(item)
    return items


def load_carriers(json: Dict[str, Any]) -> Dict[ShipUnitType, Set[str]]:
    # Load carriers
    items: Dict[ShipUnitType, Set[str]] = defaultdict(Set[str])
    carriers = json.get("carriers", {})
    for carrier_shiptype, shipnames in carriers.items():
        shiptype = ShipUnitType.named(carrier_shiptype)
        if shiptype is not None:
            items[shiptype] = shipnames
    return items
