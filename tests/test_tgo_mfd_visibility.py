"""Tests for MFD threat-ring visibility of theater ground objects.

DCS auto-populates cockpit MFD threat rings (F/A-18 SA page, F-16 HSD, AH-64
TSD) from mission content for hostile groups that are not flagged hidden on
MFD. The generator must hide unknown enemy sites on MFDs so the pre-briefed
rings cannot leak undiscovered sites, while known sites (and sites in
campaigns without fog of war) keep the configured visibility.
"""

from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

from game.missiongenerator.tgogenerator import GroundObjectGenerator
from game.theater.player import Player


def make_generator(hide_on_mfd: bool, captured: Player, fog_on: bool) -> Any:
    ground_object = SimpleNamespace(
        id=uuid4(),
        hide_on_mfd=hide_on_mfd,
        control_point=SimpleNamespace(captured=captured),
    )
    game = SimpleNamespace(
        settings=SimpleNamespace(campaign_fog_of_war=fog_on),
        intel=SimpleNamespace(is_known=lambda site_id: False),
    )
    return GroundObjectGenerator(
        ground_object=cast(Any, ground_object),
        country=cast(Any, None),
        game=cast(Any, game),
        mission=cast(Any, None),
        unit_map=cast(Any, None),
    )


def test_unknown_enemy_site_is_hidden_on_mfd() -> None:
    generator = make_generator(False, Player.RED, fog_on=True)
    assert generator.hidden_on_mfd is True


def test_known_enemy_site_keeps_configured_visibility() -> None:
    # Same fake game (intel never knows anything), but with fog disabled every
    # location is known by definition.
    generator = make_generator(False, Player.RED, fog_on=False)
    assert generator.hidden_on_mfd is False


def test_known_enemy_site_with_campaign_hide_stays_hidden() -> None:
    generator = make_generator(True, Player.RED, fog_on=False)
    assert generator.hidden_on_mfd is True


def test_friendly_site_never_gains_automatic_hiding() -> None:
    # Fog conceals the enemy, not geography: friendly locations stay visible
    # (and keep their configured value) even when unknown to the intel store.
    generator = make_generator(False, Player.BLUE, fog_on=True)
    assert generator.hidden_on_mfd is False
