from __future__ import annotations

import pickle
from types import SimpleNamespace
from typing import Any

import pytest

from game.coalition import Coalition
from game.theater.player import Player


class FakeIncome:
    amount = 80.0

    def __init__(self, _game: Any, _player: Player) -> None:
        self.total = self.amount


class NoOp:
    def __call__(self, *_args: Any) -> None:
        return None


def _coalition(player: Player, turn: int, budget: float = 500.0) -> Coalition:
    coalition: Any = Coalition.__new__(Coalition)
    coalition.player = player
    coalition.game = SimpleNamespace(turn=turn)
    coalition.budget = budget
    coalition.air_wing = SimpleNamespace(end_turn=NoOp())
    coalition.collateral_forfeiture_turn = None
    coalition.last_turn_income = None
    coalition.last_income_turn_committed = None
    coalition.update_transit_network = NoOp()
    coalition.transfers = SimpleNamespace(perform_transfers=NoOp())
    coalition._threat_zone = None
    coalition._navmesh = None
    return coalition


def test_blue_forfeiture_preserves_treasury_and_enemy_income(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("game.coalition.Income", FakeIncome)
    blue = _coalition(Player.BLUE, turn=4)
    red = _coalition(Player.RED, turn=4)
    blue.mark_collateral_forfeiture(3)

    blue.end_turn()
    red.end_turn()

    assert blue.budget == 500.0
    assert blue.last_turn_income == (3, 80.0, 80.0, 0.0)
    assert red.budget == 580.0
    assert red.last_turn_income == (3, 80.0, 0.0, 80.0)


def test_zero_income_and_saved_retry_are_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("game.coalition.Income", FakeIncome)
    blue = _coalition(Player.BLUE, turn=9, budget=120.0)
    blue.mark_collateral_forfeiture(8)
    FakeIncome.amount = 0.0
    try:
        blue.end_turn()
        restored = pickle.loads(pickle.dumps(blue))
    finally:
        FakeIncome.amount = 80.0

    restored.game.turn = 9
    restored.end_turn()
    assert restored.budget == 120.0
    assert restored.last_turn_income == (8, 0.0, 0.0, 0.0)
    assert restored.collateral_forfeiture_turn == 8


def test_saved_completed_turn_does_not_credit_income_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("game.coalition.Income", FakeIncome)
    blue = _coalition(Player.BLUE, turn=5, budget=120.0)
    blue.mark_collateral_forfeiture(4)
    blue.end_turn()
    restored = pickle.loads(pickle.dumps(blue))
    restored.game.turn = 5
    restored.end_turn()

    assert restored.budget == 120.0
    assert restored.last_turn_income == (4, 80.0, 80.0, 0.0)
    assert restored.last_income_turn_committed == 4
