from types import SimpleNamespace
from typing import Any, cast

from PySide6.QtWidgets import QApplication

from game.theater import Player
from qt_ui.windows.basemenu.QBaseMenu2 import QBaseMenu2
from qt_ui.windows.basemenu.QBaseMenuTabs import QBaseMenuTabs


def test_enemy_base_live_details_are_hidden_only_with_fog() -> None:
    cp = SimpleNamespace(captured=Player.RED)
    assert QBaseMenu2.enemy_details_are_hidden(
        cast(Any, cp),
        cast(Any, SimpleNamespace(settings=SimpleNamespace(campaign_fog_of_war=True))),
    )
    assert not QBaseMenu2.enemy_details_are_hidden(
        cast(Any, cp),
        cast(Any, SimpleNamespace(settings=SimpleNamespace(campaign_fog_of_war=False))),
    )
    friendly_cp = SimpleNamespace(captured=Player.BLUE)
    assert not QBaseMenu2.enemy_details_are_hidden(
        cast(Any, friendly_cp),
        cast(Any, SimpleNamespace(settings=SimpleNamespace(campaign_fog_of_war=True))),
    )


def test_enemy_base_intel_and_convoy_tabs_are_hidden_under_fog(
    monkeypatch: Any,
) -> None:
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(
        "qt_ui.windows.basemenu.QBaseMenuTabs.QIntelInfo", lambda _cp: None
    )
    monkeypatch.setattr(
        "qt_ui.windows.basemenu.QBaseMenuTabs.DepartingConvoysMenu",
        lambda _cp, _model: None,
    )
    cp = SimpleNamespace(captured=Player.RED)
    game_model = SimpleNamespace(
        game=SimpleNamespace(settings=SimpleNamespace(campaign_fog_of_war=True))
    )
    tabs = QBaseMenuTabs(cast(Any, cp), cast(Any, game_model))
    assert tabs.count() == 0
    assert app is not None
