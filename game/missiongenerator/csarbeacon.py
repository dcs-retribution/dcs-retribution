"""Clear-channel selection for downed-pilot ADF beacons.

Survivor beacons are AM transmissions in the ADF band so that any cockpit with
ADF equipment (the AN/ARC-134 kHz receiver family) can home on them. To keep the
beacon audible and unambiguous, a channel is only usable when *no* known
transmission lies within BEACON_SEPARATION_HZ of it. Known transmissions are the
terrain's fixed beacons (NDBs, VORs, TACAN VHF pairings) and every channel the
RadioRegistry has handed out or had reserved (flight radios, ATC, JTAC, tankers,
other survivors).

Selection is deterministic per mission: candidates are walked in ascending
order from the low end of the ADF band, and each assignment is immediately
reserved, so preplaced survivors can never collide with each other or with
missions that add survivors later in generation order.

This module is the single source of truth for the ADF beacon band; the Lua side
(OpsCSAR.lua) receives the chosen frequency per pilot and must not invent one.
"""

from __future__ import annotations

from typing import Iterator, Optional, Set, TYPE_CHECKING

from game.dcs.beacons import Beacons
from game.radio.radios import RadioFrequency, kHz

if TYPE_CHECKING:
    from game import Game

#: Minimum clear space on either side of a known transmission, inclusive: a
#: candidate exactly 10 kHz from an occupied frequency is rejected, one 10,001 Hz
#: away is accepted.
BEACON_SEPARATION_HZ = 10_000

#: Bounds of the ADF beacon band handed to survivors. Matches the kHz ADF
#: receivers DCS helicopters home with (e.g. the UH-1H's 190-1750 kHz ADF) and
#: the 10 kHz channelization of the BC-1206.
BEACON_BAND_MIN_HZ = 190_000
BEACON_BAND_MAX_HZ = 1_750_000

#: No beacon is emitted when nothing is clear. OpsCSAR.lua receives this marker
#: so it can skip beacon creation and refrain from advertising a frequency.
NO_BEACON_FREQUENCY = 0


def candidate_beacon_frequencies() -> Iterator[RadioFrequency]:
    """Yields every ADF-band beacon channel, low to high, at 10 kHz spacing."""
    for hertz in range(BEACON_BAND_MIN_HZ, BEACON_BAND_MAX_HZ + 1, 10_000):
        yield kHz(hertz // 1000)


def blocked_hertz(
    game: Game,
    reserved: Set[RadioFrequency],
) -> Set[int]:
    """Collects the frequencies a survivor beacon must keep clear of, in Hz.

    Includes every fixed beacon cataloged for the selected terrain (all of
    them, both coalitions: an AM beacon that a red ADF receiver can also hear
    must stay clear of red navigation aids too) and every frequency already
    reserved in the mission.
    """
    blocked: Set[int] = set()
    for beacon in Beacons.iter_theater(game.theater):
        if beacon.hertz is not None:
            blocked.add(beacon.hertz)
    for frequency in reserved:
        blocked.add(frequency.hertz)
    return blocked


def is_clear(frequency_hertz: int, blocked_hertz_set: Set[int]) -> bool:
    """True when no blocked transmission is within BEACON_SEPARATION_HZ."""
    for occupied in blocked_hertz_set:
        if abs(frequency_hertz - occupied) <= BEACON_SEPARATION_HZ:
            return False
    return True


def alloc_survivor_beacon_frequency(
    game: Game,
    reserved: Set[RadioFrequency],
) -> Optional[RadioFrequency]:
    """Picks a clear ADF channel for one survivor, or None when none is clear.

    The returned channel is *not* reserved here; the caller reserves it (via
    RadioRegistry.reserve) so later allocations, including dynamically spawned
    survivors added in the same generation pass, see it as occupied.
    """
    blocked = blocked_hertz(game, reserved)
    for candidate in candidate_beacon_frequencies():
        if is_clear(candidate.hertz, blocked):
            return candidate
    return None


def survivor_beacon_frequency_hertz(frequency: Optional[RadioFrequency]) -> int:
    """The numeric frequency OpsCSAR.lua should beacon on, in Hz.

    NO_BEACON_FREQUENCY (0) means "no clear channel": the survivor stays
    recoverable but transmits nothing and no frequency is advertised.
    """
    return frequency.hertz if frequency is not None else NO_BEACON_FREQUENCY
