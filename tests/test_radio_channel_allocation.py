"""Radio preset channel allocation tests for the shared Overlord frequency.

The common allocator must give the Recon/KICAS Overlord frequency a preset
channel after every required preset (departure ATC, AWACS, JTAC, package and
arrival frequencies), so a nearly-full radio drops Overlord (and tankers)
before it drops a required preset. Aircraft with customized squadron presets,
without preset support, or whose inter-flight radio cannot tune the frequency
(wrong band or modulation) never receive an automatic Overlord channel, and an
untunable frequency consumes no slot so later optional assignments keep theirs;
the frequency stays available for manual tuning from the briefing and kneeboard.
"""

from types import SimpleNamespace
from typing import Any, cast

from dcs.task import Modulation

from game.missiongenerator.aircraft.flightdata import FlightData
from game.missiongenerator.missiondata import MissionData
from game.radio.channels import CommonRadioChannelAllocator, NoOpChannelAllocator
from game.radio.radios import MHz, get_radio


class _Frequency:
    """Identity-comparable stand-in for a RadioFrequency.

    Carries hertz and modulation so the allocator's tunability gate can
    evaluate it like a real frequency.
    """

    def __init__(
        self, name: str, hertz: int = 0, modulation: Modulation = Modulation.AM
    ) -> None:
        self.name = name
        self.hertz = hertz
        self.modulation = modulation

    def __repr__(self) -> str:
        return self.name


# UHF AM, like the frequencies RadioRegistry.alloc_uhf hands out.
OVERLORD = _Frequency("Overlord", MHz(250).hertz, Modulation.AM)
AWACS = _Frequency("AWACS", MHz(260).hertz)
JTAC = _Frequency("JTAC", MHz(30).hertz, Modulation.FM)
TANKER = _Frequency("Tanker", MHz(270).hertz)

ARC_164_LIKE_AIRCRAFT = SimpleNamespace(inter_flight_radio=get_radio("AN/ARC-164"))
ARC_186_FM_AIRCRAFT = SimpleNamespace(inter_flight_radio=get_radio("AN/ARC-186(V) FM"))
NO_INTER_FLIGHT_RADIO_AIRCRAFT = SimpleNamespace(inter_flight_radio=None)


def make_flight(
    num_channels: int = 20,
    radio_presets: Any = None,
    aircraft_type: Any = ARC_164_LIKE_AIRCRAFT,
) -> Any:
    assigned: list[tuple[int, int, Any]] = []

    def assign_channel(radio_id: int, channel_id: int, frequency: Any) -> None:
        assigned.append((radio_id, channel_id, frequency))

    flight = cast(
        FlightData,
        SimpleNamespace(
            client_units=[SimpleNamespace(is_human=lambda: True)],
            squadron=SimpleNamespace(radio_presets=radio_presets),
            aircraft_type=aircraft_type,
            intra_flight_channel=_Frequency("intra-flight"),
            departure=SimpleNamespace(atc=_Frequency("departure ATC")),
            arrival=SimpleNamespace(atc=None),
            divert=None,
            package=SimpleNamespace(frequency=None),
            num_radio_channels=lambda radio_id: num_channels,
            assign_channel=assign_channel,
        ),
    )
    return flight, assigned


def make_mission_data(**overrides: Any) -> Any:
    values: dict[str, Any] = {
        "awacs": [],
        "jtacs": [],
        "tankers": [],
        "recon_kicas_frequency": None,
    }
    values.update(overrides)
    return cast(MissionData, SimpleNamespace(**values))


def test_overlord_preset_follows_required_presets() -> None:
    allocator = CommonRadioChannelAllocator(
        inter_flight_radio_index=2, intra_flight_radio_index=1
    )
    flight, assigned = make_flight()
    mission_data = make_mission_data(
        awacs=[SimpleNamespace(freq=AWACS)],
        jtacs=[SimpleNamespace(freq=JTAC)],
        tankers=[SimpleNamespace(freq=TANKER)],
        recon_kicas_frequency=OVERLORD,
    )
    allocator.assign_channels_for_flight(flight, mission_data)

    # Radio 1 channel 1: intra-flight. Radio 2: departure ATC, AWACS and JTAC
    # first, then the shared Overlord frequency ahead of nice-to-have tankers.
    assert (1, 1, flight.intra_flight_channel) in assigned
    assert (2, 1, flight.departure.atc) in assigned
    assert (2, 2, AWACS) in assigned
    assert (2, 3, JTAC) in assigned
    assert (2, 4, OVERLORD) in assigned
    assert (2, 5, TANKER) in assigned


def test_nearly_full_radio_drops_overlord_not_required_presets() -> None:
    allocator = CommonRadioChannelAllocator(
        inter_flight_radio_index=2, intra_flight_radio_index=1
    )
    # Three inter-flight channels fit exactly the required presets; Overlord
    # and the tankers are dropped instead of displacing any of them.
    flight, assigned = make_flight(num_channels=3)
    mission_data = make_mission_data(
        awacs=[SimpleNamespace(freq=AWACS)],
        jtacs=[SimpleNamespace(freq=JTAC)],
        tankers=[SimpleNamespace(freq=TANKER)],
        recon_kicas_frequency=OVERLORD,
    )
    allocator.assign_channels_for_flight(flight, mission_data)

    assigned_frequencies = [frequency for _, _, frequency in assigned]
    assert flight.departure.atc in assigned_frequencies
    assert AWACS in assigned_frequencies
    assert JTAC in assigned_frequencies
    assert OVERLORD not in assigned_frequencies
    assert TANKER not in assigned_frequencies


def test_customized_squadron_presets_never_get_overlord() -> None:
    allocator = CommonRadioChannelAllocator(
        inter_flight_radio_index=2, intra_flight_radio_index=1
    )
    preset_frequency = _Frequency("squadron preset")
    flight, assigned = make_flight(radio_presets={"inter_flight": [preset_frequency]})
    mission_data = make_mission_data(recon_kicas_frequency=OVERLORD)
    allocator.assign_channels_for_flight(flight, mission_data)

    # The customized preset path assigns exactly the squadron's own presets;
    # the shared Overlord frequency is not displaced onto another channel.
    assert assigned == [(2, 1, preset_frequency)]


def test_noop_allocator_assigns_nothing() -> None:
    flight, assigned = make_flight()
    NoOpChannelAllocator().assign_channels_for_flight(
        flight, make_mission_data(recon_kicas_frequency=OVERLORD)
    )
    assert assigned == []


def test_fm_only_inter_flight_radio_skips_overlord_and_keeps_later_slots() -> None:
    allocator = CommonRadioChannelAllocator(
        inter_flight_radio_index=2, intra_flight_radio_index=1
    )
    divert_atc = _Frequency("divert ATC")
    # Like the CH-47F: the inter-flight radio is an AN/ARC-186(V) FM
    # (30-88 MHz FM), which can never tune the UHF AM Overlord frequency.
    flight, assigned = make_flight(aircraft_type=ARC_186_FM_AIRCRAFT)
    flight.divert = SimpleNamespace(atc=divert_atc)
    mission_data = make_mission_data(
        awacs=[SimpleNamespace(freq=AWACS)],
        jtacs=[SimpleNamespace(freq=JTAC)],
        tankers=[SimpleNamespace(freq=TANKER)],
        recon_kicas_frequency=OVERLORD,
    )
    allocator.assign_channels_for_flight(flight, mission_data)

    assigned_frequencies = [frequency for _, _, frequency in assigned]
    assert OVERLORD not in assigned_frequencies
    # The unspent Overlord slot stays available for the optional assignments.
    assert (2, 4, TANKER) in assigned
    assert (2, 5, divert_atc) in assigned


def test_missing_inter_flight_radio_gets_no_overlord() -> None:
    allocator = CommonRadioChannelAllocator(
        inter_flight_radio_index=2, intra_flight_radio_index=1
    )
    flight, assigned = make_flight(aircraft_type=NO_INTER_FLIGHT_RADIO_AIRCRAFT)
    mission_data = make_mission_data(
        tankers=[SimpleNamespace(freq=TANKER)],
        recon_kicas_frequency=OVERLORD,
    )
    allocator.assign_channels_for_flight(flight, mission_data)

    assigned_frequencies = [frequency for _, _, frequency in assigned]
    assert OVERLORD not in assigned_frequencies
    # Skipping Overlord does not advance the channel allocator, so the tanker
    # takes the slot right after the departure ATC.
    assert (2, 2, TANKER) in assigned
