from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

from dcs.mapping import Point
from PySide6.QtWidgets import QApplication

from game.intel import IntelStore, SiteObservation
from game.theater.controlpoint import Player
from qt_ui.widgets.combos.QPredefinedWaypointSelectionComboBox import (
    QPredefinedWaypointSelectionComboBox,
)


def _control_point(*, blue: bool, fob: bool = False, naval: bool = False) -> Any:
    structure = SimpleNamespace(
        id=uuid4(), is_fob_structure=fob, is_naval_control_point=naval
    )
    return SimpleNamespace(
        id=uuid4(),
        name=f"base-{uuid4()}",
        position=Point(12345.0, 42000.0, cast(Any, None)),
        captured=Player.BLUE if blue else Player.RED,
        is_fob=fob,
        moveable=naval,
        ground_objects=[structure] if fob or naval else [],
        cptype=None,
        _site_id=structure.id,
    )


def _picker(
    *, controlpoints: list[Any], intel: IntelStore
) -> QPredefinedWaypointSelectionComboBox:
    game = SimpleNamespace(
        settings=SimpleNamespace(campaign_fog_of_war=True),
        intel=intel,
        theater=SimpleNamespace(
            controlpoints=controlpoints, terrain=None, ground_objects=[]
        ),
    )
    return QPredefinedWaypointSelectionComboBox(
        cast(Any, game),
        include_frontlines=False,
        include_targets=False,
        include_units=False,
    )


def test_reported_enemy_fob_waypoint_uses_dated_site_position() -> None:
    app = QApplication.instance() or QApplication([])
    intel = IntelStore()
    reported = _control_point(blue=False, fob=True)
    fixed_red = _control_point(blue=False)
    friendly = _control_point(blue=True)
    intel.report_site(
        reported._site_id, SiteObservation(position=(5000.0, 9000.0)), turn=2
    )

    picker = _picker(controlpoints=[reported, fixed_red, friendly], intel=intel)
    waypoints = {waypoint.name: waypoint for waypoint in picker.wpts}

    assert waypoints[reported.name].position.x == 5000.0
    assert waypoints[reported.name].position.y == 9000.0
    assert waypoints[fixed_red.name].position.x == fixed_red.position.x
    assert waypoints[friendly.name].position.x == friendly.position.x
    assert app is not None


def test_unreported_enemy_fob_has_no_waypoint() -> None:
    app = QApplication.instance() or QApplication([])
    hidden = _control_point(blue=False, fob=True)

    picker = _picker(controlpoints=[hidden], intel=IntelStore())

    assert picker.wpts == []
    assert app is not None


def test_reported_enemy_naval_waypoint_uses_dated_site_position() -> None:
    app = QApplication.instance() or QApplication([])
    intel = IntelStore()
    reported = _control_point(blue=False, naval=True)
    intel.report_site(
        reported._site_id, SiteObservation(position=(7000.0, 11000.0)), turn=3
    )

    picker = _picker(controlpoints=[reported], intel=intel)

    assert len(picker.wpts) == 1
    assert picker.wpts[0].position.x == 7000.0
    assert picker.wpts[0].position.y == 11000.0
    assert app is not None


def test_unreported_enemy_naval_waypoint_is_omitted() -> None:
    app = QApplication.instance() or QApplication([])
    hidden = _control_point(blue=False, naval=True)

    picker = _picker(controlpoints=[hidden], intel=IntelStore())

    assert picker.wpts == []
    assert app is not None
