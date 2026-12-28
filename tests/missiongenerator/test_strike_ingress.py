from __future__ import annotations

from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from dcs.planes import B_52H, F_15ESE, F_16C_50, Tu_22M3
from dcs.task import Bombing, CarpetBombing

from game.missiongenerator.aircraft.waypoints.strikeingress import (
    StrikeIngressBuilder,
)


def _builder(unit_type: Any, custom_targets: list[Any]) -> StrikeIngressBuilder:
    builder = cast(Any, object.__new__(StrikeIngressBuilder))
    builder.group = MagicMock()
    builder.group.units = [MagicMock(unit_type=unit_type)]
    builder.group.task = "Ground Attack"
    builder.waypoint = MagicMock()
    # A target with no live units left builds a strike with no target points.
    builder.waypoint.targets = []
    builder.flight = MagicMock()
    builder.flight.unit_type.dcs_unit_type = unit_type
    builder.flight.custom_targets = custom_targets
    builder.flight.client_count = 0
    builder.package = MagicMock()
    return cast(StrikeIngressBuilder, builder)


@pytest.mark.parametrize("unit_type", [F_16C_50, F_15ESE, B_52H, Tu_22M3])
def test_strike_with_no_targets_adds_no_bombing_tasks(unit_type: Any) -> None:
    waypoint = MagicMock(tasks=[], alt=6000)

    _builder(unit_type, []).add_tasks(waypoint)

    assert not [t for t in waypoint.tasks if isinstance(t, (Bombing, CarpetBombing))]


def test_f15e_strike_with_no_targets_registers_custom_targets_once() -> None:
    custom_target = MagicMock()
    builder = _builder(F_15ESE, [custom_target])

    builder.add_tasks(MagicMock(tasks=[], alt=6000))

    cast(Any, builder.group).add_nav_target_point.assert_called_once_with(
        custom_target.position, "M2.1\nH-1\nA0\nV0"
    )
