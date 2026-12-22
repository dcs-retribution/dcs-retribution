from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from game.coalition import Coalition
from game.theater.player import Player


def _coalition(player: Player, automate_aircraft: bool) -> tuple[MagicMock, MagicMock]:
    squadron = MagicMock()
    control_point = MagicMock()
    coalition = MagicMock(spec=Coalition)
    coalition.player = player
    coalition.game = SimpleNamespace(
        settings=SimpleNamespace(automate_aircraft_reinforcements=automate_aircraft),
        theater=SimpleNamespace(control_points_for=lambda _: [control_point]),
    )
    coalition.air_wing = SimpleNamespace(iter_squadrons=lambda: [squadron])
    return coalition, squadron


@pytest.mark.parametrize("automate_aircraft", [True, False])
def test_red_orders_always_refunded(automate_aircraft: bool) -> None:
    coalition, squadron = _coalition(Player.RED, automate_aircraft)
    Coalition.refund_outstanding_orders(coalition)
    squadron.refund_orders.assert_called_once()


def test_blue_orders_kept_without_automation() -> None:
    coalition, squadron = _coalition(Player.BLUE, automate_aircraft=False)
    Coalition.refund_outstanding_orders(coalition)
    squadron.refund_orders.assert_not_called()


def test_blue_orders_refunded_with_automation() -> None:
    coalition, squadron = _coalition(Player.BLUE, automate_aircraft=True)
    Coalition.refund_outstanding_orders(coalition)
    squadron.refund_orders.assert_called_once()
