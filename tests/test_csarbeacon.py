"""Clear-channel selection for CSAR survivor ADF beacons (LAP-344).

A survivor beacon is only usable when no known transmission lies within 10 kHz
of it (inclusive). Known transmissions are the terrain's fixed beacon catalog
and every frequency the RadioRegistry has reserved. Regression reference: the
Syria survivor assigned 350 kHz with Beirut BOD on 351 kHz.
"""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Set
from unittest.mock import MagicMock, patch

import pytest
from dcs.task import Modulation
from dcs.terrain import Terrain

from game.dcs.beacons import Beacon, BeaconType
from game.missiongenerator.csarbeacon import (
    BEACON_SEPARATION_HZ,
    NO_BEACON_FREQUENCY,
    alloc_survivor_beacon_frequency,
    candidate_beacon_frequencies,
    is_clear,
    survivor_beacon_frequency_hertz,
)
from game.radio.radios import Hz, kHz, MHz, RadioFrequency

_TERRAIN = MagicMock(spec=Terrain)


def _beacon(hertz: int) -> Beacon:
    return Beacon(
        name="test",
        callsign="TST",
        # Same type as Beirut BOD in the Syria catalog (an airport homer).
        beacon_type=BeaconType.BEACON_TYPE_AIRPORT_HOMER_WITH_MARKER,
        hertz=hertz,
        channel=None,
    )


@contextmanager
def _game_with_beacons(
    hertz_values: list[int],
) -> Iterator[MagicMock]:
    beacons = [_beacon(hertz) for hertz in hertz_values]
    game = MagicMock()
    with patch("game.dcs.beacons.Beacons.iter_theater", return_value=iter(beacons)):
        yield game
    return


@pytest.fixture(autouse=True)
def _real_beacons_catalog() -> Iterator[None]:
    """Beacon catalog lookups happen per terrain name; clear the cache so a
    test that pinned a synthetic terrain cannot leak into the others."""
    from game.dcs.beacons import Beacons

    Beacons._by_terrain.clear()
    yield
    Beacons._by_terrain.clear()


def test_exact_frequency_is_blocked() -> None:
    assert not is_clear(351_000, {351_000})


def test_9999_hz_below_is_blocked_and_10001_hz_below_is_clear() -> None:
    # An occupied channel at 361,000 Hz: 350,999 Hz is 10,001 Hz below it
    # (clear), 351,001 Hz is 9,999 Hz below it (blocked).
    assert is_clear(350_999, {361_000})
    assert not is_clear(351_001, {361_000})


def test_inclusive_boundary_rejects_exactly_10khz() -> None:
    assert not is_clear(341_000, {351_000})
    assert not is_clear(361_000, {351_000})
    assert is_clear(340_999, {351_000})
    assert is_clear(361_001, {351_000})


def test_syria_bod_blocks_the_reported_350khz_assignment() -> None:
    # Beirut BOD is cataloged at 351 kHz. With everything below 350 kHz already
    # taken, the first otherwise-clear candidate is exactly the reported conflict
    # channel; the real Syria catalog must push the assignment past the whole
    # 341-361 kHz window. Without terrain beacons the control run still picks it.
    import os

    # The decisive control: reserve only up to 330 kHz so that with an empty
    # catalog the first clear candidate is exactly the reported-conflict channel
    # (340 kHz would otherwise be within 10 kHz of it). The pass above can only
    # come from terrain data excluding 350 kHz.
    os.chdir(Path(__file__).parent.parent)
    reserved: Set[RadioFrequency] = {
        kHz(candidate // 1000) for candidate in range(190_000, 331_000, 10_000)
    }
    game = MagicMock()
    theater = MagicMock()
    theater.terrain.name = "syria"
    game.theater = theater
    assigned = alloc_survivor_beacon_frequency(game, reserved)
    assert assigned is not None
    assert abs(assigned.hertz - 351_000) > BEACON_SEPARATION_HZ
    with patch("game.dcs.beacons.Beacons._by_terrain", {"syria": {}}):
        control_result = alloc_survivor_beacon_frequency(game, reserved)
    assert control_result is not None
    assert control_result.hertz == 350_000
    assert not is_clear(control_result.hertz, {351_000})


def test_allocation_respects_registry_reservations() -> None:
    with _game_with_beacons([]) as game:
        reserved: Set[RadioFrequency] = {kHz(190)}
        assigned = alloc_survivor_beacon_frequency(game, reserved)
        assert assigned is not None
        assert abs(assigned.hertz - 190_000) > BEACON_SEPARATION_HZ


def test_band_edge_candidate_grid_is_aligned_to_10khz() -> None:
    candidates = [f.hertz for f in candidate_beacon_frequencies()]
    assert candidates[0] == 190_000
    assert candidates[-1] == 1_750_000
    assert all(hertz % 10_000 == 0 for hertz in candidates)
    assert len(candidates) == len(set(candidates))


def test_two_survivors_never_share_or_neighbor_a_channel() -> None:
    with _game_with_beacons([]) as game:
        reserved: Set[RadioFrequency] = set()
        first = alloc_survivor_beacon_frequency(game, reserved)
        assert first is not None
        reserved.add(first)
        second = alloc_survivor_beacon_frequency(game, reserved)
        assert second is not None
        assert abs(first.hertz - second.hertz) > BEACON_SEPARATION_HZ


def test_exhausted_band_returns_none_and_zero_marker() -> None:
    with _game_with_beacons([]) as game:
        # Occupy every candidate at its exact frequency: spacing rejects each one.
        reserved = set(candidate_beacon_frequencies())
        assert alloc_survivor_beacon_frequency(game, reserved) is None
    assert survivor_beacon_frequency_hertz(None) == NO_BEACON_FREQUENCY


def test_one_eligible_channel_left_is_used() -> None:
    with _game_with_beacons([]) as game:
        # Occupy everything except 610-630 kHz. 610 and 630 are themselves
        # within 10 kHz of still-reserved neighbors, so the only channel the
        # allocator can return is 620 kHz — the last eligible one.
        reserved = {
            f
            for f in candidate_beacon_frequencies()
            if f.hertz not in (610_000, 620_000, 630_000)
        }
        assigned = alloc_survivor_beacon_frequency(game, reserved)
        assert assigned is not None
        assert assigned.hertz == 620_000


def test_cross_coalition_survivors_share_one_clear_pool() -> None:
    # Blue and red survivors draw from the same allocator: a red survivor's
    # beacon must stay clear of a blue survivor's, so neither side's ADF can
    # confuse the two. The registry view is coalition-blind by design.
    with _game_with_beacons([]) as game:
        reserved: Set[RadioFrequency] = set()
        blue = alloc_survivor_beacon_frequency(game, reserved)
        assert blue is not None
        reserved.add(blue)
        red = alloc_survivor_beacon_frequency(game, reserved)
        assert red is not None
        assert abs(blue.hertz - red.hertz) > BEACON_SEPARATION_HZ


def test_assignment_below_a_reserved_uhf_channel() -> None:
    # A UHF flight radio at 225.000 MHz is far outside the ADF band, but the
    # arithmetic must still hold in integer Hz.
    with _game_with_beacons([]) as game:
        assigned = alloc_survivor_beacon_frequency(game, {MHz(225)})
        assert assigned is not None
        assert abs(assigned.hertz - 225_000_000) > BEACON_SEPARATION_HZ


def test_zero_marker_is_not_a_valid_transmission() -> None:
    assert is_clear(NO_BEACON_FREQUENCY, set()) is True
    # OpsCSAR.lua treats 0 as "no beacon"; the allocator must never emit 0 as a
    # real assignment because the candidate grid starts at 190 kHz.
    assert NO_BEACON_FREQUENCY not in {f.hertz for f in candidate_beacon_frequencies()}


def test_hz_level_spacing_near_1khz_offset_channel() -> None:
    # A 1 kHz-offset occupied channel (not on the grid) still blocks the
    # candidates within 10 kHz of it on either side.
    occupied = 600_001
    assert not is_clear(600_000, {occupied})
    assert not is_clear(610_000, {occupied})
    assert is_clear(620_000, {occupied})


def test_modulation_defaults_to_am() -> None:
    with _game_with_beacons([]) as game:
        assigned = alloc_survivor_beacon_frequency(game, set())
        assert assigned is not None
        assert assigned.modulation == Modulation.AM
