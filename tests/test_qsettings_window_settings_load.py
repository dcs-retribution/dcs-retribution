import json
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from qt_ui.windows.settings.QSettingsWindow import QSettingsWidget


class FakeSettings:
    def __init__(self) -> None:
        self.value = "old"

    @staticmethod
    def obj_hook(value: dict[str, Any]) -> dict[str, Any]:
        return value

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.__dict__.update(state)


def _assert_load_publishes(
    monkeypatch: Any, load: Any, game: Any, expected: Any
) -> None:
    queued: list[Any] = []
    updates: list[Any] = []
    monkeypatch.setattr(
        "qt_ui.windows.settings.QSettingsWindow.GameUpdateEvents",
        lambda: SimpleNamespace(refresh_game_state=False, marker=expected),
    )
    monkeypatch.setattr(
        "qt_ui.windows.settings.QSettingsWindow.EventStream",
        SimpleNamespace(put_nowait=queued.append),
    )
    monkeypatch.setattr(
        "qt_ui.windows.settings.QSettingsWindow.GameUpdateSignal",
        SimpleNamespace(
            get_instance=lambda: SimpleNamespace(updateGame=updates.append)
        ),
    )

    load()

    assert len(game.computed) == 1
    assert game.computed[0].marker == expected
    assert game.computed[0].refresh_game_state is True
    assert queued == game.computed
    assert updates == [game]


def test_archive_load_publishes_without_rewriting_loaded_values(
    monkeypatch: Any, tmp_path: Path
) -> None:
    settings = FakeSettings()
    game = SimpleNamespace(computed=[])
    game.compute_unculled_zones = lambda events: game.computed.append(events)
    archive = tmp_path / "Loaded.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("Loaded.json", json.dumps({"value": "archive"}))

    monkeypatch.setattr(
        "qt_ui.windows.settings.QSettingsWindow.settings_dir", lambda: tmp_path
    )
    monkeypatch.setattr(
        "qt_ui.windows.settings.QSettingsWindow.QFileDialog",
        lambda **_kwargs: SimpleNamespace(
            exec_=lambda: True, selectedFiles=lambda: [str(archive)]
        ),
    )
    widget = cast(Any, SimpleNamespace(settings=settings, game=game))
    widget.update_from_settings = lambda: None
    widget._publish_settings_loaded = lambda: QSettingsWidget._publish_settings_loaded(
        widget
    )
    _assert_load_publishes(
        monkeypatch,
        lambda: QSettingsWidget.load_settings(widget),
        game,
        "archive-event",
    )
    assert settings.value == "archive"


def test_default_load_publishes_without_rewriting_loaded_values(
    monkeypatch: Any, tmp_path: Path
) -> None:
    settings = FakeSettings()
    game = SimpleNamespace(computed=[])
    game.compute_unculled_zones = lambda events: game.computed.append(events)
    with zipfile.ZipFile(tmp_path / "Default.zip", "w") as zf:
        zf.writestr("Default.json", json.dumps({"value": "default"}))

    monkeypatch.setattr(
        "qt_ui.windows.settings.QSettingsWindow.settings_dir", lambda: tmp_path
    )
    widget = cast(Any, SimpleNamespace(settings=settings, game=game))
    widget.update_from_settings = lambda: None
    widget._publish_settings_loaded = lambda: QSettingsWidget._publish_settings_loaded(
        widget
    )
    _assert_load_publishes(
        monkeypatch,
        lambda: QSettingsWidget.load_default_settings(widget),
        game,
        "default-event",
    )
    assert settings.value == "default"


def test_settings_only_default_load_does_not_publish(
    monkeypatch: Any, tmp_path: Path
) -> None:
    with zipfile.ZipFile(tmp_path / "Default.zip", "w") as zf:
        zf.writestr("Default.json", json.dumps({"value": "default"}))
    monkeypatch.setattr(
        "qt_ui.windows.settings.QSettingsWindow.settings_dir", lambda: tmp_path
    )
    monkeypatch.setattr(
        "qt_ui.windows.settings.QSettingsWindow.GameUpdateEvents",
        lambda: (_ for _ in ()).throw(AssertionError("unexpected publication")),
    )
    widget = cast(Any, SimpleNamespace(settings=FakeSettings(), game=None))
    widget.update_from_settings = lambda: None
    widget._publish_settings_loaded = lambda: QSettingsWidget._publish_settings_loaded(
        widget
    )

    QSettingsWidget.load_default_settings(widget)
    assert widget.settings.value == "default"
