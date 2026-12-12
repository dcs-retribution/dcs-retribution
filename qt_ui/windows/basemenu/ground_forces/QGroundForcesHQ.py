from PySide6.QtWidgets import QFrame, QGridLayout

from game.theater import ControlPoint
from qt_ui.models import GameModel
from qt_ui.windows.basemenu.ground_forces.QArmorRecruitmentMenu import (
    QArmorRecruitmentMenu,
)
from qt_ui.windows.basemenu.ground_forces.QGroundForcesStrategy import (
    QGroundForcesStrategy,
)


class QGroundForcesHQ(QFrame):
    def __init__(self, cp: ControlPoint, game_model: GameModel) -> None:
        super(QGroundForcesHQ, self).__init__()
        self.cp = cp
        self.game_model = game_model
        self.init_ui()

    def init_ui(self):
        layout = QGridLayout()
        layout.addWidget(QArmorRecruitmentMenu(self.cp, self.game_model), 0, 0)
        # Front-line stances are the player's to set only on blue bases; red
        # stances belong to the AI, and QGroundForcesStrategy assumes blue.
        if self.cp.captured.is_blue:
            layout.addWidget(QGroundForcesStrategy(self.cp, self.game_model.game), 0, 1)
        self.setLayout(layout)
