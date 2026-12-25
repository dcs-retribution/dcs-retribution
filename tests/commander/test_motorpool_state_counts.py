"""Coverage for projected motorpool counts carried through TheaterState.

Complements ``test_motorpool_targeting.py``: the planning pass computes the
shared-cap projection once per control point, TheaterState carries the counts
(target -> projected unit count), and motorpool tasks read them for
preconditions and flight sizing instead of recomputing the projection.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest

from game.ato.flighttype import FlightType
from game.commander.objectivefinder import ObjectiveFinder
from game.commander.tasks.primitive.motorpool import PlanMotorpoolAttack
from game.commander.theaterstate import PersistentContext, TheaterState
from game.theater.player import Player
from game.threatzones import ThreatZones

from tests.commander.test_motorpool_targeting import (
    _friendly_cp,
    _game,
    _gut,
    _motorpool_cp,
    _motorpool_target,
)

if TYPE_CHECKING:
    from game.game import Game


def test_objective_finder_motorpool_targets_maps_projected_counts() -> None:
    gut = _gut()
    tgo, cp = _motorpool_cp({gut: 8}, friendly=False)
    game = _game([cp, _friendly_cp()])
    targets = ObjectiveFinder(cast("Game", game), Player.BLUE).motorpool_targets()
    assert targets == {tgo: 8}


def test_theaterstate_clone_copies_motorpool_counts() -> None:
    tgo = _motorpool_target(4)
    other = _motorpool_target(2)
    state = TheaterState(
        context=cast("PersistentContext", SimpleNamespace()),
        barcaps_needed={},
        active_front_lines=[],
        front_line_stances={},
        vulnerable_front_lines=[],
        aewc_targets=[],
        refueling_targets=[],
        recovery_targets={},
        csar_targets=[],
        csar_flights_planned=0,
        enemy_air_defenses=[],
        threatening_air_defenses=[],
        detecting_air_defenses=[],
        enemy_convoys=[],
        enemy_shipping=[],
        enemy_ships=[],
        enemy_battle_positions={},
        oca_targets=[],
        strike_targets=[],
        motorpool_targets={tgo: 4, other: 2},
        enemy_barcaps=[],
        threat_zones=cast("ThreatZones", MagicMock()),
        vulnerable_control_points=[],
        control_point_priority_queue=[],
        priority_cp=None,
    )

    clone = state.clone()

    assert clone.motorpool_targets == {tgo: 4, other: 2}
    assert clone.motorpool_targets is not state.motorpool_targets
    clone.motorpool_targets[tgo] = 99
    assert state.motorpool_targets[tgo] == 4


def test_preconditions_capture_state_count_and_size_flights_from_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tgo = _motorpool_target(8)
    state = SimpleNamespace(
        motorpool_targets={tgo: 3},
        detecting_air_defenses=[],
        threatening_air_defenses=[],
        enemy_air_defenses=[],
        enemy_ships=[],
        context=SimpleNamespace(
            coalition=SimpleNamespace(
                player=Player.RED,
                ato=SimpleNamespace(has_awacs_package=False),
            ),
            settings=SimpleNamespace(
                auto_ato_player_missions_asap=False,
                default_start_type=None,
            ),
            game_db=SimpleNamespace(flights=SimpleNamespace()),
            theater=None,
            now=None,
            tracer=MagicMock(),
        ),
    )
    task = PlanMotorpoolAttack(tgo, FlightType.BAI)

    import game.commander.packagefulfiller as fulfiller_module
    import game.missiongenerator.motorpoolpopulator as populator

    def fail(*args: object, **kwargs: object) -> int:
        raise AssertionError("projection recomputed during the planning pass")

    monkeypatch.setattr(
        fulfiller_module.PackageFulfiller,
        "plan_mission",
        lambda self, mission, purchase_multiplier, now, tracer, ignore_range=False: (
            MagicMock()
        ),
    )
    monkeypatch.setattr(populator, "projected_motorpool_counts", fail)
    monkeypatch.setattr(populator, "projected_motorpool_count", fail)

    # The state count (3) differs from a fresh projection of the reserve (8), so
    # the proposed flight size proves the snapshot was used without recomputing.
    assert task.preconditions_met(state) is True  # type: ignore[arg-type]
    assert task.projected_unit_count == 3
    bai = next(f for f in task.flights if f.task is FlightType.BAI)
    assert bai.num_aircraft == 1  # min(4, 3 // 4 + 1)


def test_preconditions_fail_when_target_missing_or_zero() -> None:
    gut = _gut()
    tgo, _cp = _motorpool_cp({gut: 4}, friendly=False)
    state = SimpleNamespace(motorpool_targets={})
    task = PlanMotorpoolAttack(tgo, FlightType.BAI)
    assert task.preconditions_met(state) is False  # type: ignore[arg-type]

    state = SimpleNamespace(motorpool_targets={tgo: 0})
    assert task.preconditions_met(state) is False  # type: ignore[arg-type]


def test_failed_precondition_check_clears_captured_count() -> None:
    tgo = _motorpool_target(8)
    task = PlanMotorpoolAttack(tgo, FlightType.BAI)
    # Simulates a count captured by an earlier precondition pass on this
    # retried task instance; the failed re-check must not leave it stale.
    task.projected_unit_count = 5
    state = SimpleNamespace(motorpool_targets={})
    assert task.preconditions_met(state) is False  # type: ignore[arg-type]
    assert task.projected_unit_count == 0


def test_apply_effects_removes_target_and_count() -> None:
    tgo = _motorpool_target(4)
    other = _motorpool_target(4)
    state = SimpleNamespace(motorpool_targets={tgo: 4, other: 4})
    task = PlanMotorpoolAttack(tgo, FlightType.BAI)
    task.package = None  # super().apply_effects is a no-op with no package
    task.apply_effects(state)  # type: ignore[arg-type]
    assert state.motorpool_targets == {other: 4}


def test_propose_flights_falls_back_to_projection_without_state_count() -> None:
    tgo = _motorpool_target(8)
    task = PlanMotorpoolAttack(tgo, FlightType.BAI)
    task.propose_flights()
    bai = next(f for f in task.flights if f.task is FlightType.BAI)
    assert bai.num_aircraft == 3  # min(4, 8 // 4 + 1)
