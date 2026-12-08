from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from game.missiongenerator.collateralmetadata import CollateralMetadataGenerator
from game.theater.player import Player
from game.unitmap import UnitMap


def test_metadata_uses_exact_flight_names_and_mapped_scenery_ownership() -> None:
    unit_map = UnitMap()
    aircraft: dict[str, Any] = {
        "KICAS exact #1": SimpleNamespace(
            flight=SimpleNamespace(
                flight_type=SimpleNamespace(value="KICAS"), group_id=17
            )
        )
    }
    unit_map.aircraft = aircraft

    def scenery_mapping(name: str, owner: Player) -> Any:
        return SimpleNamespace(
            ground_unit=SimpleNamespace(
                ground_object=SimpleNamespace(
                    control_point=SimpleNamespace(captured=owner)
                )
            )
        )

    unit_map.theater_objects["Neutral theater building"] = cast(
        Any,
        SimpleNamespace(
            theater_unit=SimpleNamespace(
                ground_object=SimpleNamespace(
                    control_point=SimpleNamespace(captured=Player.NEUTRAL)
                )
            )
        ),
    )
    unit_map.scenery_objects = {
        "Neutral asset": scenery_mapping("Neutral asset", Player.NEUTRAL),
        "Enemy selected scenery": scenery_mapping("Enemy selected scenery", Player.RED),
        "Friendly selected scenery": scenery_mapping(
            "Friendly selected scenery", Player.BLUE
        ),
    }
    metadata = CollateralMetadataGenerator(unit_map).generate()

    assert metadata.flight_role_by_unit == {"KICAS exact #1": "KICAS"}
    assert metadata.group_id_by_unit == {"KICAS exact #1": "17"}
    assert metadata.neutral_asset_names == (
        "Neutral asset",
        "Neutral theater building",
    )
    assert metadata.opposing_scenery_names == ("Enemy selected scenery",)
