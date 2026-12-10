from fastapi import APIRouter, Depends

from game import Game
from game.server import GameContext
from game.theater.player import Player
from .models import NavMeshJs, NavMeshesJs

router: APIRouter = APIRouter(prefix="/navmesh")


@router.get("/", operation_id="get_navmesh", response_model=NavMeshJs)
def get(for_player: Player, game: Game = Depends(GameContext.require)) -> NavMeshJs:
    return NavMeshesJs.for_player_in_game(for_player, game)
