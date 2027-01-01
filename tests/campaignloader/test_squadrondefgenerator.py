import itertools
import pickle
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from game import persistency
from game.campaignloader.squadrondefgenerator import SquadronDefGenerator
from game.dcs.aircrafttype import AircraftType
from game.factions.faction import Faction

AIRCRAFT = "F/A-18C Hornet (Lot 20)"


@pytest.fixture(autouse=True)
def _persistency(tmp_path: Path) -> None:
    # AircraftType loads unit data that reaches for the saved-games folder.
    persistency.setup(str(tmp_path), prefer_liberation_payloads=False, port=16884)


def make_generator() -> SquadronDefGenerator:
    return SquadronDefGenerator(cast(Faction, SimpleNamespace(country="USA")))


def test_generator_pickles_and_keeps_numbering() -> None:
    generator = make_generator()
    aircraft = AircraftType.named(AIRCRAFT)
    assert generator.generate_for_aircraft(aircraft).name == "Squadron 001"

    restored = pickle.loads(pickle.dumps(generator))

    assert restored.generate_for_aircraft(aircraft).name == "Squadron 002"


def test_old_save_counter_is_migrated() -> None:
    # Saves from before Python 3.14 stored an itertools.count that had
    # already handed out squadrons 1 to 3.
    legacy_count = itertools.count(1)
    for _ in range(3):
        next(legacy_count)
    state: dict[str, Any] = {
        "faction": SimpleNamespace(country="USA"),
        "count": legacy_count,
        "used_nicknames": set(),
    }
    generator = SquadronDefGenerator.__new__(SquadronDefGenerator)
    generator.__setstate__(state)

    assert not hasattr(generator, "count")
    name = generator.generate_for_aircraft(AircraftType.named(AIRCRAFT)).name
    assert name == "Squadron 004"
    pickle.dumps(generator)
