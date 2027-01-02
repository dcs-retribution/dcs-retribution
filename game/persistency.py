from __future__ import annotations

import logging
import pickle
import shutil
from pathlib import Path
from typing import Optional, TYPE_CHECKING, Any

import dcs.terrain.falklands.airports

import pydcs_extensions
from game.profiling import logged_duration
from pydcs_extensions import (
    ELM2084_MMR_AD_RT,
    Iron_Dome_David_Sling_CP,
)

if TYPE_CHECKING:
    from game import Game

_dcs_saved_game_folder: Optional[str] = None
_prefer_liberation_payloads: bool = False
_server_port: int = 16880


# fmt: off
class DummyObject:
    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)


class MigrationUnpickler(pickle.Unpickler):
    """Custom unpickler to migrate campaign save-files for when components have been moved"""

    def find_class(self, module: Any, name: str) -> Any:
        handlers = [
            self._handle_airport_migrations,
            self._handle_weather_classes,
            self._handle_ch_russian_assets,
            self._handle_ch_usa_assets,
            self._handle_ch_ukraine_assets,
            self._handle_ch_swedish_assets,
            self._handle_high_digit_sams,
            self._handle_su30,
            self._handle_misc,
        ]

        for handler in handlers:
            result = handler(module, name)
            if result is not None:
                return result

        # Fallback to default behavior with special handling
        return self._handle_default(module, name)

    def _handle_airport_migrations(self, module: str, name: str) -> Any:
        """Handle airport name changes across all terrains"""
        # Kola terrain airports
        if module == "dcs.terrain.kola.airports":
            if name == "Lakselv":
                from dcs.terrain.kola.airports import Banak
                return Banak
            elif name == "Severomorsk1":
                from dcs.terrain.kola.airports import Severomorsk_1
                return Severomorsk_1
            elif name == "Severomorsk3":
                from dcs.terrain.kola.airports import Severomorsk_3
                return Severomorsk_3
            elif name == "Olenegorsk":
                from dcs.terrain.kola.airports import Olenya
                return Olenya
            elif name == "Bas_100":
                from dcs.terrain.kola.airports import Vuojarvi
                return Vuojarvi
            elif name == "Alakourtti":
                from dcs.terrain.kola.airports import Alakurtti
                return Alakurtti
        
        # Sinai terrain airports
        if module == "dcs.terrain.sinai.airports":
            if name == "Borj_El_Arab_International_Airport":
                from dcs.terrain.sinai.airports import Borg_El_Arab_International_Airport
                return Borg_El_Arab_International_Airport
            elif name == "Palmahim":
                from dcs.terrain.sinai.airports import Palmachim
                return Palmachim
        
        # Syria terrain airports
        if module == "dcs.terrain.syria.airports":
            if name == "Amman":
                from dcs.terrain.syria.airports import Marka
                return Marka
            elif name.startswith("Helipad_"):
                return dcs.terrain.Airport  # use base-class if airport was removed
        
        # Afghanistan terrain airports
        if module == "dcs.terrain.afghanistan.airports":
            if name == "Khost_Heliport":
                from dcs.terrain.afghanistan.airports import FOB_Salerno
                return FOB_Salerno
        
        # Falklands terrain airports
        if module == "dcs.terrain.falklands.airports":
            if name == "Aerodromo_De_Tolhuin":
                from dcs.terrain.falklands.airports import Tolhuin
                return Tolhuin
            elif name == "Porvenir_Airfield":
                from dcs.terrain.falklands.airports import Porvenir
                return Porvenir
            elif name == "Aeropuerto_de_Gobernador_Gregores":
                from dcs.terrain.falklands.airports import Gobernador_Gregores
                return Gobernador_Gregores
            elif name == "Aerodromo_O_Higgins":
                from dcs.terrain.falklands.airports import O_Higgins
                return O_Higgins
            elif name == "Hipico":
                from dcs.terrain.falklands.airports import Hipico_Flying_Club
                return Hipico_Flying_Club
        
        # Germany Cold War terrain airports
        if module == "dcs.terrain.germanycoldwar.airports":
            if name == "Leipzig_Halle":
                from dcs.terrain.germanycoldwar.airports import Schkeuditz
                return Schkeuditz
        
        return None

    def _handle_weather_classes(self, module: str, name: str) -> Any:
        """Handle migrations for weather-related classes"""
        if name == "NightMissions":
            from game.settings import NightMissions
            return NightMissions
        if name == "Conditions":
            from game.weather.conditions import Conditions
            return Conditions
        if name == "AtmosphericConditions":
            from game.weather.atmosphericconditions import AtmosphericConditions
            return AtmosphericConditions
        if name == "WindConditions":
            from game.weather.wind import WindConditions
            return WindConditions
        if name == "Clouds":
            from game.weather.clouds import Clouds
            return Clouds
        if name == "Fog":
            from game.weather.fog import Fog
            return Fog
        if name == "ClearSkies":
            from game.weather.weather import ClearSkies
            return ClearSkies
        if name == "Cloudy":
            from game.weather.weather import Cloudy
            return Cloudy
        if name == "Raining":
            from game.weather.weather import Raining
            return Raining
        if name == "Thunderstorm":
            from game.weather.weather import Thunderstorm
            return Thunderstorm
        
        return None

    def _handle_ch_russian_assets(self, module: str, name: str) -> Any:
        """Handle migrations for Russian military assets pack"""
        if module != "pydcs_extensions.russianmilitaryassetspack.russianmilitaryassetspack":
            return None
        
        if name == "Admiral_Gorshkov":
            from pydcs_extensions.russianmilitaryassetspack import CH_Admiral_Gorshkov
            return CH_Admiral_Gorshkov
        if name == "Karakurt_AShM":
            from pydcs_extensions.russianmilitaryassetspack import CH_Karakurt_AShM
            return CH_Karakurt_AShM
        if name == "Karakurt_LACM":
            from pydcs_extensions.russianmilitaryassetspack import CH_Karakurt_LACM
            return CH_Karakurt_LACM
        if name == "K300P":
            from pydcs_extensions.russianmilitaryassetspack import CH_K300P
            return CH_K300P
        if name == "MonolitB":
            from pydcs_extensions.russianmilitaryassetspack import CH_MonolitB
            return CH_MonolitB
        if name == "TorM2K":
            from pydcs_extensions.russianmilitaryassetspack import CH_TorM2K
            return CH_TorM2K
        if name == "PantsirS2":
            from pydcs_extensions.russianmilitaryassetspack import CH_PantsirS2
            return CH_PantsirS2
        if name == "CH_TOS1A":
            from dcs.vehicles import Artillery
            return Artillery.CHAP_TOS1A
        if name == "CH_Mi28N":
            from dcs.helicopters import Mi_28N
            return Mi_28N
        if name == "CH_Tu_95MSM":
            from dcs.planes import Tu_95MS
            return Tu_95MS
        if name == "PantsirS1":
            from dcs.vehicles import AirDefence
            return AirDefence.CHAP_PantsirS1
        if name == "TorM2":
            from dcs.vehicles import AirDefence
            return AirDefence.CHAP_TorM2
        if name == "TorM2M":
            from dcs.vehicles import AirDefence
            return AirDefence.CHAP_TorM2
        if name == "CH_T90A":
            from dcs.vehicles import Armor
            return Armor.CHAP_T90M
        if name == "CH_T90M":
            from dcs.vehicles import Armor
            return Armor.CHAP_T90M
        if name == "CH_IskanderM":
            from dcs.vehicles import MissilesSS
            return MissilesSS.CHAP_9K720_HE
        if name == "CH_Project22160":
            from dcs.ships import CHAP_Project22160
            return CHAP_Project22160
        
        return None
    
    def _handle_ch_usa_assets(self, module: str, name: str) -> Any:
        """Handle migrations for the US military assets pack: the MIM-104 Patriot
        classes were renamed with the pack's CH_ prefix (MIM104_* -> CH_MIM104_*), and
        the mod 2.4.x export refresh renamed/removed units (HIMARS M142 -> M270A1, the
        FMTV/M-ATV trucks, B-21) -> map old saves to the closest current class."""
        if module != "pydcs_extensions.usamilitaryassetspack.usamilitaryassetspack":
            return None
        from pydcs_extensions.usamilitaryassetspack import usamilitaryassetspack

        if name.startswith("MIM104_"):
            return getattr(usamilitaryassetspack, "CH_" + name, None)
        # Mod -> native DCS: ED shipped these as CHAP units, so migrate old saves to the
        # native class (mirrors the CH Russia handler above and the groundunittype
        # display-name migrator). The HIMARS variants ED didn't add (GLSDB / PrSM /
        # PrSM-AShM) fall back to the closest native CHAP HIMARS.
        from dcs.vehicles import Armor, Artillery, Unarmed

        native = {
            "M142_HIMARS_GLSDB": Artillery.CHAP_M142_GMLRS_M31,
            "M142_HIMARS_ATACMS": Artillery.CHAP_M142_ATACMS_M48,
            "M142_HIMARS_GMLRS": Artillery.CHAP_M142_GMLRS_M31,
            "M142_HIMARS_PRSM": Artillery.CHAP_M142_ATACMS_M48,
            "M142_HIMARS_PRSM_ASHM": Artillery.CHAP_M142_ATACMS_M48,
            "CH_FMTV_M1083": Unarmed.CHAP_M1083,
            "CH_OshkoshMATV_M2": Armor.CHAP_MATV,
        }
        if name in native:
            return native[name]
        # The B-21 has no native DCS equivalent -> a rename within the mod.
        if name == "B_21":
            return getattr(usamilitaryassetspack, "CH_B_21", None)
        return None

    def _handle_ch_ukraine_assets(self, module: str, name: str) -> Any:
        """Ukraine pack 2.0.0: the mod renamed the BTR-4, Su-24MU and MiG-29MU2 with
        its CH_ prefix, and ED shipped the T-64BV and T-84 Oplot-M as native CHAP units."""
        if module != "pydcs_extensions.ukrainemilitaryassetspack.ukrainemilitaryassetspack":
            return None
        from dcs.vehicles import Armor

        native = {
            "CH_T64BV": Armor.CHAP_T64BV,
            "T84_OplotM": Armor.CHAP_T84OplotM,
        }
        if name in native:
            return native[name]
        if name in ("BTR_4", "Su_24MU", "MiG_29MU2"):
            from pydcs_extensions.ukrainemilitaryassetspack import (
                ukrainemilitaryassetspack,
            )

            return getattr(ukrainemilitaryassetspack, "CH_" + name, None)
        return None

    def _handle_ch_swedish_assets(self, module: str, name: str) -> Any:
        """Swedish pack update: the mod renamed every ground-unit class with a
        CH_ prefix (Grkpbv90 -> CH_Grkpbv90, RBS_70 -> CH_RBS_70,
        LvS_103_* -> CH_LvS_103_*, ...), on top of the older BV410 /
        Artillerisystem08 renames and the dropped Strv 121."""
        if module != "pydcs_extensions.swedishmilitaryassetspack.swedishmilitaryassetspack":
            return None
        from pydcs_extensions.swedishmilitaryassetspack import (
            swedishmilitaryassetspack,
        )

        # Renames from before the CH_ prefix: the BvS 10 ATV replaced the old
        # BV410 classes, and the bare Artillerisystem08 class became the M982.
        legacy = {
            "BV410_RBS90": "CH_RBS_90",
            "BV410_RBS70": "CH_RBS_70",
            "BV410": "CH_BVS10",
            "Artillerisystem08": "CH_Artillerisystem08_M982",
            # Strv 121 was dropped from the pack altogether (no CH_Strv121
            # exists), so point saves at the closest stock MBT class.
            "Strv121": "leopard-2A4",
        }
        if name in legacy:
            return getattr(swedishmilitaryassetspack, legacy[name])
        # The pack update renamed every other class to "CH_" + its old name.
        if not name.startswith("CH_"):
            renamed = getattr(swedishmilitaryassetspack, "CH_" + name, None)
            if renamed is not None:
                return renamed
        return None

    def _handle_high_digit_sams(self, module: str, name: str) -> Any:
        """Handle migrations for the High Digit SAMs pack"""
        if module != "pydcs_extensions.highdigitsams.highdigitsams":
            return None

        # 2.1.0 dropped the S-300PS/SA-10B family and the KS-19/Fire Can pair. ED had
        # meanwhile added all of them to base DCS, so an old save resolves to the native
        # class (mirrors the CH handlers above and the groundunittype display-name
        # migrator, so both resolution paths agree). The mod's 5P85SE/SU launchers were
        # "_mod" variants of the same two TELs, and its 30N6 trailer of the Flap Lid-B.
        from dcs.vehicles import AirDefence

        native = {
            "AAA_SON_9_Fire_Can": AirDefence.SON_9,
            "AAA_100mm_KS_19": AirDefence.KS_19,
            "SAM_SA_10B_S_300PS_54K6_CP": AirDefence.S_300PS_54K6_cp,
            "SAM_SA_10B_S_300PS_30N6_TR": AirDefence.S_300PS_5H63C_30H6_tr,
            "SAM_SA_10B_S_300PS_40B6M_TR": AirDefence.S_300PS_40B6M_tr,
            "SAM_SA_10B_S_300PS_40B6MD_SR": AirDefence.S_300PS_40B6MD_sr,
            "SAM_SA_10B_S_300PS_64H6E_SR": AirDefence.S_300PS_64H6E_sr,
            "SAM_SA_10B_S_300PS_5P85SE_LN": AirDefence.S_300PS_5P85C_ln,
            "SAM_SA_10B_S_300PS_5P85SU_LN": AirDefence.S_300PS_5P85D_ln,
            "SAM_SA_10__5V55RUD__S_300PS_LN_5P85CE": AirDefence.S_300PS_5P85C_ln,
            "SAM_SA_10__5V55RUD__S_300PS_LN_5P85DE": AirDefence.S_300PS_5P85D_ln,
        }
        return native.get(name)

    def _handle_su30(self, module: str, name: str) -> Any:
        """Handle migrations for Su-30 aircraft variants"""
        if name == "Su_30MKA_AG":
            from pydcs_extensions.su30 import Su_30MKA
            return Su_30MKA
        if name == "Su_30MKI_AG":
            from pydcs_extensions.su30 import Su_30MKI
            return Su_30MKI
        if name == "Su_30SM_AG":
            from pydcs_extensions.su30 import Su_30SM
            return Su_30SM
        if name == "Su_30MKM_AG":
            from pydcs_extensions.su30 import Su_30MKM
            return Su_30MKM

        return None
    
    def _handle_misc(self, module: str, name: str) -> Any:
        """Handle migrations for mods"""
        if module == "pydcs_extensions.f4b.f4b":
            return pydcs_extensions.f4

        if module == "pydcs_extensions.irondome.irondome":
            if name in ["I9K57_URAGAN", "I9K51_GRAD", "I9K58_SMERCH"]:
                return None
            elif name == "ELM2048_MMR":
                return ELM2084_MMR_AD_RT
            elif name == "IRON_DOME_CP":
                return Iron_Dome_David_Sling_CP
        
        if name == "Superbug_AITanker":
            return pydcs_extensions.fa18efg.FA_18ET
        
        if name in ["SaveManager", "SaveGameBundle"]:
            return DummyObject
        if name in ["CaletaTortel", "Caleta_Tortel_Airport"]:
            return dcs.terrain.Airport  # use base-class if airport was removed
        
        return None
    
    def _handle_default(self, module: str, name: str) -> Any:
        """Handle default class resolution with fallback logic"""
        # Special handling for vehicles and ships with case conversion
        if module in ["dcs.vehicles", "dcs.ships"]:
            try:
                return super().find_class(module, name)
            except AttributeError:
                alternate = name.split('.')[:-1] + [name.split('.')[-1][0].lower() + name.split('.')[-1][1:]]
                name = '.'.join(alternate)
        try:
            return super().find_class(module, name)
        except AttributeError:
            if "dcs.terrain" in module and "airports" not in module:
                module = f"{module}.airports"
            else:
                raise
        return super().find_class(module, name)
# fmt: on


def _create_dir_if_needed(path: Path) -> Path:
    if not path.exists():
        path.mkdir(755, parents=True)
    return path


def setup(user_folder: str, prefer_liberation_payloads: bool, port: int) -> None:
    global _dcs_saved_game_folder
    global _prefer_liberation_payloads
    global _server_port
    _dcs_saved_game_folder = user_folder
    _prefer_liberation_payloads = prefer_liberation_payloads
    _server_port = port
    _create_dir_if_needed(save_dir())


def base_path() -> Path:
    global _dcs_saved_game_folder
    assert _dcs_saved_game_folder
    return _create_dir_if_needed(Path(_dcs_saved_game_folder))


def debug_dir() -> Path:
    return _create_dir_if_needed(base_path() / "Retribution" / "Debug")


def factions_dir() -> Path:
    return _create_dir_if_needed(base_path() / "Retribution" / "Factions")


def groups_dir() -> Path:
    return _create_dir_if_needed(base_path() / "Retribution" / "Groups")


def layouts_dir() -> Path:
    return _create_dir_if_needed(base_path() / "Retribution" / "Layouts")


def waypoint_debug_directory() -> Path:
    return _create_dir_if_needed(debug_dir() / "Waypoints")


def settings_dir() -> Path:
    return _create_dir_if_needed(base_path() / "Retribution" / "Settings")


def forced_options_path() -> Path:
    return _create_dir_if_needed(base_path() / "Retribution") / "forced_options.lua"


def airwing_dir() -> Path:
    return _create_dir_if_needed(base_path() / "Retribution" / "AirWing")


def kneeboards_dir() -> Path:
    return _create_dir_if_needed(base_path() / "Retribution" / "Kneeboards")


def payloads_dir(backup: bool = False) -> Path:
    payloads = base_path() / "MissionEditor" / "UnitPayloads"
    if backup:
        return _create_dir_if_needed(payloads / "_retribution_backups")
    return _create_dir_if_needed(payloads)


def prefer_liberation_payloads() -> bool:
    global _prefer_liberation_payloads
    return _prefer_liberation_payloads


def user_custom_weapon_injections_dir() -> Path:
    return _create_dir_if_needed(base_path() / "Retribution" / "WeaponInjections")


def save_dir() -> Path:
    return _create_dir_if_needed(base_path() / "Retribution" / "Saves")


def pre_pretense_backups_dir() -> Path:
    return _create_dir_if_needed(save_dir() / "PrePretenseBackups")


def server_port() -> int:
    global _server_port
    return _server_port


def _temporary_save_file() -> str:
    return str(save_dir() / "tmpsave.retribution")


def _autosave_path() -> str:
    return str(save_dir() / "autosave.retribution")


def mission_path_for(name: str) -> Path:
    return base_path() / "Missions" / name


def load_game(path: str) -> Optional[Game]:
    with open(path, "rb") as f:
        try:
            save = MigrationUnpickler(f).load()
            save.savepath = path
            return save
        except Exception:
            logging.exception("Invalid Save game")
            return None


def save_game(game: Game) -> bool:
    with logged_duration("Saving game"):
        try:
            with open(_temporary_save_file(), "wb") as f:
                data = _unload_static_data(game)
                pickle.dump(game, f)
                _restore_static_data(game, data)
            shutil.copy(_temporary_save_file(), game.savepath)
            return True
        except Exception:
            logging.exception("Could not save game")
            return False


def _restore_static_data(game: Game, data: dict[str, Any]) -> None:
    game.theater.landmap = data["landmap"]


def _unload_static_data(game: Game) -> dict[str, Any]:
    landmap = game.theater.landmap
    game.theater.landmap = None
    return {
        "landmap": landmap,
    }


def autosave(game: Game) -> bool:
    """
    Autosave to the autosave location
    :param game: Game to save
    :return: True if saved successfully
    """
    try:
        with open(_autosave_path(), "wb") as f:
            data = _unload_static_data(game)
            pickle.dump(game, f)
            _restore_static_data(game, data)
        return True
    except Exception:
        logging.exception("Could not save game")
        return False
