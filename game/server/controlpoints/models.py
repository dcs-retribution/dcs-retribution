from __future__ import annotations

from typing import TYPE_CHECKING, Optional
from uuid import UUID

from pydantic import BaseModel

from game import fog
from game.intel import SiteIntel
from game.server.leaflet import LeafletPoint

if TYPE_CHECKING:
    from game import Game
    from game.theater import ControlPoint


class ControlPointJs(BaseModel):
    id: UUID
    name: str
    blue: bool
    position: LeafletPoint
    mobile: bool
    destination: LeafletPoint | None
    sidc: str

    class Config:
        title = "ControlPoint"

    @staticmethod
    def for_control_point(control_point: ControlPoint) -> ControlPointJs:
        destination = None
        if control_point.target_position is not None:
            destination = control_point.target_position.latlng()
        if control_point.captured.is_blue:
            blue = True
        else:
            blue = False
        return ControlPointJs(
            id=control_point.id,
            name=control_point.name,
            blue=blue,
            position=control_point.position.latlng(),
            mobile=control_point.moveable and control_point.captured.is_blue,
            destination=destination,
            sidc=str(control_point.sidc()),
        )

    @staticmethod
    def for_control_point_in_game(
        control_point: ControlPoint, game: Game | None
    ) -> Optional[ControlPointJs]:
        """The player-facing serialization of a control point, or None.

        Fixed bases are public geography and serialize live. With campaign
        fog enabled, undiscovered enemy FOBs and naval groups serialize as
        absent; known sites render from their dated snapshot position with no
        live destination.
        """
        if game is None or not fog.fog_enabled(game):
            return ControlPointJs.for_control_point(control_point)
        if not fog.player_visible_control_point(game, control_point):
            return None
        is_fob = getattr(control_point, "is_fob", False) is True
        if control_point.captured.is_red and (control_point.moveable or is_fob):
            # Enemy naval groups and FOB markers use dated site intelligence;
            # never serialize their current location or attached force details.
            site_id = (
                fog.fob_site_id(control_point)
                if is_fob
                else fog.control_point_site_id(control_point)
            )
            site_intel = game.intel.known_site(site_id) if site_id is not None else None
            if site_intel is not None:
                return ControlPointJs.from_site_intel(control_point, site_intel, game)
        return ControlPointJs.for_control_point(control_point)

    @staticmethod
    def from_site_intel(
        control_point: ControlPoint, site_intel: SiteIntel, game: Game
    ) -> ControlPointJs:
        return ControlPointJs(
            id=control_point.id,
            name=control_point.name,
            blue=False,
            position=fog.snapshot_position(game, site_intel.position),
            mobile=False,
            destination=None,
            sidc=str(control_point.sidc()),
        )

    @staticmethod
    def all_in_game(game: Game) -> list[ControlPointJs]:
        control_points = []
        for cp in game.theater.controlpoints:
            cp_js = ControlPointJs.for_control_point_in_game(cp, game)
            if cp_js is not None:
                control_points.append(cp_js)
        return control_points
