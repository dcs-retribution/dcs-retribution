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
        # Red front-line stances belong to the AI unless the OPFOR buy/sell
        # cheat hands them to the player.
        owner = self.cp.captured
        game = self.game_model.game
        if game is not None and (
            owner.is_blue or (owner.is_red and game.settings.enable_enemy_buy_sell)
        ):
            layout.addWidget(QGroundForcesStrategy(self.cp, game), 0, 1)
        self.setLayout(layout)
