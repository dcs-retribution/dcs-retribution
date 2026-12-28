from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
import typing
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from dcs.mapping import Point
from PySide6.QtCore import QPoint
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QLabel, QMenu

from game.purchaseadapter import GroundUnitPurchaseAdapter
from game.sim import GameUpdateEvents
from game.migrator import Migrator
from game.theater.base import Base
from game.theater.player import Player
from game.transfers import (
    AirliftPlanner,
    MultiGroupTransport,
    PendingTransfers,
    TransferOrder,
)
from game.theater.transitnetwork import TransitNetwork
from qt_ui.models import TransferModel
from qt_ui.windows.PendingTransfersDialog import PendingTransfersDialog
from qt_ui.windows.basemenu.NewUnitTransferDialog import (
    ScrollingUnitTransferGrid,
    TransferDestinationComboBox,
)
from qt_ui.windows.basemenu.QBaseMenu2 import QBaseMenu2
from qt_ui.windows.basemenu.ground_forces.QGroundForcesStrategy import (
    QGroundForcesStrategy,
)
from qt_ui.windows.settings.QSettingsWindow import CheatSettingsBox


@pytest.fixture
def app() -> QApplication:
    return cast(Any, QApplication.instance() or QApplication([]))


def test_cheat_menu_uses_explicit_opfor_transfer_label(app: QApplication) -> None:
    settings = SimpleNamespace(
        enable_frontline_cheats=False,
        enable_base_capture_cheat=False,
        enable_runway_state_cheat=False,
        enable_transfer_cheat=False,
        enable_air_wing_adjustments=False,
        enable_enemy_buy_sell=False,
    )
    box = CheatSettingsBox(
        cast(Any, SimpleNamespace(settings=settings)), cast(Any, lambda: None)
    )

    label = cast(Any, box.redfor_buysell_cheat.itemAt(0).widget())

    assert label.text() == "Enable OPFOR Buy/Sell/Transfer Cheat"


def test_red_ground_sale_is_available_only_when_cheat_is_enabled() -> None:
    unit_type = cast(Any, MagicMock())
    unit_type.price = 5
    base = Base()
    base.commission_units({unit_type: 2})
    control_point = SimpleNamespace(base=base, captured=Player.RED)
    coalition = SimpleNamespace(player=Player.RED, budget=10)
    game = SimpleNamespace(settings=SimpleNamespace(enable_enemy_buy_sell=False))

    disabled = cast(
        Any,
        GroundUnitPurchaseAdapter(
            cast(Any, control_point), cast(Any, coalition), cast(Any, game)
        ),
    )
    assert disabled.can_sell(unit_type) is False

    game.settings.enable_enemy_buy_sell = True
    enabled = cast(
        Any,
        GroundUnitPurchaseAdapter(
            cast(Any, control_point), cast(Any, coalition), cast(Any, game)
        ),
    )

    assert enabled.can_sell(unit_type) is True


def test_transfer_owner_survives_origin_capture_and_split() -> None:
    origin = SimpleNamespace(
        name="Alpha", captured=Player.BLUE, base=Base(), position=object()
    )
    destination = SimpleNamespace(
        name="Bravo", captured=Player.BLUE, base=Base(), position=object()
    )
    unit_type = cast(Any, object())
    pending = PendingTransfers(cast(Any, SimpleNamespace()), Player.BLUE)
    transfer = TransferOrder(
        cast(Any, origin), cast(Any, destination), {unit_type: 2}, player=Player.BLUE
    )
    transport = MultiGroupTransport("Convoy", cast(Any, origin), cast(Any, destination))
    transport.add_units(transfer)

    origin.captured = Player.RED

    assert transfer.player is Player.BLUE
    assert transport.player_owned is Player.BLUE
    pending.pending_transfers.append(transfer)
    assert pending.split_transfer(transfer, 1).player is Player.BLUE


def test_transport_rejects_mixed_owner_transfer_without_mutating() -> None:
    origin = cast(Any, SimpleNamespace(position=object()))
    destination = cast(Any, SimpleNamespace(position=object()))
    blue_transfer = TransferOrder(origin, destination, {}, player=Player.BLUE)
    red_transfer = TransferOrder(origin, destination, {}, player=Player.RED)
    transport = MultiGroupTransport("Convoy", origin, destination)
    transport.add_units(blue_transfer)

    with pytest.raises(ValueError, match="ownership"):
        transport.add_units(red_transfer)

    assert transport.transfers == [blue_transfer]
    assert blue_transfer.transport is transport
    assert red_transfer.transport is None


def test_pending_transfers_list_context_menu_delegates_cancel_predicate(
    app: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    transfer = cast(
        Any, SimpleNamespace(player=Player.BLUE, description="No transports available")
    )
    blue_transfers = MagicMock(pending_transfers=[transfer], pending_transfer_count=1)
    game = SimpleNamespace(
        settings=SimpleNamespace(enable_enemy_buy_sell=False),
        coalition_for=lambda player: SimpleNamespace(transfers=blue_transfers),
    )
    game_model = cast(Any, SimpleNamespace(game=game))
    transfer_model = TransferModel(game_model)
    game_model.transfer_model = transfer_model
    dialog = PendingTransfersDialog(game_model)
    list_widget = dialog.transfer_list
    list_widget.resize(200, 100)
    list_widget.show()
    app.processEvents()
    menu_exec = MagicMock()
    monkeypatch.setattr(QMenu, "exec_", menu_exec)
    event = QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse,
        list_widget.visualRect(list_widget.model().index(0, 0)).center(),
        QPoint(10, 10),
    )
    list_widget.contextMenuEvent(event)

    menu_exec.assert_called_once()


@typing.no_type_check
def test_red_transfer_destination_combo_uses_red_friendly_points(
    app: QApplication,
) -> None:
    origin = cast(Any, SimpleNamespace(name="origin"))
    red_destination = cast(
        Any,
        SimpleNamespace(
            name="red destination",
            captured=Player.RED,
            can_deploy_ground_units=True,
            is_friendly=lambda to_player: red_destination.captured == to_player,
        ),
    )
    blue_destination = cast(
        Any,
        SimpleNamespace(
            name="blue destination",
            captured=Player.BLUE,
            can_deploy_ground_units=True,
            is_friendly=lambda to_player: blue_destination.captured == to_player,
        ),
    )
    neutral_destination = cast(
        Any,
        SimpleNamespace(
            name="neutral destination",
            captured=Player.NEUTRAL,
            can_deploy_ground_units=True,
            is_friendly=lambda to_player: neutral_destination.captured == to_player,
        ),
    )
    game = cast(
        Any,
        SimpleNamespace(
            theater=SimpleNamespace(
                controlpoints=[
                    origin,
                    red_destination,
                    blue_destination,
                    neutral_destination,
                ]
            ),
            transit_network_for=lambda player: SimpleNamespace(
                has_path_between=lambda a, b: True
            ),
        ),
    )
    origin.captured = Player.RED

    combo = TransferDestinationComboBox(game, origin)

    assert [combo.itemData(i) for i in range(combo.count())] == [red_destination]


@typing.no_type_check
def test_red_transfer_grid_uses_red_faction_units(app: QApplication) -> None:
    unit_type = cast(Any, MagicMock(display_name="Red tank"))
    origin = cast(
        Any,
        SimpleNamespace(
            base=SimpleNamespace(total_units_of_type=lambda unit: 1),
            captured=Player.RED,
        ),
    )
    game_model = cast(
        Any,
        SimpleNamespace(
            game=SimpleNamespace(
                faction_for=lambda player: SimpleNamespace(
                    ground_units={unit_type} if player is Player.RED else set()
                )
            )
        ),
    )

    grid = ScrollingUnitTransferGrid(origin, game_model)

    assert grid.transfers == {}
    assert any(label.text() == "<b>Red tank</b>" for label in grid.findChildren(QLabel))


@typing.no_type_check
def test_red_base_menu_budget_uses_captured_coalition() -> None:
    menu = QBaseMenu2.__new__(QBaseMenu2)
    menu.cp = SimpleNamespace(captured=Player.RED)
    menu.budget_display = MagicMock()
    menu.update_budget(
        SimpleNamespace(
            blue=SimpleNamespace(budget=10),
            red=SimpleNamespace(budget=20),
            settings=SimpleNamespace(enable_enemy_buy_sell=True),
        )
    )
    menu.budget_display.setText.assert_called_once()
    assert "20" in menu.budget_display.setText.call_args.args[0]


@typing.no_type_check
def test_red_base_menu_budget_shows_blue_budget_with_cheat_disabled() -> None:
    menu = QBaseMenu2.__new__(QBaseMenu2)
    menu.cp = SimpleNamespace(captured=Player.RED)
    menu.budget_display = MagicMock()
    menu.update_budget(
        SimpleNamespace(
            blue=SimpleNamespace(budget=10),
            red=SimpleNamespace(budget=20),
            settings=SimpleNamespace(enable_enemy_buy_sell=False),
        )
    )
    assert "10" in menu.budget_display.setText.call_args.args[0]


@typing.no_type_check
def test_transfer_routing_uses_owner_after_origin_is_captured() -> None:
    origin = cast(
        Any,
        SimpleNamespace(name="Origin", captured=Player.RED, position=object()),
    )
    destination = cast(
        Any,
        SimpleNamespace(name="Destination", captured=Player.BLUE, position=object()),
    )
    blue_network = object()
    red_network = object()
    game = SimpleNamespace(
        transit_network_for=lambda player: (
            blue_network if player is Player.BLUE else red_network
        )
    )
    pending = PendingTransfers(cast(Any, game), Player.BLUE)
    transfer = TransferOrder(origin, destination, {}, player=Player.BLUE)

    assert pending.network is blue_network


@typing.no_type_check
def test_transport_identity_uses_contained_transfer_owner_after_capture() -> None:
    blue_coalition = object()
    game = SimpleNamespace(
        coalition_for=lambda player: (
            blue_coalition if player is Player.BLUE else object()
        )
    )
    origin = cast(
        Any,
        SimpleNamespace(
            captured=Player.BLUE,
            position=object(),
            coalition=SimpleNamespace(game=game),
        ),
    )
    destination = cast(Any, SimpleNamespace(position=object()))
    transfer = TransferOrder(origin, destination, {}, player=Player.BLUE)
    convoy = MultiGroupTransport("Convoy", origin, destination)
    convoy.add_units(transfer)

    origin.captured = Player.RED

    assert convoy.is_friendly(Player.BLUE)
    assert convoy.coalition is blue_coalition


def test_airlift_rejects_helicopter_when_pickup_to_drop_off_exceeds_range() -> None:
    max_range = AirliftPlanner.HELO_MAX_RANGE.meters
    home = Point(0, 0, None)  # type: ignore[arg-type]
    pickup = Point(-0.6 * max_range, 0, None)  # type: ignore[arg-type]
    drop_off = Point(0.6 * max_range, 0, None)  # type: ignore[arg-type]
    transfer = cast(
        Any,
        SimpleNamespace(
            origin=SimpleNamespace(can_operate=lambda _unit_type: True),
            player=Player.BLUE,
            position=SimpleNamespace(position=pickup),
        ),
    )
    next_stop = cast(
        Any,
        SimpleNamespace(
            can_operate=lambda _unit_type: True,
            position=drop_off,
        ),
    )
    planner = object.__new__(AirliftPlanner)
    planner.transfer = transfer
    planner.next_stop = next_stop
    helicopter = cast(
        Any,
        SimpleNamespace(
            capable_of=lambda _task: True,
            dcs_unit_type=SimpleNamespace(helicopter=True),
        ),
    )
    airfield = cast(Any, SimpleNamespace(position=home))

    assert not planner.compatible_with_mission(helicopter, airfield)


def _cancel_test_point(name: str, captured: Player) -> Any:
    point = SimpleNamespace(
        name=name, captured=captured, base=Base(), position=object()
    )
    point.is_friendly = lambda player: point.captured == player
    return point


@typing.no_type_check
def test_cancel_refunds_multi_hop_transfer_at_origin() -> None:
    unit_type = cast(Any, object())
    origin = _cancel_test_point("Origin", Player.BLUE)
    stop = _cancel_test_point("Stop", Player.BLUE)
    destination = _cancel_test_point("Destination", Player.BLUE)
    pending = PendingTransfers(cast(Any, SimpleNamespace()), Player.BLUE)
    transfer = TransferOrder(origin, destination, {unit_type: 2}, player=Player.BLUE)
    pending.pending_transfers.append(transfer)
    transfer.position = stop

    pending.cancel_transfer(transfer, GameUpdateEvents())

    assert origin.base.total_units_of_type(unit_type) == 2
    assert stop.base.total_units_of_type(unit_type) == 0
    assert pending.pending_transfers == []


@typing.no_type_check
def test_cancel_after_origin_capture_halts_units_instead_of_refunding_enemy() -> None:
    unit_type = cast(Any, object())
    origin = _cancel_test_point("Origin", Player.RED)
    stop = _cancel_test_point("Stop", Player.RED)
    destination = _cancel_test_point("Destination", Player.RED)
    pending = PendingTransfers(cast(Any, SimpleNamespace()), Player.RED)
    transfer = TransferOrder(origin, destination, {unit_type: 1}, player=Player.RED)
    pending.pending_transfers.append(transfer)
    transfer.position = stop
    origin.captured = Player.BLUE

    pending.cancel_transfer(transfer, GameUpdateEvents())

    assert origin.base.total_units_of_type(unit_type) == 0
    assert stop.base.total_units_of_type(unit_type) == 1


@typing.no_type_check
def test_cancel_at_captured_origin_does_not_hand_units_to_enemy() -> None:
    unit_type = cast(Any, object())
    origin = _cancel_test_point("Origin", Player.RED)
    destination = _cancel_test_point("Destination", Player.RED)
    pending = PendingTransfers(cast(Any, SimpleNamespace()), Player.RED)
    transfer = TransferOrder(origin, destination, {unit_type: 1}, player=Player.RED)
    pending.pending_transfers.append(transfer)
    origin.captured = Player.BLUE

    pending.cancel_transfer(transfer, GameUpdateEvents())

    assert origin.base.total_units_of_type(unit_type) == 0
    assert transfer.units == {}


@typing.no_type_check
def test_red_ground_forces_strategy_lists_only_hostile_neighbours(
    app: QApplication,
) -> None:
    def point(name: str, captured: Player) -> Any:
        p = SimpleNamespace(id=name, name=name, captured=captured, stances={})
        p.is_friendly = lambda player: p.captured == player
        return p

    blue = point("Blue", Player.BLUE)
    red_neighbour = point("Red neighbour", Player.RED)
    neutral = point("Neutral", Player.NEUTRAL)
    cp = point("Red base", Player.RED)
    cp.connected_points = [blue, red_neighbour, neutral]
    game = SimpleNamespace(settings=SimpleNamespace(enable_frontline_cheats=False))

    strategy = QGroundForcesStrategy(cp, game)

    labels = [label.text() for label in strategy.findChildren(QLabel)]
    assert labels == ["Blue"]
    assert set(cp.stances) == {"Blue"}


@typing.no_type_check
def test_transfer_model_resets_when_airlift_split_adds_rows() -> None:
    blue_transfers = PendingTransfers(cast(Any, SimpleNamespace()), Player.BLUE)
    transfer = cast(
        Any, SimpleNamespace(player=Player.BLUE, origin=None, destination=None)
    )
    split = cast(Any, SimpleNamespace(player=Player.BLUE))

    def new_transfer(new: Any, _now: Any, _events: Any) -> None:
        blue_transfers.pending_transfers.extend([new, split])

    blue_transfers.new_transfer = new_transfer
    game = SimpleNamespace(
        settings=SimpleNamespace(enable_enemy_buy_sell=False),
        coalition_for=lambda player: SimpleNamespace(transfers=blue_transfers),
        refresh_motorpools=lambda *args, **kwargs: False,
    )
    model = TransferModel(cast(Any, SimpleNamespace(game=game)))
    resets = []
    model.modelReset.connect(lambda: resets.append(True))

    model.new_transfer(transfer, datetime.now())

    assert model.rowCount() == 2
    assert resets == [True]


@pytest.mark.parametrize("cheat_enabled", [True, False])
def test_red_ground_forces_hq_shows_frontline_controls_only_with_cheat(
    app: QApplication, monkeypatch: pytest.MonkeyPatch, cheat_enabled: bool
) -> None:
    from PySide6.QtWidgets import QWidget

    import qt_ui.windows.basemenu.ground_forces.QGroundForcesHQ as hq_module

    created: list[str] = []

    def stub(name: str) -> Any:
        def make(*_args: Any) -> QWidget:
            created.append(name)
            return QWidget()

        return make

    monkeypatch.setattr(hq_module, "QArmorRecruitmentMenu", stub("recruitment"))
    monkeypatch.setattr(hq_module, "QGroundForcesStrategy", stub("strategy"))
    cp = SimpleNamespace(captured=Player.RED)
    game = SimpleNamespace(
        settings=SimpleNamespace(enable_enemy_buy_sell=cheat_enabled)
    )

    hq_module.QGroundForcesHQ(cast(Any, cp), cast(Any, SimpleNamespace(game=game)))

    expected = ["recruitment", "strategy"] if cheat_enabled else ["recruitment"]
    assert created == expected


def _transport_test_points() -> tuple[Any, Any]:
    origin = cast(
        Any, SimpleNamespace(name="Origin", captured=Player.RED, position=object())
    )
    destination = cast(Any, SimpleNamespace(name="Destination", position=object()))
    return origin, destination


def test_emptied_transport_keeps_owner_of_its_last_transfer() -> None:
    origin, destination = _transport_test_points()
    transfer = TransferOrder(origin, destination, {}, player=Player.RED)
    convoy = MultiGroupTransport("Convoy", origin, destination)
    convoy.add_units(transfer)
    convoy.remove_units(transfer)
    origin.captured = Player.BLUE

    assert convoy.player_owned is Player.RED
    assert convoy.is_friendly(Player.RED)


def test_emptied_transport_from_old_save_falls_back_to_origin_owner() -> None:
    origin, destination = _transport_test_points()
    convoy = MultiGroupTransport("Convoy", origin, destination)
    del convoy.owner

    assert convoy.player_owned is Player.RED


def test_split_transfer_stays_at_current_position() -> None:
    unit_type = cast(Any, object())
    origin, destination = _transport_test_points()
    stop = cast(Any, SimpleNamespace(name="Stop", position=object()))
    pending = PendingTransfers(cast(Any, SimpleNamespace()), Player.RED)
    transfer = TransferOrder(origin, destination, {unit_type: 4}, player=Player.RED)
    transfer.position = stop

    split = pending.split_transfer(transfer, 2)

    assert split.position is stop


@pytest.mark.parametrize(
    "player, cheat, automate_blue, automate_opfor, expected",
    [
        (Player.BLUE, True, True, False, True),
        (Player.BLUE, True, False, True, False),
        (Player.RED, False, True, False, True),
        (Player.RED, True, True, True, True),
        (Player.RED, True, True, False, False),
    ],
)
def test_front_line_stance_automation_respects_opfor_setting(
    player: Player,
    cheat: bool,
    automate_blue: bool,
    automate_opfor: bool,
    expected: bool,
) -> None:
    from game.commander.tasks.frontlinestancetask import FrontLineStanceTask

    state = SimpleNamespace(
        context=SimpleNamespace(
            coalition=SimpleNamespace(player=player),
            settings=SimpleNamespace(
                enable_enemy_buy_sell=cheat,
                automate_front_line_stance=automate_blue,
                automate_opfor_front_line_stance=automate_opfor,
            ),
        )
    )

    assert FrontLineStanceTask.management_allowed(cast(Any, state)) is expected
