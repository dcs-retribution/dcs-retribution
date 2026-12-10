from unittest.mock import MagicMock

import pytest

from game.ato import FlightType
from game.ato.package import Package
from game.commander import packagebuilder
from game.commander.packagebuilder import PackageBuilder, reserve_client_slot
from game.settings import AutoAtoBehavior
from game.theater.player import Player


def _pilot(is_player: bool) -> MagicMock:
    pilot = MagicMock()
    pilot.player = is_player
    return pilot


def _squadron(
    pilots: list[MagicMock],
    behavior: AutoAtoBehavior = AutoAtoBehavior.Default,
    player: Player = Player.BLUE,
) -> MagicMock:
    squadron = MagicMock()
    squadron.player = player
    squadron.settings.auto_ato_behavior = behavior
    squadron.available_pilots = list(pilots)
    return squadron


def _flight(squadron: MagicMock) -> MagicMock:
    flight = MagicMock()
    flight.squadron = squadron
    return flight


def test_plan_flight_returns_inventory_when_player_slot_cannot_be_reserved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    flight = MagicMock()
    squadron = MagicMock()
    squadron.location.required_aircraft_start_type = None
    air_wing = MagicMock()
    air_wing.best_squadron_for.return_value = squadron
    builder = PackageBuilder.__new__(PackageBuilder)
    builder.package = MagicMock()
    builder.package.target = MagicMock()
    builder.package.primary_flight = None
    builder.air_wing = air_wing
    builder.start_type = MagicMock()
    builder.is_player = True
    builder.closest_airfields = MagicMock()
    builder.laser_code_registry = MagicMock()
    monkeypatch.setattr(packagebuilder, "Flight", MagicMock(return_value=flight))
    monkeypatch.setattr(packagebuilder, "reserve_client_slot", lambda _flight: False)
    monkeypatch.setattr(builder, "find_divert_field", MagicMock(return_value=None))

    plan = MagicMock(task=FlightType.RECON, num_aircraft=2, preferred_type=None)
    result = builder.plan_flight(plan, ignore_range=False)

    assert result is False
    flight.return_pilots_and_aircraft.assert_called_once_with()
    builder.package.remove_flight.assert_not_called()


def test_reserve_assigns_available_player_pilot() -> None:
    player_pilot = _pilot(is_player=True)
    squadron = _squadron([_pilot(is_player=False), player_pilot])
    flight = _flight(squadron)
    assert reserve_client_slot(flight) is True
    flight.set_pilot.assert_called_once_with(0, player_pilot)


def test_reserve_fails_without_available_player_pilot() -> None:
    squadron = _squadron([_pilot(is_player=False), _pilot(is_player=False)])
    flight = _flight(squadron)
    assert reserve_client_slot(flight) is False
    flight.set_pilot.assert_not_called()


def test_reserve_never_steals_assigned_pilots() -> None:
    # Pilots already assigned to other flights are not in the available pool,
    # so an empty pool means the reservation fails rather than taking an
    # assigned pilot back.
    squadron = _squadron([])
    flight = _flight(squadron)
    assert reserve_client_slot(flight) is False
    flight.set_pilot.assert_not_called()


def test_reserve_blocked_when_auto_ato_never() -> None:
    player_pilot = _pilot(is_player=True)
    squadron = _squadron(
        [player_pilot], behavior=AutoAtoBehavior.Never, player=Player.BLUE
    )
    flight = _flight(squadron)
    assert reserve_client_slot(flight) is False
    flight.set_pilot.assert_not_called()


def test_reserve_ignores_auto_ato_never_for_red() -> None:
    player_pilot = _pilot(is_player=True)
    squadron = _squadron(
        [player_pilot], behavior=AutoAtoBehavior.Never, player=Player.RED
    )
    flight = _flight(squadron)
    assert reserve_client_slot(flight) is True
    flight.set_pilot.assert_called_once_with(0, player_pilot)


def _package_with_flight(flight_type: FlightType, client_count: int) -> Package:
    package = Package(MagicMock(), MagicMock())
    flight = MagicMock()
    flight.flight_type = flight_type
    flight.client_count = client_count
    package.flights.append(flight)
    return package


def test_validate_client_slots_accepts_player_flight() -> None:
    package = _package_with_flight(FlightType.RECON, client_count=1)
    package.validate_client_slots()


def test_validate_client_slots_rejects_flight_without_player() -> None:
    package = _package_with_flight(FlightType.KICAS, client_count=0)
    with pytest.raises(ValueError, match="player slot"):
        package.validate_client_slots()


def test_validate_client_slots_ignores_ai_only_tasks() -> None:
    package = _package_with_flight(FlightType.CAS, client_count=0)
    package.validate_client_slots()
