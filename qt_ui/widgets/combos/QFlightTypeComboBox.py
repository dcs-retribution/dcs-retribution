"""Combo box for selecting a flight's task type."""

from collections.abc import Iterable

from PySide6.QtWidgets import QComboBox

from game.ato.flighttype import FlightType
from game.settings.settings import Settings
from game.theater import ConflictTheater, MissionTarget
from game.theater.player import Player


class QFlightTypeComboBox(QComboBox):
    """Combo box for selecting a flight task type."""

    def __init__(
        self,
        theater: ConflictTheater,
        target: MissionTarget,
        settings: Settings,
        is_ownfor: bool,
        extra_types: Iterable[FlightType] = (),
    ) -> None:
        super().__init__()
        self.theater = theater
        self.target = target
        mission_types = list(
            self.target.mission_types(
                for_player=Player.BLUE if is_ownfor else Player.RED
            )
        )
        for mission_type in extra_types:
            if mission_type not in mission_types:
                mission_types.append(mission_type)
        for mission_type in mission_types:
            if mission_type == FlightType.AIR_ASSAULT and not settings.plugin_option(
                "ctld"
            ):
                # Only add Air Assault if ctld plugin is enabled
                continue
            self.addItem(str(mission_type), userData=mission_type)
