from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel

from game import fog
from game.server.leaflet import LeafletPoint, LeafletPoly, ShapelyUtil
from game.sim.combat import FrozenCombat
from game.sim.combat.aircombat import AirCombat
from game.sim.combat.atip import AtIp
from game.sim.combat.defendingsam import DefendingSam
from game.theater import ConflictTheater

if TYPE_CHECKING:
    from game import Game


class FrozenCombatJs(BaseModel):
    id: UUID
    flight_position: LeafletPoint | None
    target_positions: list[LeafletPoint] | None
    footprint: list[LeafletPoly] | None

    class Config:
        title = "FrozenCombat"

    @staticmethod
    def for_combat(combat: FrozenCombat, theater: ConflictTheater) -> FrozenCombatJs:
        if isinstance(combat, AirCombat):
            return FrozenCombatJs(
                id=combat.id,
                flight_position=None,
                target_positions=None,
                footprint=ShapelyUtil.polys_to_leaflet(combat.footprint, theater),
            )
        if isinstance(combat, AtIp):
            return FrozenCombatJs(
                id=combat.id,
                flight_position=combat.flight.position().latlng(),
                target_positions=[combat.flight.package.target.position.latlng()],
                footprint=None,
            )
        if isinstance(combat, DefendingSam):
            return FrozenCombatJs(
                id=combat.id,
                flight_position=combat.flight.position().latlng(),
                target_positions=[sam.position.latlng() for sam in combat.air_defenses],
                footprint=None,
            )
        raise NotImplementedError(f"Unhandled FrozenCombat type: {combat.__class__}")

    @staticmethod
    def for_combat_in_game(
        combat: FrozenCombat, theater: ConflictTheater, game: Game | None
    ) -> FrozenCombatJs:
        """Player-facing combat serialization.

        A combat being visible is honest (the player's flight is engaged), but
        with campaign fog enabled the enemy positions in it serialize only for
        known locations, so an unknown site is not revealed by its defenders.
        """
        combat_js = FrozenCombatJs.for_combat(combat, theater)
        if game is None or not fog.fog_enabled(game):
            return combat_js
        if combat_js.target_positions is None:
            return combat_js
        if isinstance(combat, AtIp):
            target = combat.flight.package.target
            if not fog.mission_target_known(game, target):
                combat_js.target_positions = []
            else:
                site_id = fog.mission_target_site_id(target)
                site_intel = (
                    game.intel.known_site(site_id) if site_id is not None else None
                )
                if site_intel is not None:
                    combat_js.target_positions = [
                        LeafletPoint.from_latlng(
                            fog.snapshot_position(game, site_intel.position)
                        )
                    ]
            return combat_js
        if isinstance(combat, DefendingSam):
            known_positions = []
            for sam in combat.air_defenses:
                site_intel = game.intel.known_site(sam.id)
                if site_intel is not None:
                    known_positions.append(
                        LeafletPoint.from_latlng(
                            fog.snapshot_position(game, site_intel.position)
                        )
                    )
            combat_js.target_positions = known_positions
        return combat_js
