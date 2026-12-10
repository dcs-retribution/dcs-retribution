"""Explicit identity metadata used to classify protected collateral assets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from game.theater import Player

if TYPE_CHECKING:
    from game.missiongenerator.luagenerator import LuaItem
    from game.unitmap import UnitMap


@dataclass(frozen=True)
class CollateralMetadata:
    flight_role_by_unit: dict[str, str]
    group_id_by_unit: dict[str, str]
    neutral_asset_names: tuple[str, ...]
    opposing_scenery_names: tuple[str, ...]


class CollateralMetadataGenerator:
    """Build exact runtime-name maps; never infer ownership by location."""

    def __init__(self, unit_map: UnitMap) -> None:
        self.unit_map = unit_map
        self.metadata: CollateralMetadata | None = None

    def generate(self) -> CollateralMetadata:
        roles: dict[str, str] = {}
        group_ids: dict[str, str] = {}
        for name, mapped in self.unit_map.aircraft.items():
            flight = mapped.flight
            if flight.flight_type.value == "KICAS":
                roles[name] = "KICAS"
                group_ids[name] = str(flight.group_id)

        neutral_assets: set[str] = set()
        opposing_scenery: set[str] = set()
        for unit_name, theater_mapping in self.unit_map.theater_objects.items():
            owner = theater_mapping.theater_unit.ground_object
            if owner.control_point.captured.is_neutral:
                neutral_assets.add(unit_name)
        for scenery_name, scenery_mapping in self.unit_map.scenery_objects.items():
            owner = scenery_mapping.ground_unit.ground_object
            if owner.control_point.captured.is_neutral:
                neutral_assets.add(scenery_name)
            elif owner.control_point.captured == Player.RED:
                opposing_scenery.add(scenery_name)

        self.metadata = CollateralMetadata(
            roles,
            group_ids,
            tuple(sorted(neutral_assets)),
            tuple(sorted(opposing_scenery)),
        )
        return self.metadata

    def add_to(self, lua_data: LuaItem) -> None:
        metadata = self.metadata or self.generate()
        root = lua_data.add_item("Collateral")
        roles = root.add_item("flightRoleByUnit")
        for name, role in sorted(metadata.flight_role_by_unit.items()):
            item = roles.add_item()
            item.add_key_value("name", name)
            item.add_key_value("role", role)
            item.add_key_value("groupId", metadata.group_id_by_unit[name])
        for key, names in (
            ("neutralAssets", metadata.neutral_asset_names),
            ("opposingScenery", metadata.opposing_scenery_names),
        ):
            entries = root.add_item(key)
            for name in names:
                entries.add_item().set_value(name)
