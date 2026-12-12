from copy import deepcopy
from datetime import datetime, timedelta

from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QPushButton
from dcs.weather import Wind

from game.sim import GameUpdateEvents
from game.utils import knots, mps
from game.weather.clouds import Clouds
from game.weather.wind import WindConditions
from qt_ui.widgets.conditions.QAtmosphereAdjustmentWidget import (
    QAtmosphereAdjustmentWidget,
)
from qt_ui.widgets.conditions.QTimeAdjustmentWidget import QTimeAdjustmentWidget
from qt_ui.widgets.conditions.QTimeTurnWidget import QTimeTurnWidget
from qt_ui.widgets.conditions.QWeatherAdjustmentWidget import QWeatherAdjustmentWidget
from qt_ui.widgets.conditions.QWeatherWidget import QWeatherWidget


class QConditionsDialog(QDialog):
    def __init__(self, time_turn: QTimeTurnWidget, weather: QWeatherWidget):
        super().__init__()
        self.time_turn = time_turn
        self.weather = weather
        self.init_ui()

    def init_ui(self):
        self.setWindowTitle("Time & Weather Conditions")
        self.setMinimumSize(760, 380)

        vbox = QVBoxLayout()

        self.time_adjuster = QTimeAdjustmentWidget(self.time_turn)
        vbox.addWidget(self.time_adjuster, 1)
        columns = QHBoxLayout()
        self.weather_adjuster = QWeatherAdjustmentWidget(self.weather)
        columns.addWidget(self.weather_adjuster, 3)
        game_loop = self.time_turn.sim_controller.game_loop
        assert game_loop is not None
        self.atmosphere_adjuster = QAtmosphereAdjustmentWidget(
            self.weather.conditions.weather, game_loop.game.settings.use_auto_fog
        )
        columns.addWidget(self.atmosphere_adjuster, 2)
        vbox.addLayout(columns, 8)

        hbox = QHBoxLayout()
        reject_btn = QPushButton("REJECT")
        reject_btn.setProperty("style", "btn-danger")
        reject_btn.clicked.connect(self.close)
        hbox.addWidget(reject_btn)
        accept_btn = QPushButton("ACCEPT")
        accept_btn.setProperty("style", "btn-success")
        accept_btn.clicked.connect(self.apply_conditions)
        hbox.addWidget(accept_btn)
        vbox.addLayout(hbox, 1)

        self.setLayout(vbox)

    def apply_conditions(self) -> None:
        qdt: datetime = self.time_adjuster.datetime_edit.dateTime().toPython()

        sim = self.time_turn.sim_controller
        current_time = sim.current_time_in_sim_if_game_loaded
        if current_time:
            current_time = deepcopy(current_time)
        sim.game_loop.sim.time = qdt

        game = sim.game_loop.game
        old_start = game.conditions.start_time
        game.date = qdt.date() - timedelta(days=game.turn // 4)
        game.conditions.start_time = qdt
        self.time_turn.set_current_turn(game.turn, game.conditions)

        # TODO: create new weather object

        old_weather = self.weather.conditions.weather
        new_weather_type = self.weather_adjuster.type_selector.currentData()
        new_weather = new_weather_type(
            seasonal_conditions=game.theater.seasonal_conditions,
            day=qdt.date(),
            time_of_day=game.current_turn_time_of_day,
        )

        # self.weather.conditions.weather = WeatherType()
        preset = self.weather_adjuster.preset_selector.currentData()
        new_weather.clouds = Clouds(
            base=self.weather_adjuster.cloud_base.base.value(),
            density=self.weather_adjuster.cloud_density.density.value(),
            thickness=self.weather_adjuster.cloud_thickness.thickness.value(),
            precipitation=self.weather_adjuster.precipitation.selector.currentData(),
            preset=preset,
        )

        # Air, wind and fog rolled for the old type and season are kept only while
        # the type and date are unchanged; otherwise unedited values use the new roll.
        weather_changed = (
            type(old_weather) is not new_weather_type or old_start.date() != qdt.date()
        )

        def _kts_to_mps(kts: int) -> float:
            return round(knots(kts).meters_per_second, 1)

        wa = self.weather_adjuster
        old_wind = old_weather.wind
        layers = [
            (wa.wind_gl_speed, wa.wind_gl_dir, old_wind.at_0m),
            (wa.wind_fl08_speed, wa.wind_fl08_dir, old_wind.at_2000m),
            (wa.wind_fl26_speed, wa.wind_fl26_dir, old_wind.at_8000m),
        ]
        wind_edited = any(
            speed.value() != round(mps(wind.speed or 0).knots)
            or direction.value() != (wind.direction or 0)
            for speed, direction, wind in layers
        )
        if wind_edited or not weather_changed:
            # Without this the rebuilt weather object above would hand back a
            # freshly generated random wind, discarding the one the panel showed.
            winds = [
                Wind(speed=_kts_to_mps(speed.value()), direction=direction.value())
                for speed, direction, _ in layers
            ]
            new_weather.wind = WindConditions(
                at_0m=winds[0], at_2000m=winds[1], at_8000m=winds[2]
            )

        atmosphere = self.atmosphere_adjuster
        if not weather_changed:
            new_weather.atmospheric = atmosphere.atmospheric(old_weather.atmospheric)
            new_weather.fog = atmosphere.fog(old_weather.fog)
            new_weather.dust = atmosphere.dust(old_weather.dust)
        else:
            new_weather.atmospheric = atmosphere.atmospheric(new_weather.atmospheric)
            if atmosphere.visibility_edited():
                new_weather.fog = atmosphere.fog(None)
                new_weather.dust = atmosphere.dust(None)

        self.weather.conditions.weather = new_weather

        self.weather.update_forecast()
        self.weather.updateWinds()
        if game.turn > 0 and current_time is not None and current_time != qdt:
            # Re-time the planned packages onto the new mission start. Re-planning
            # the turn here discarded every hand-built package.
            delta = qdt - old_start
            game.blue.ato.shift_time(delta)
            game.red.ato.shift_time(delta)
            if sim.started:
                # Flights already hold absolute start times once the sim has run;
                # restart it from the new mission start.
                sim.set_game(game)
            events = GameUpdateEvents()
            for ato in (game.blue.ato, game.red.ato):
                for package in ato.packages:
                    events.update_flights_in_package(package)
            sim.sim_update.emit(events)
        self.accept()
