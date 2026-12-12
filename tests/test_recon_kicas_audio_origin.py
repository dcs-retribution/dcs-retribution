"""Regression tests for the Recon/KICAS audio origin metadata.

The generated mission exports the reporting radio's audio origin from the
lead aircraft of the first player Recon/KICAS flight. The origin's X/Z come
from the aircraft's map position and Y from its assigned altitude; reading
the altitude from the 2D position object instead crashed mission generation
with ``AttributeError: 'Point' object has no attribute 'alt'``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID

import pytest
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


def metadata_lua(flight_type: FlightType) -> str:
    """Serialize metadata through the production generator/LuaData path."""

    def ground_object(uuid: UUID, x: float, y: float) -> Any:
        return SimpleNamespace(
            id=uuid,
            position=SimpleNamespace(x=x, y=y),
            is_friendly=lambda to_player: False,
        )

    site = ground_object(UUID("11111111-1111-1111-1111-111111111111"), 1000, 1000)
    theater_unit = cast(
        TheaterUnit,
        SimpleNamespace(
            ground_object=site,
            unit_type=SimpleNamespace(unit_class=None),
            id=1101,
            type=SimpleNamespace(id="AAA-type"),
            is_anti_air=False,
        ),
    )
    unit_map = UnitMap()
    unit_map.theater_objects["AAA"] = TheaterUnitMapping(
        theater_unit, cast(Unit, SimpleNamespace(name="AAA", id=1))
    )

    # Distinct values so a swapped or duplicated axis cannot pass.
    lead_unit = SimpleNamespace(
        name="Recon KICAS-1",
        is_human=lambda: True,
        position=SimpleNamespace(x=123.5, y=789.25),
        alt=456.75,
    )
    wing_unit = SimpleNamespace(name="Recon KICAS-2", is_human=lambda: False)
    unit_map.aircraft["Recon KICAS-1"] = FlyingUnit(
        flight=cast(Flight, SimpleNamespace(group_id=41)), pilot=None
    )
    flight = cast(
        FlightData,
        SimpleNamespace(
            friendly=Player.BLUE,
            units=[lead_unit, wing_unit],
            client_units=[lead_unit],
            flight_type=flight_type,
            callsign="KICAS 1" if flight_type is FlightType.KICAS else "Recon 1",
            package=SimpleNamespace(target=None),
        ),
    )
    mission_data = MissionData(
        flights=[flight], recon_kicas_frequency=RadioFrequency(251_000_000)
    )
    generator = ReportingMetadataGenerator(mission_data, unit_map)
    generator.generate()
    lua_data = LuaData("dcsRetribution")
    generator.add_to(lua_data)
    return lua_data.create_operations_lua()


@pytest.mark.parametrize("flight_type", [FlightType.RECON, FlightType.KICAS])
def test_audio_origin_uses_position_and_unit_altitude(flight_type: FlightType) -> None:
    lua = metadata_lua(flight_type)
    assert 'audioFrequency = "251.0"' in lua
    assert 'audioOriginX = "123.5"' in lua
    assert 'audioOriginY = "456.75"' in lua
    assert 'audioOriginZ = "789.25"' in lua
