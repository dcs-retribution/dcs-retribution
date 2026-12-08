"""Campaign-fog filtering of automatic target selection.

The player coalition's automatic attack target selection uses known targets
only while campaign fog is enabled, so undiscovered enemy locations cannot
leak into an automatically planned package. The enemy coalition's planner
keeps true knowledge: enemy AI and threat routing are unchanged by fog. Fog
off preserves ordinary target discovery.
"""

from types import SimpleNamespace
from typing import Any
from uuid import uuid4

from dcs.mapping import Point

from game.commander.objectivefinder import ObjectiveFinder
from game.intel import IntelStore, SiteObservation
from game.theater.controlpoint import Player
from game.theater.presetlocation import PresetLocation
from game.theater.theatergroundobject import (
    BuildingGroundObject,
    SamGroundObject,
)
from game.utils import Heading


def _sam(cp: Any, name: str, x: float = 0.0, y: float = 0.0) -> SamGroundObject:
    location = PresetLocation(
        name=f"{name}-loc",
        position=Point(x, y, None),  # type: ignore[arg-type]
        heading=Heading(0),
    )
    sam = SamGroundObject(name=name, location=location, control_point=cp, task=None)
    # is_dead reads alive unit counts; a live garrison keeps the site targetable.
    sam.groups = [SimpleNamespace(alive_units=1)]  # type: ignore[list-item]
    return sam


def _building(cp: Any, name: str) -> BuildingGroundObject:
    location = PresetLocation(
        name=f"{name}-loc",
        position=Point(0, 0, None),  # type: ignore[arg-type]
        heading=Heading(0),
    )
    building = BuildingGroundObject(
        name=name,
        category="building",
        location=location,
        control_point=cp,
        task=None,
    )
    building.groups = [SimpleNamespace(alive_units=1)]  # type: ignore[list-item]
    return building


def _cp(captured: Player, ground_objects: list[Any]) -> Any:
    return SimpleNamespace(
        id=uuid4(),
        captured=captured,
        position=Point(50000, 50000, None),  # type: ignore[arg-type]
        ground_objects=ground_objects,
        is_friendly=lambda player: captured == player,
    )


def _game(*, enabled: bool, controlpoints: list[Any]) -> Any:
    return SimpleNamespace(
        settings=SimpleNamespace(
            campaign_fog_of_war=enabled,
            plugin_option=lambda _name: False,
        ),
        intel=IntelStore(),
        turn=3,
        theater=SimpleNamespace(terrain=None, controlpoints=controlpoints),
    )


def test_blue_planner_selects_known_air_defenses_only() -> None:
    friendly = _cp(Player.BLUE, [])
    enemy = _cp(Player.RED, [])
    known = _sam(enemy, "found-sam", x=1000, y=1000)
    unknown = _sam(enemy, "hidden-sam", x=2000, y=2000)
    enemy.ground_objects = [known, unknown]
    game = _game(enabled=True, controlpoints=[friendly, enemy])
    game.intel.report_site(
        known.id, SiteObservation(position=(1000.0, 1000.0)), turn=game.turn
    )

    assert list(ObjectiveFinder(game, Player.BLUE).enemy_air_defenses()) == [known]


def test_blue_planner_selects_known_strike_targets_only() -> None:
    friendly = _cp(Player.BLUE, [])
    enemy = _cp(Player.RED, [])
    known = _building(enemy, "found-depot")
    unknown = _building(enemy, "hidden-depot")
    enemy.ground_objects = [known, unknown]
    game = _game(enabled=True, controlpoints=[friendly, enemy])
    game.intel.report_site(
        known.id, SiteObservation(position=(0.0, 0.0)), turn=game.turn
    )

    assert list(ObjectiveFinder(game, Player.BLUE).strike_targets()) == [known]


def test_blue_planner_sees_all_targets_without_fog() -> None:
    friendly = _cp(Player.BLUE, [])
    enemy = _cp(Player.RED, [])
    unknown = _sam(enemy, "hidden-sam")
    enemy.ground_objects = [unknown]
    game = _game(enabled=False, controlpoints=[friendly, enemy])

    assert list(ObjectiveFinder(game, Player.BLUE).enemy_air_defenses()) == [unknown]


def test_red_planner_keeps_true_knowledge() -> None:
    # The enemy coalition's planner ignores fog entirely: red AI plans against
    # live blue targets even when blue holds no intelligence about red.
    friendly_for_red = _cp(Player.RED, [])
    enemy_for_red = _cp(Player.BLUE, [])
    known = _sam(enemy_for_red, "found-sam")
    unknown = _sam(enemy_for_red, "hidden-sam")
    enemy_for_red.ground_objects = [known, unknown]
    game = _game(enabled=True, controlpoints=[friendly_for_red, enemy_for_red])
    game.intel.report_site(
        known.id, SiteObservation(position=(0.0, 0.0)), turn=game.turn
    )

    found = list(ObjectiveFinder(game, Player.RED).enemy_air_defenses())
    assert known in found
    assert unknown in found
