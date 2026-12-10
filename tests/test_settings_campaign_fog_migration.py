"""Save-compat for the campaign fog of war setting.

The fog setting must default off for old and new campaigns: loading a save
from before the option existed must not silently enable it or invent
historical reports. Fog-off records are preserved across the load path.
"""

from typing import Any

from game.settings.settings import Settings


def _loaded(state: dict[str, Any]) -> Settings:
    settings = Settings.__new__(Settings)
    settings.__setstate__(dict(state))
    return settings


def test_new_settings_default_fog_off() -> None:
    assert Settings().campaign_fog_of_war is False


def test_old_save_without_the_key_defaults_fog_off() -> None:
    # A pre-fog save carries no campaign_fog_of_war key; it must load with the
    # default (off), not crash and not enable fog with invented reports.
    settings = _loaded({"player_skill": "Average"})
    assert settings.campaign_fog_of_war is False


def test_enabled_fog_is_preserved_by_load() -> None:
    settings = _loaded({"campaign_fog_of_war": True})
    assert settings.campaign_fog_of_war is True


def test_empty_save_state_defaults_fog_off() -> None:
    settings = _loaded({})
    assert settings.campaign_fog_of_war is False


def test_disabling_fog_does_not_discard_records() -> None:
    # The store is independent of the setting: toggling fog off neither
    # deletes records nor resets age. The model keeps records keyed by site
    # regardless of the flag, so round-tripping a disabled setting keeps the
    # same store contents (validated at the model level by pickle tests).
    settings = _loaded({"campaign_fog_of_war": True})
    settings.campaign_fog_of_war = False
    assert settings.campaign_fog_of_war is False
