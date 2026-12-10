from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel

from game import fog
from game.server.leaflet import LeafletPoly, ShapelyUtil
from game.theater import Player

if TYPE_CHECKING:
    from game import Game
    from game.navmesh import NavMesh


class NavMeshPolyJs(BaseModel):
    poly: LeafletPoly
    threatened: bool

    class Config:
        title = "NavMeshPoly"


class NavMeshJs(BaseModel):
    polys: list[NavMeshPolyJs]

    class Config:
        title = "NavMesh"

    @staticmethod
    def from_navmesh(navmesh: NavMesh, game: Game) -> NavMeshJs:
        return NavMeshJs(
            polys=[
                NavMeshPolyJs(
                    poly=ShapelyUtil.poly_to_leaflet(p.poly, game.theater),
                    threatened=p.threatened,
                )
                for p in navmesh.polys
            ]
        )


class NavMeshesJs(BaseModel):
    blue: NavMeshJs
    red: NavMeshJs

    class Config:
        title = "NavMeshes"

    @staticmethod
    def for_player_in_game(player: Player, game: Game) -> NavMeshJs:
        """Serialize a route mesh for the player-facing map overlay."""
        if fog.fog_enabled(game):
            return NavMeshJs(polys=[])
        return NavMeshJs.from_navmesh(game.coalition_for(player).nav_mesh, game)

    @staticmethod
    def from_game(game: Game) -> NavMeshesJs:
        return NavMeshesJs(
            blue=NavMeshesJs.for_player_in_game(Player.BLUE, game),
            red=NavMeshesJs.for_player_in_game(Player.RED, game),
        )
