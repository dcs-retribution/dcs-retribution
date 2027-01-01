"""The Ops.CSAR ADF beacon must have its sound packaged into the mission.

Ops.CSAR transmits each survivor's beacon with MOOSE's default radio sound,
``l10n/DEFAULT/beacon.ogg`` (CSAR:_AddBeaconToGroup in base/Moose.lua). If the
generated .miz does not contain a file at that exact path, DCS plays nothing
and the beacon is silent. The sound is registered through the plugin's
``otherResourceFiles``, which lands it in the archive under its basename.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import cast

from dcs import Mission

from game import Game
from game.missiongenerator.luagenerator import LuaGenerator
from game.missiongenerator.missiondata import MissionData
from game.radio.radios import RadioRegistry

BEACON_SOUND = Path("resources/plugins/opscsar/beacon.ogg")
BEACON_ARCHIVE_PATH = "l10n/DEFAULT/beacon.ogg"


def _generator_with_plugins_injected() -> LuaGenerator:
    mission = Mission()
    # inject_plugins only touches self.mission and self.plugin_scripts, so the
    # game, mission_data and radio_registry arguments are unused here.
    generator = LuaGenerator(
        cast(Game, None), mission, cast(MissionData, None), cast(RadioRegistry, None)
    )
    generator.inject_plugins()
    return generator


def test_ops_csar_registers_beacon_sound_resource() -> None:
    generator = _generator_with_plugins_injected()

    registered = list(generator.mission.map_resource.files["DEFAULT"].values())

    assert any(path.endswith(str(BEACON_SOUND)) for path in registered)


def test_ops_csar_beacon_sound_is_in_the_generated_miz(tmp_path: Path) -> None:
    generator = _generator_with_plugins_injected()

    miz_path = tmp_path / "csar-beacon.miz"
    generator.mission.save(str(miz_path))

    with zipfile.ZipFile(miz_path) as archive:
        assert BEACON_ARCHIVE_PATH in archive.namelist()
        # The same basename makes DCS resolve the Lua request to this file.
        assert archive.read(BEACON_ARCHIVE_PATH).startswith(b"OggS")


def test_ops_csar_beacon_sound_is_a_vorbis_ogg() -> None:
    sound = Path(BEACON_SOUND)
    assert sound.is_file(), "the beacon sound resource is missing"

    data = sound.read_bytes()
    assert data.startswith(b"OggS")
    # The first page must be a Vorbis identification header: DCS rejects other
    # codecs in radio transmissions.
    assert b"\x01vorbis" in data[:64]


def test_beacon_sound_name_matches_the_lua_request() -> None:
    # The transmitter builds its path as "l10n/DEFAULT/" .. self.radioSound,
    # with the default radioSound set in base/Moose.lua. If that default ever
    # changes, the packaged file must be renamed with it.
    moose = Path("resources/plugins/base/Moose.lua").read_text(encoding="utf-8")
    assert 'self.radioSound="beacon.ogg"' in moose
    assert '"l10n/DEFAULT/"..self.radioSound' in moose
