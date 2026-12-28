from __future__ import annotations

import pickle
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock, patch

import pytest
from dcs.mapping import Point
from dcs.terrain import Caucasus, Terrain
from dcs.vehicles import Armor

from game import persistency
from game.db.gamedb import GameDb
from game.dcs.groundunittype import GroundUnitType
from game.migrator import Migrator
from game.theater.controlpoint import ControlPointType
from game.theater.presetlocation import PresetLocation
from game.theater.theatergroundobject import MotorpoolGroundObject
from game.utils import Heading


class _IdAllocator:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> int:
        self.calls += 1
        return self.calls


class _MigrationControlPoint:
    def __init__(self, name: str, position: Point, armor: dict[object, int]) -> None:
        self.name = name
        self.cptype = ControlPointType.AIRBASE
        self.position = position
        self.connected_objectives: list[object] = []
        self.preset_locations = SimpleNamespace(motorpools=[])
        self.captured = object()
        self.connected_points: list[object] = []
        self.base = SimpleNamespace(armor=armor, total_armor=sum(armor.values()))

    @property
    def ground_objects(self) -> list[object]:
        return list(self.connected_objectives)


def _loc() -> PresetLocation:
    return PresetLocation(
        "G", Point(0.0, 0.0, MagicMock(spec=Terrain)), Heading.from_degrees(0)
    )


def _migrator_with(cp: object, enabled: bool = True) -> Migrator:
    game = SimpleNamespace(
        theater=SimpleNamespace(controlpoints=[cp]),
        settings=SimpleNamespace(motorpool_enabled=enabled),
        db=GameDb(),
    )
    m = Migrator.__new__(Migrator)
    m.game = game  # type: ignore[assignment]
    return m


def test_injects_tgo_for_authored_cp_without_one() -> None:
    cp = MagicMock()
    cp.name = "CP"
    cp.preset_locations = SimpleNamespace(motorpools=[_loc()])
    cp.connected_objectives = []
    cp.ground_objects = []
    m = _migrator_with(cp)
    m._ensure_motorpool_tgos()
    assert any(isinstance(o, MotorpoolGroundObject) for o in cp.connected_objectives)


def test_no_injection_without_authored_locations() -> None:
    cp = MagicMock()
    cp.preset_locations = SimpleNamespace(motorpools=[])
    cp.connected_objectives = []
    cp.ground_objects = []
    m = _migrator_with(cp)
    m._ensure_motorpool_tgos()
    assert cp.connected_objectives == []


def test_no_double_injection_when_tgo_exists() -> None:
    cp = MagicMock()
    cp.name = "CP"
    cp.preset_locations = SimpleNamespace(motorpools=[_loc()])
    existing = MotorpoolGroundObject("CP Motorpool 0", _loc(), cp, None)
    cp.connected_objectives = [existing]
    cp.ground_objects = [existing]
    m = _migrator_with(cp)
    m._ensure_motorpool_tgos()
    pools = [o for o in cp.connected_objectives if isinstance(o, MotorpoolGroundObject)]
    assert len(pools) == 1


def test_migrate_game_reconciles_motorpools_after_all_migrations() -> None:
    events: list[str] = []
    game = SimpleNamespace(settings=SimpleNamespace())
    migrator = Migrator.__new__(Migrator)
    migrator.game = game  # type: ignore[assignment]
    method_names = [
        "_update_doctrine",
        "_update_control_points",
        "_update_packagewaypoints",
        "_update_package_attributes",
        "_update_factions",
        "_update_flights",
        "_update_squadrons",
        "_update_transfers",
        "_release_untasked_flights",
        "_update_weather",
        "_update_tgos",
        "_ensure_motorpool_tgos",
        "_reload_terrain",
        "_update_theater",
        "_update_campaign_name",
    ]
    for method_name in method_names:
        setattr(
            migrator,
            method_name,
            MagicMock(side_effect=lambda n=method_name: events.append(n)),
        )

    with patch(
        "game.missiongenerator.motorpoolpopulator.MotorpoolPopulator"
    ) as populator:
        populator.return_value.populate.side_effect = lambda: events.append("populate")
        migrator._migrate_game()

    populator.assert_called_once_with(game)
    populator.return_value.populate.assert_called_once_with()
    assert events[-1] == "populate"
    assert events.index("populate") > events.index("_ensure_motorpool_tgos")
    assert events.index("populate") > events.index("_update_theater")


def test_injected_motorpools_are_registered() -> None:
    cp = MagicMock()
    cp.name = "CP"
    cp.preset_locations = SimpleNamespace(motorpools=[_loc()])
    cp.connected_objectives = []
    cp.ground_objects = []
    m = _migrator_with(cp)
    m._ensure_motorpool_tgos()
    (tgo,) = cp.connected_objectives
    assert m.game.db.tgos.get(tgo.id) is tgo


@pytest.mark.parametrize("enabled", [True, False])
def test_unregistered_saved_motorpools_are_registered(enabled: bool) -> None:
    cp = MagicMock()
    cp.preset_locations = SimpleNamespace(motorpools=[_loc()])
    saved = MotorpoolGroundObject("Saved", _loc(), cp, None)
    registered = MotorpoolGroundObject("Registered", _loc(), cp, None)
    cp.connected_objectives = [saved, registered]
    cp.ground_objects = [saved, registered]
    m = _migrator_with(cp, enabled=enabled)
    m.game.db.tgos.add(registered.id, registered)
    m._ensure_motorpool_tgos()
    assert cp.connected_objectives == [saved, registered]
    assert m.game.db.tgos.get(saved.id) is saved
    assert m.game.db.tgos.get(registered.id) is registered


def _motorpools_in(game: Any) -> list[MotorpoolGroundObject]:
    return [
        tgo
        for control_point in game.theater.controlpoints
        for tgo in control_point.connected_objectives
        if isinstance(tgo, MotorpoolGroundObject)
    ]


def _unit_ids(motorpools: list[MotorpoolGroundObject]) -> list[int]:
    return sorted(
        unit.id for tgo in motorpools for group in tgo.groups for unit in group.units
    )


def test_loaded_migration_keeps_owners_and_projects_their_reserve(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # An old save whose motorpool is owned by a rear base even though a FARP is
    # nearer. Old saves are left alone: the owner does not change on load.
    abrams = next(GroundUnitType.for_dcs_type(Armor.M_1_Abrams))
    owner = _MigrationControlPoint(
        "Rear Base", Point(5000.0, 0.0, Caucasus()), {abrams: 7}
    )
    farp = _MigrationControlPoint(
        "Frontline FARP", Point(0.0, 0.0, Caucasus()), {abrams: 3}
    )
    farp.cptype = ControlPointType.FARP
    owner.preset_locations.motorpools = [
        PresetLocation(
            "Garage A", Point(0.0, 0.0, Caucasus()), Heading.from_degrees(0)
        ),
    ]
    tgo = MotorpoolGroundObject(
        "Motorpool A", owner.preset_locations.motorpools[0], cast(Any, owner), None
    )
    owner.connected_objectives.append(tgo)
    game = SimpleNamespace(
        theater=SimpleNamespace(controlpoints=[owner, farp]),
        settings=SimpleNamespace(motorpool_enabled=True, motorpool_spawn_cap=10),
        db=GameDb(),
        next_group_id=_IdAllocator(),
        next_unit_id=_IdAllocator(),
    )
    save_path = tmp_path / "campaign.retribution"
    with save_path.open("wb") as save_file:
        pickle.dump(game, save_file)

    # setup() writes module globals; restore them after the test.
    for name in (
        "_dcs_saved_game_folder",
        "_prefer_liberation_payloads",
        "_server_port",
    ):
        monkeypatch.setattr(persistency, name, getattr(persistency, name))
    persistency.setup(str(tmp_path), False, 0)
    loaded = persistency.load_game(str(save_path))
    assert loaded is not None

    migrator = Migrator.__new__(Migrator)
    migrator.game = loaded
    for method_name in (
        "_update_doctrine",
        "_update_control_points",
        "_update_packagewaypoints",
        "_update_package_attributes",
        "_update_factions",
        "_update_flights",
        "_update_squadrons",
        "_update_transfers",
        "_release_untasked_flights",
        "_update_weather",
        "_update_tgos",
        "_reload_terrain",
        "_update_theater",
        "_update_campaign_name",
    ):
        setattr(migrator, method_name, MagicMock())
    migrator._migrate_game()

    loaded_owner, loaded_farp = loaded.theater.controlpoints
    motorpools = _motorpools_in(loaded)
    assert len(motorpools) == 1
    assert motorpools[0].control_point is loaded_owner
    assert loaded_farp.connected_objectives == []
    # The projection follows the saved owner's reserve (7), not the FARP's (3).
    unit_ids = _unit_ids(motorpools)
    assert len(unit_ids) == 7

    # Migrating again changes nothing and keeps the cache.
    migrator._migrate_game()
    assert _motorpools_in(loaded) == motorpools
    assert _unit_ids(motorpools) == unit_ids

    # The reconciled cache persists across a save round trip.
    migrated_save = tmp_path / "migrated.retribution"
    with migrated_save.open("wb") as save_file:
        pickle.dump(loaded, save_file)
    reloaded = persistency.load_game(str(migrated_save))
    assert reloaded is not None
    reloaded_motorpools = _motorpools_in(reloaded)
    assert reloaded_motorpools[0].control_point is reloaded.theater.controlpoints[0]
    assert _unit_ids(reloaded_motorpools) == unit_ids
