from __future__ import annotations

from typing import TYPE_CHECKING, Optional
from uuid import UUID

from pydantic import BaseModel

from game.dcs.groundunittype import GroundUnitType
from game.ground_forces.ai_ground_planner import reserve_armor_for
from game.missiongenerator.motorpoolpopulator import (
    motorpools_at,
    select_capped,
)
from game.server.leaflet import LeafletPoint
from game.theater.theatergroundobject import MotorpoolGroundObject, ShipGroundObject

if TYPE_CHECKING:
    from game import Game
    from game.theater import TheaterGroundObject


class AggregateGroundUnitEntry(BaseModel):
    unit_type: str
    display_name: str
    count: int


class TgoJs(BaseModel):
    id: UUID
    name: str
    control_point_name: str
    category: str
    blue: bool
    position: LeafletPoint
    units: list[str]  # TODO: Event stream
    reserve_units: list[str]
    expected_inventory: Optional[list[AggregateGroundUnitEntry]]
    unrendered_reserve: Optional[list[AggregateGroundUnitEntry]]
    in_transit_units: Optional[list[AggregateGroundUnitEntry]]
    inbound_units: Optional[list[AggregateGroundUnitEntry]]
    threat_ranges: list[float]  # TODO: Event stream
    detection_ranges: list[float]  # TODO: Event stream
    dead: bool  # TODO: Event stream
    sidc: str  # TODO: Event stream
    task: Optional[tuple[str, str]]
    mobile: bool
    destination: Optional[LeafletPoint]

    class Config:
        title = "Tgo"

    @staticmethod
    def _aggregate_entries(
        counts: dict[GroundUnitType, int],
    ) -> list[AggregateGroundUnitEntry]:
        return [
            AggregateGroundUnitEntry(
                unit_type=unit_type.variant_id,
                display_name=unit_type.display_name,
                count=count,
            )
            for unit_type, count in sorted(
                counts.items(), key=lambda item: item[0].variant_id
            )
            if count > 0
        ]

    @staticmethod
    def for_tgo(tgo: TheaterGroundObject) -> TgoJs:
        threat_ranges = [group.max_threat_range().meters for group in tgo.groups]
        detection_ranges = [group.max_detection_range().meters for group in tgo.groups]
        if tgo.control_point.captured.is_blue:
            blue = True
        else:
            blue = False
        mobile = isinstance(tgo, ShipGroundObject) and blue
        destination: Optional[LeafletPoint] = None
        if (
            isinstance(tgo, ShipGroundObject)
            and blue
            and tgo.target_position is not None
        ):
            destination = LeafletPoint.from_latlng(tgo.target_position.latlng())
        reserve_units: list[str] = []
        expected_inventory: Optional[list[AggregateGroundUnitEntry]] = None
        unrendered_reserve: Optional[list[AggregateGroundUnitEntry]] = None
        in_transit_units: Optional[list[AggregateGroundUnitEntry]] = None
        inbound_units: Optional[list[AggregateGroundUnitEntry]] = None
        if isinstance(tgo, MotorpoolGroundObject):
            reserve_units = [unit.display_name for unit in tgo.units]
            motorpools = motorpools_at(tgo.control_point)
            if motorpools and motorpools[0] is tgo:
                control_point = tgo.control_point
                if control_point.detailed_ground_inventory_visible:
                    reserve = reserve_armor_for(control_point)
                    settings = control_point.coalition.game.settings
                    selected = (
                        select_capped(reserve, settings.motorpool_spawn_cap)
                        if settings.motorpool_enabled
                        else {}
                    )
                    unrendered_reserve = TgoJs._aggregate_entries(
                        {
                            unit_type: count - selected.get(unit_type, 0)
                            for unit_type, count in reserve.items()
                        }
                    )
                    buckets = control_point.ground_inventory_buckets()
                    expected_inventory = TgoJs._aggregate_entries(
                        buckets.expected_inventory
                    )
                    inbound_units = TgoJs._aggregate_entries(buckets.inbound_units)
                    in_transit_units = TgoJs._aggregate_entries(
                        buckets.in_transit_units
                    )
        return TgoJs(
            id=tgo.id,
            name=tgo.name,
            control_point_name=tgo.control_point.name,
            category=tgo.category,
            blue=blue,
            position=tgo.position.latlng(),
            units=[unit.display_name for unit in tgo.units],
            reserve_units=reserve_units,
            expected_inventory=expected_inventory,
            unrendered_reserve=unrendered_reserve,
            in_transit_units=in_transit_units,
            inbound_units=inbound_units,
            threat_ranges=threat_ranges,
            detection_ranges=detection_ranges,
            dead=tgo.is_dead,
            sidc=str(tgo.sidc()),
            task=(
                (
                    tgo.groups[0].ground_object.task.description,
                    tgo.groups[0].ground_object.task.role.value,
                )
                if tgo.groups and tgo.groups[0].ground_object.task is not None
                else None
            ),
            mobile=mobile,
            destination=destination,
        )

    @staticmethod
    def all_in_game(game: Game) -> list[TgoJs]:
        tgos = []
        for control_point in game.theater.controlpoints:
            for tgo in control_point.connected_objectives:
                if not tgo.is_control_point:
                    tgos.append(TgoJs.for_tgo(tgo))
        return tgos
