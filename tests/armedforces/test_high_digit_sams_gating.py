"""A faction must not field High Digit SAMs units when neither HDS build is enabled.

Retribution does not hide mod units on its own: `Faction.apply_mod_settings` has to
remove each one, by DCS unit id. A unit it misses stays in the faction, DCS drops the
unknown type from the mission, and Retribution keeps planning against a site that is not
there.
"""

from __future__ import annotations

import copy

import pytest

from game import persistency
from game.factions import FACTIONS
from game.factions import faction as faction_module
from game.theater.start_generator import ModSettings

_HDS = "pydcs_extensions.highdigitsams.highdigitsams"

# Presets that only the Ultimate Compilation can field.
_ULTIMATE_ONLY = {
    "SA-21/S-400",
    "SA-23B/S-300V4",
    "SA-10A/S-300PT",
    "Pantsir-SM SHORAD",
    "ZU-23 Technicals (ERO)",
}


@pytest.fixture(autouse=True)
def _init_persistency(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    persistency.setup(
        str(tmp_path_factory.mktemp("saved_games")),
        prefer_liberation_payloads=False,
        port=0,
    )
    # apply_mod_settings also patches pylons on pydcs's global aircraft classes. That
    # is irrelevant here and would leak into other tests.
    for name in dir(faction_module):
        if name.startswith(("inject_", "eject_")):
            monkeypatch.setattr(faction_module, name, lambda: None)


def _hds_leftovers(faction_name: str) -> list[str]:
    faction = copy.deepcopy(FACTIONS[faction_name])
    faction.apply_mod_settings(ModSettings())
    units = [
        u.variant_id
        for u in faction.accessible_units
        if u.dcs_unit_type.__module__ == _HDS
    ]
    presets = [
        pg.name
        for pg in faction.preset_groups
        if any(u.dcs_unit_type.__module__ == _HDS for u in pg.units)
    ]
    return units + presets


def test_no_hds_unit_survives_with_hds_disabled() -> None:
    FACTIONS.initialize()
    leftovers = {name: _hds_leftovers(name) for name in FACTIONS}
    leftovers = {name: left for name, left in leftovers.items() if left}
    assert not leftovers, f"High Digit SAMs units with the mod off: {leftovers}"


def test_ultimate_presets_need_the_ultimate_build() -> None:
    FACTIONS.initialize()
    leftovers = {}
    for name in FACTIONS:
        faction = copy.deepcopy(FACTIONS[name])
        faction.apply_mod_settings(ModSettings(high_digit_sams=True))
        left = [pg.name for pg in faction.preset_groups if pg.name in _ULTIMATE_ONLY]
        if left:
            leftovers[name] = left
    assert not leftovers, f"Ultimate-only presets on HDS 2.1.0: {leftovers}"
