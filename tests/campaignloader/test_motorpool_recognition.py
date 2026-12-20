from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Iterator
from unittest.mock import MagicMock

import pytest
from dcs.mapping import Point
from dcs.statics import Fortification
from dcs.terrain import Terrain

from game.campaignloader.mizcampaignloader import MizCampaignLoader
from game.theater.controlpoint import ControlPointType


def _static(type_id: str) -> SimpleNamespace:
    return SimpleNamespace(units=[SimpleNamespace(type=type_id)])


def test_motorpool_sentinel_is_garage_a() -> None:
    assert MizCampaignLoader.MOTORPOOL_UNIT_TYPE == Fortification.Garage_A.id


def test_motorpools_property_filters_by_sentinel() -> None:
    garage = _static(Fortification.Garage_A.id)
    other = _static(Fortification.Workshop_A.id)
    fake_self = SimpleNamespace(
        MOTORPOOL_UNIT_TYPE=MizCampaignLoader.MOTORPOOL_UNIT_TYPE,
        blue=SimpleNamespace(static_group=[garage, other]),
        red=SimpleNamespace(static_group=[other]),
    )
    # Call the property's underlying function with our fake self.
    result: Iterator[object] = MizCampaignLoader.motorpools.fget(fake_self)  # type: ignore[attr-defined]
    assert list(result) == [garage]


def _cp(name: str, x: float, cptype: ControlPointType) -> SimpleNamespace:
    return SimpleNamespace(
        name=name, cptype=cptype, position=Point(x, 0.0, MagicMock(spec=Terrain))
    )


def _owner_of(garage_x: float, control_points: list[SimpleNamespace]) -> Any:
    fake_self = SimpleNamespace(theater=SimpleNamespace(controlpoints=control_points))
    garage = SimpleNamespace(position=Point(garage_x, 0.0, MagicMock(spec=Terrain)))
    return MizCampaignLoader.motorpool_owner(fake_self, garage)  # type: ignore[arg-type]


def test_motorpool_owner_is_nearest_land_control_point() -> None:
    # The airbase may claim the garage with its influence zone, but the FARP
    # beside it owns the motorpool.
    airbase = _cp("Airbase", 20000.0, ControlPointType.AIRBASE)
    farp = _cp("FARP", 500.0, ControlPointType.FARP)
    assert _owner_of(0.0, [airbase, farp]) is farp


def test_motorpool_owner_skips_naval_and_off_map_control_points() -> None:
    carrier = _cp("Carrier", 0.0, ControlPointType.AIRCRAFT_CARRIER_GROUP)
    lha = _cp("LHA", 0.0, ControlPointType.LHA_GROUP)
    off_map = _cp("Off map", 0.0, ControlPointType.OFF_MAP)
    fob = _cp("FOB", 30000.0, ControlPointType.FOB)
    assert _owner_of(0.0, [carrier, lha, off_map, fob]) is fob


def test_motorpool_owner_requires_a_land_control_point() -> None:
    carrier = _cp("Carrier", 0.0, ControlPointType.AIRCRAFT_CARRIER_GROUP)
    with pytest.raises(RuntimeError):
        _owner_of(0.0, [carrier])
