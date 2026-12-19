"""Regression checks for the Warden relay sender metadata."""
from __future__ import annotations
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID
from dcs.unit import Unit
from game.ato import FlightType
from game.ato.flight import Flight
from game.missiongenerator.aircraft.flightdata import FlightData
from game.missiongenerator.luagenerator import LuaData
from game.missiongenerator.missiondata import MissionData
from game.missiongenerator.reportingmetadata import ReportingMetadataGenerator
from game.radio.radios import RadioFrequency
from game.theater import TheaterUnit
from game.theater.player import Player
from game.unitmap import FlyingUnit, TheaterUnitMapping, UnitMap

REPO_ROOT = Path(__file__).parents[1]

def metadata_lua(flight_type: FlightType) -> str:
    site = SimpleNamespace(id=UUID("11111111-1111-1111-1111-111111111111"), position=SimpleNamespace(x=1000, y=1000), is_friendly=lambda to_player: False)
    theater_unit = cast(TheaterUnit, SimpleNamespace(ground_object=site, unit_type=SimpleNamespace(unit_class=None), id=1101, type=SimpleNamespace(id="AAA-type"), is_anti_air=False))
    unit_map = UnitMap(); unit_map.theater_objects["AAA"] = TheaterUnitMapping(theater_unit, cast(Unit, SimpleNamespace(name="AAA", id=1)))
    lead = SimpleNamespace(name="Recon KICAS-1", is_human=lambda: True, position=SimpleNamespace(x=123.5, y=789.25), alt=456.75)
    flight = cast(FlightData, SimpleNamespace(friendly=Player.BLUE, units=[lead], client_units=[lead], flight_type=flight_type, callsign="Recon 1", package=SimpleNamespace(target=None)))
    data = MissionData(flights=[flight], recon_kicas_frequency=RadioFrequency(251_000_000), warden_relay_unit_name="Warden Radio Relay")
    generator = ReportingMetadataGenerator(data, unit_map); generator.generate(); lua_data = LuaData("dcsRetribution"); generator.add_to(lua_data)
    return lua_data.create_operations_lua()

def test_audio_metadata_uses_relay_unit_name() -> None:
    lua = metadata_lua(FlightType.RECON)
    assert 'audioFrequency = "251.0"' in lua
    assert 'audioUnitName = "Warden Radio Relay"' in lua
    assert "audioOrigin" not in lua


def test_warden_relay_is_protected_in_generated_source() -> None:
    source = (REPO_ROOT / "game" / "missiongenerator" / "missiongenerator.py").read_text()
    relay = source[source.index("def create_warden_relay"):source.index("def _live_unit_positions")]
    assert "group.points[0].tasks.append(SetInvisibleCommand(True))" in relay
    assert "group.points[0].tasks.append(SetImmortalCommand(True))" in relay
