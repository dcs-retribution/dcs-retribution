"""Player-facing campaign fog policy.

The campaign fog option (``Settings.campaign_fog_of_war``) governs what the
player-facing views may serialize: undiscovered enemy locations are absent
entirely, and reported locations are rendered from their dated intelligence
snapshot instead of live campaign state. True campaign state is never filtered
here: enemy AI, threat routing, and simulation all keep reading live objects.

The viewer boundaries in ``game/server`` (and the mission generator's player
briefing surfaces) call these helpers rather than reimplementing the policy.

Site identity is the stable campaign id of the hidden object: the
:class:`~game.theater.theatergroundobject.TheaterGroundObject` id. A naval
control point uses the id of its explicitly attached naval control-point TGO.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from dcs.mapping import LatLng, Point

if TYPE_CHECKING:
    from game import Game
    from game.theater import ControlPoint, MissionTarget
    from game.theater.theatergroundobject import TheaterGroundObject


def fog_enabled(game: Game) -> bool:
    """True when the optional campaign fog of war is enabled."""
    return game.settings.campaign_fog_of_war


def site_known(game: Game, site_id: UUID) -> bool:
    """True when the player may know this location at all.

    With fog disabled every location is known, preserving the ordinary
    behavior of existing reports and views. With fog enabled, only locations
    present in the intelligence store are known.
    """
    if not fog_enabled(game):
        return True
    return game.intel.is_known(site_id)


def snapshot_position(game: Game, position: tuple[float, float]) -> LatLng:
    """Converts a dated snapshot position to map coordinates.

    Snapshot positions are DCS world coordinates (meters) captured at report
    time; the map needs lat/lng.
    """
    point = Point(position[0], position[1], game.theater.terrain)
    return point.latlng()


def player_visible_ground_object(
    game: Game, ground_object: TheaterGroundObject
) -> bool:
    """True when the player-facing views may show this ground object.

    Undiscovered enemy ground objects are hidden entirely. Friendly and
    neutral locations remain visible: fog conceals the enemy, not geography.
    """
    if not fog_enabled(game):
        return True
    if not ground_object.control_point.captured.is_red:
        return True
    return site_known(game, ground_object.id)


def control_point_site_id(control_point: ControlPoint) -> UUID | None:
    """Return the report identity for a mobile naval control point.

    Reports are keyed by the naval control-point TGO UUID. Resolve it through
    the control point's explicit ownership relation; never infer a site from
    position or the control point's separate API UUID.
    """
    for ground_object in getattr(control_point, "ground_objects", ()):
        if ground_object.is_naval_control_point:
            return ground_object.id
    return None


def fob_site_id(control_point: ControlPoint) -> UUID | None:
    """Return a FOB's structure TGO id, if its site structure is present."""
    for ground_object in getattr(control_point, "ground_objects", ()):
        if getattr(ground_object, "is_fob_structure", False):
            return ground_object.id
    return None


def player_visible_control_point(game: Game, control_point: ControlPoint) -> bool:
    """True when the player-facing views may show this control point.

    Fixed public bases and friendly locations remain visible. Enemy FOBs and
    naval groups are hidden until their associated site is reported.
    """
    if not fog_enabled(game):
        return True
    if control_point.captured.is_blue:
        return True
    is_fob = getattr(control_point, "is_fob", False) is True
    if is_fob or control_point.moveable:
        site_id = (
            fob_site_id(control_point)
            if is_fob
            else control_point_site_id(control_point)
        )
        return site_id is not None and site_known(game, site_id)
    return True


def mission_target_site_id(target: MissionTarget) -> UUID | None:
    """Return the report identity for a mission target with a hidden site."""
    from game.theater import ControlPoint
    from game.theater.theatergroundobject import TheaterGroundObject

    if isinstance(target, TheaterGroundObject):
        return target.id
    if isinstance(target, ControlPoint):
        if getattr(target, "is_fob", False) is True:
            return fob_site_id(target)
        return control_point_site_id(target)
    return None


def mission_target_known(game: Game, target: MissionTarget) -> bool:
    """True when the player may know this mission target's location.

    Ground objects and control points map to their stable site id. Other
    target types (front lines, etc.) are public geometry.
    """
    from game.theater import ControlPoint
    from game.theater.theatergroundobject import TheaterGroundObject

    if not fog_enabled(game):
        return True
    if isinstance(target, TheaterGroundObject):
        return site_known(game, target.id)
    if isinstance(target, ControlPoint):
        return player_visible_control_point(game, target)
    return True
