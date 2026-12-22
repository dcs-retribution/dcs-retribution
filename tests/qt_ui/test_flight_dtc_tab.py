from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

from game.ato.dtcoptions import DtcOptions
from game.settings import Settings
from game.settings.settings import DtcCartridgeLoading
from game.theater.player import Player
from qt_ui.windows.mission.flight.QFlightDtcTab import QFlightDtcTab


@pytest.fixture(scope="module", autouse=True)
def _qapp() -> Any:
    return QApplication.instance() or QApplication([])


def _flight(dcs_id: str = "F-16C_50", player: Player = Player.BLUE) -> Any:
    return SimpleNamespace(
        dtc_options=DtcOptions(),
        blue=player,
        unit_type=SimpleNamespace(dcs_unit_type=SimpleNamespace(id=dcs_id)),
    )


def test_tab_is_only_offered_where_a_cartridge_is_built() -> None:
    assert QFlightDtcTab.supports(_flight("FA-18C_hornet"))
    assert not QFlightDtcTab.supports(_flight("F-15C"))
    assert not QFlightDtcTab.supports(_flight(player=Player.RED))


def test_tab_lists_the_jets_own_sections_and_writes_the_flight() -> None:
    flight = _flight()
    tab = QFlightDtcTab(flight, Settings())
    assert "comms" not in tab.section_boxes
    tab.section_boxes["threat_rings"].setChecked(False)
    assert flight.dtc_options == DtcOptions(threat_rings=False)


def test_loading_choice_is_written_and_shown_again() -> None:
    flight = _flight()
    tab = QFlightDtcTab(flight, Settings())
    assert tab.loading_selector.currentText() == "Campaign setting (Match the start)"

    tab.loading_selector.setCurrentText("Off")
    assert flight.dtc_options.loading is DtcCartridgeLoading.OFF
    assert not tab.contents.isEnabled()

    again = QFlightDtcTab(flight, Settings())
    assert again.loading_selector.currentText() == "Off"
    again.loading_selector.setCurrentIndex(0)
    assert flight.dtc_options == DtcOptions()
    assert again.contents.isEnabled()
