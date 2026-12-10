"""Campaign-fog behavior on mission generation surfaces.

Campaign fog forces the DCS F10 fog-of-war view onto the generated mission,
suppresses generated map marks for undiscovered enemy locations, and renders
known SEAD/DEAD targets from the dated intelligence snapshot on the kneeboard.
Fog off preserves the ordinary generated mission, and the user's ordinary
visibility option is never mutated.
"""

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from dcs.forcedoptions import ForcedOptions
from dcs.mission import Mission
from dcs.mapping import LatLng, Point

from game.ato.flighttype import FlightType
from game.intel import IntelStore, SiteObservation, UnitObservation
from game.missiongenerator.forcedoptionsgenerator import ForcedOptionsGenerator
from game.missiongenerator.kneeboard import SeadTaskPage
from game.missiongenerator.triggergenerator import TriggerGenerator
from game.theater.controlpoint import Player
from game.theater.presetlocation import PresetLocation
from game.theater.theatergroundobject import SamGroundObject
from game.utils import Heading


def _patch_latlng(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "dcs.mapping.Point.latlng",
        lambda self: LatLng(self.x, self.y),
    )


def _sam(cp: Any, name: str, x: float = 0.0, y: float = 0.0) -> SamGroundObject:
    location = PresetLocation(
        name=f"{name}-loc",
        position=Point(x, y, None),  # type: ignore[arg-type]
        heading=Heading(0),
    )
    return SamGroundObject(name=name, location=location, control_point=cp, task=None)


def _options_game(*, enabled: bool) -> Any:
    return SimpleNamespace(
        settings=SimpleNamespace(
            campaign_fog_of_war=enabled,
            map_coalition_visibility=ForcedOptions.Views.All,
        ),
        intel=IntelStore(),
    )


# --- Forced options (DCS F10 fog of war) --------------------------------------


def test_fog_forces_f10_allies_view() -> None:
    game = _options_game(enabled=True)
    mission = Mission()

    ForcedOptionsGenerator(mission, game)._set_options_view()

    assert mission.forced_options.options_view == ForcedOptions.Views.Allies
    # The force comes from the fog option, not from mutating the ordinary
    # visibility setting.
    assert game.settings.map_coalition_visibility == ForcedOptions.Views.All


def test_no_fog_keeps_configured_visibility() -> None:
    game = _options_game(enabled=False)
    mission = Mission()

    ForcedOptionsGenerator(mission, game)._set_options_view()

    assert mission.forced_options.options_view == ForcedOptions.Views.All
    assert game.settings.map_coalition_visibility == ForcedOptions.Views.All


# --- Generated map marks -------------------------------------------------------


class _RecordingTriggers:
    def __init__(self) -> None:
        self.zones: list[tuple[float, float]] = []

    def add_triggerzone(
        self, location: Any, radius: int, hidden: bool, name: str
    ) -> Any:
        self.zones.append((location.x, location.y))
        return SimpleNamespace(id=len(self.zones))


def _marks_mission() -> Any:
    return SimpleNamespace(
        triggers=_RecordingTriggers(),
        triggerrules=SimpleNamespace(triggers=[]),
    )


def _marks_game(*, enabled: bool, controlpoints: list[Any]) -> Any:
    return SimpleNamespace(
        settings=SimpleNamespace(
            campaign_fog_of_war=enabled,
            generate_marks=True,
        ),
        intel=IntelStore(),
        turn=2,
        theater=SimpleNamespace(terrain=None, controlpoints=controlpoints),
    )


def test_marks_skip_unknown_enemy_sites() -> None:
    blue_cp = SimpleNamespace(captured=Player.BLUE, ground_objects=[])
    red_cp = SimpleNamespace(captured=Player.RED, ground_objects=[])
    unknown = _sam(red_cp, "hidden-sam")
    known = _sam(red_cp, "found-sam")
    red_cp.ground_objects = [unknown, known]
    game = _marks_game(enabled=True, controlpoints=[blue_cp, red_cp])
    game.intel.report_site(
        known.id, SiteObservation(position=(77.0, 88.0)), turn=game.turn
    )

    mission = _marks_mission()
    TriggerGenerator(mission, game)._gen_markers()

    # One mark: the reported site, at its dated snapshot position rather than
    # its live position. The undiscovered site contributes no mark.
    assert mission.triggers.zones == [(77.0, 88.0)]
    assert len(mission.triggerrules.triggers) == 1


def test_marks_render_live_positions_without_fog() -> None:
    blue_cp = SimpleNamespace(captured=Player.BLUE, ground_objects=[])
    red_cp = SimpleNamespace(captured=Player.RED, ground_objects=[])
    site = _sam(red_cp, "sam", x=1000.0, y=2000.0)
    red_cp.ground_objects = [site]
    game = _marks_game(enabled=False, controlpoints=[blue_cp, red_cp])

    mission = _marks_mission()
    TriggerGenerator(mission, game)._gen_markers()

    assert mission.triggers.zones == [(p.x, p.y) for p in list(site.mark_locations)]


def test_friendly_marks_stay_live_with_fog() -> None:
    blue_cp = SimpleNamespace(captured=Player.BLUE, ground_objects=[])
    site = _sam(blue_cp, "ally-sam", x=5.0, y=6.0)
    blue_cp.ground_objects = [site]
    red_cp = SimpleNamespace(captured=Player.RED, ground_objects=[])
    game = _marks_game(enabled=True, controlpoints=[blue_cp, red_cp])

    mission = _marks_mission()
    TriggerGenerator(mission, game)._gen_markers()

    # Fog conceals the enemy, not friendly forces.
    assert mission.triggers.zones == [(5.0, 6.0)]


# --- SEAD/DEAD kneeboard target info -------------------------------------------


class _RecordingWriter:
    instance: "_RecordingWriter | None" = None

    def __init__(self, dark_theme: bool) -> None:
        self.titles: list[str] = []
        self.tables: list[tuple[list[list[str]], list[str]]] = []
        self.written_paths: list[Path] = []
        _RecordingWriter.instance = self

    def title(self, text: str) -> None:
        self.titles.append(text)

    def table(self, rows: list[list[str]], headers: list[str]) -> None:
        self.tables.append((rows, headers))

    def write(self, path: Path) -> None:
        self.written_paths.append(path)


def _sead_game(*, enabled: bool) -> Any:
    return SimpleNamespace(
        settings=SimpleNamespace(campaign_fog_of_war=enabled),
        intel=IntelStore(),
        turn=4,
        theater=SimpleNamespace(terrain=None),
    )


def _flight(target: Any) -> Any:
    return SimpleNamespace(
        callsign="Viper 1",
        custom_name=None,
        flight_type=FlightType.DEAD,
        package=SimpleNamespace(target=target),
    )


def test_sead_page_renders_snapshot_with_fog(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_latlng(monkeypatch)
    monkeypatch.setattr(
        "game.missiongenerator.kneeboard.KneeboardPageWriter", _RecordingWriter
    )
    game = _sead_game(enabled=True)
    cp = SimpleNamespace(captured=Player.RED)
    sam = _sam(cp, "radar")
    game.intel.report_site(
        sam.id,
        SiteObservation(
            position=(7000.0, 8000.0),
            units=(
                UnitObservation(1, "SA-11", health_fraction=0.5),
                UnitObservation(2, "SA-6", alive=False),
            ),
        ),
        turn=3,
    )

    SeadTaskPage(_flight(sam), False, game).write(Path("page"))

    writer = _RecordingWriter.instance
    assert writer is not None
    # The title carries the intelligence age at mission generation time.
    assert "Intel: 1 turns old" in writer.titles[0]
    rows, headers = writer.tables[0]
    assert headers == ["Description", "ALIC", "Location", "Status"]
    # Rows describe the snapshot: unit types only, no ALIC, observed health.
    assert rows[0][:2] == ["SA-11", "-"]
    assert rows[0][3] == "50%"
    assert rows[1][0] == "SA-6"
    assert rows[1][3] == "Destroyed"


def test_sead_page_renders_live_without_fog(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "game.missiongenerator.kneeboard.KneeboardPageWriter", _RecordingWriter
    )
    game = _sead_game(enabled=False)
    cp = SimpleNamespace(captured=Player.RED)
    sam = _sam(cp, "radar")

    SeadTaskPage(_flight(sam), False, game).write(Path("page"))

    writer = _RecordingWriter.instance
    assert writer is not None
    assert writer.titles[0] == "Viper 1 DEAD Target Info"
    _, headers = writer.tables[0]
    assert headers == ["Description", "ALIC", "Location"]


def test_sead_page_friendly_target_renders_live(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "game.missiongenerator.kneeboard.KneeboardPageWriter", _RecordingWriter
    )
    game = _sead_game(enabled=True)
    cp = SimpleNamespace(captured=Player.BLUE)
    sam = _sam(cp, "friendly-radar")

    SeadTaskPage(_flight(sam), False, game).write(Path("page"))

    writer = _RecordingWriter.instance
    assert writer is not None
    # Intel snapshot rendering applies to enemy targets only.
    assert writer.titles[0] == "Viper 1 DEAD Target Info"
