from uuid import UUID

from dcs.mapping import LatLng
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from game import Game
from game.ato.flighttype import FlightType
from game.server.controlpoints.models import ControlPointJs
from game.server.tgos.models import TgoJs
from game.theater import Player
from game.theater.searcharea import SEARCH_AREA_SIZES, manual_search_area
from ..dependencies import GameContext, QtCallbacks, QtContext

router: APIRouter = APIRouter(prefix="/qt")


class NewSearchAreaPackage(BaseModel):
    """Request to open the package dialog for a player-placed search area."""

    role: str
    lat: float
    lng: float


@router.post(
    "/create-package/search-area",
    operation_id="open_new_search_area_package_dialog",
    status_code=status.HTTP_200_OK,
)
def new_search_area_package(
    spec: NewSearchAreaPackage,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    try:
        role = FlightType.from_name(spec.role)
    except KeyError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown mission type {spec.role}. Use Recon or KICAS.",
        ) from None
    if role not in SEARCH_AREA_SIZES:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{role.value} packages are not planned against search areas.",
        )
    area = manual_search_area(
        game.theater,
        LatLng(spec.lat, spec.lng),
        role,
        game.coalition_for(Player.BLUE),
    )
    if area is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "The selected center cannot be represented on this terrain. "
                "Pick a point inside the map bounds."
            ),
        )
    qt.create_new_package(area)


@router.post(
    "/create-package/front-line/{front_line_id}",
    operation_id="open_new_front_line_package_dialog",
    status_code=status.HTTP_200_OK,
)
def new_front_line_package(
    front_line_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    qt.create_new_package(game.db.front_lines.get(front_line_id))


@router.post(
    "/create-package/tgo/{tgo_id}",
    operation_id="open_new_tgo_package_dialog",
    status_code=status.HTTP_200_OK,
)
def new_tgo_package(
    tgo_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    tgo = game.db.tgos.get(tgo_id)
    if TgoJs.for_tgo_in_game(tgo, game) is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail=f"Game has no TGO with ID {tgo_id}",
        )
    qt.create_new_package(tgo)


@router.post(
    "/info/tgo/{tgo_id}",
    operation_id="open_tgo_info_dialog",
    status_code=status.HTTP_200_OK,
)
def show_tgo_info(
    tgo_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    tgo = game.db.tgos.get(tgo_id)
    if TgoJs.for_tgo_in_game(tgo, game) is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail=f"Game has no TGO with ID {tgo_id}",
        )
    qt.show_tgo_info(tgo)


@router.post(
    "/create-package/control-point/{cp_id}",
    operation_id="open_new_control_point_package_dialog",
    status_code=status.HTTP_200_OK,
)
def new_cp_package(
    cp_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    cp = game.theater.find_control_point_by_id(cp_id)
    if cp is None or ControlPointJs.for_control_point_in_game(cp, game) is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail=f"Game has no control point with ID {cp_id}",
        )
    qt.create_new_package(cp)


@router.post(
    "/select-flight/{flight_id}",
    operation_id="select_flight",
    status_code=status.HTTP_200_OK,
)
def select_flight(
    flight_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    flight = game.db.flights.get(flight_id)
    if flight is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail=f"Game has no flight with ID {flight_id}",
        )
    qt.select_flight(flight)


@router.post(
    "/info/control-point/{cp_id}",
    operation_id="open_control_point_info_dialog",
    status_code=status.HTTP_200_OK,
)
def show_control_point_info(
    cp_id: UUID,
    game: Game = Depends(GameContext.require),
    qt: QtCallbacks = Depends(QtContext.get),
) -> None:
    cp = game.theater.find_control_point_by_id(cp_id)
    if cp is None or ControlPointJs.for_control_point_in_game(cp, game) is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail=f"Game has no control point with ID {cp_id}",
        )
    qt.show_control_point_info(cp)
