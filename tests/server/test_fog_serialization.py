"""Serialized-absence and snapshot tests for the campaign fog boundaries.

Fog behavior must hold at the REST/event-stream serialization layer, not just
in client rendering: hidden enemy locations serialize as absent, and known
enemy locations serialize from their dated intelligence snapshot rather than
live state. Fog off preserves the ordinary live serialization.
"""

from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest
from dcs.mapping import LatLng, Point
from fastapi import HTTPException
from shapely.geometry import Point as ShapelyPoint
from shapely.geometry import Polygon

from game import fog
from game.data.groups import GroupTask
from game.intel import IntelStore, SiteObservation, UnitObservation
from game.server.controlpoints.models import ControlPointJs
from game.server.controlpoints.routes import get_control_point
from game.server.eventstream.models import GameUpdateEventsJs
from game.server.navmesh.models import NavMeshJs, NavMeshPolyJs, NavMeshesJs
from game.server.navmesh.routes import get as get_navmesh
from game.navmesh import NavMesh
from game.server.tgos.models import TgoJs
from game.server.mapzones.models import UnculledZoneJs
from game.server.tgos.routes import get_tgo
from game.sim import GameUpdateEvents
from game.sidc import Status
from game.theater.controlpoint import OffMapSpawn, Player
from game.theater.presetlocation import PresetLocation
from game.theater.theatergroundobject import SamGroundObject
from game.utils import Heading, nautical_miles


def _patch_latlng(monkeypatch: pytest.MonkeyPatch) -> None:
    # Snapshot and live positions convert through terrain projections; stub
    # them so tests run without a real theater terrain.
    monkeypatch.setattr(
        "dcs.mapping.Point.latlng",
        lambda self: LatLng(self.x, self.y),
    )


def _control_point(player: Player) -> OffMapSpawn:
    cp = OffMapSpawn(
        name="cp",
        position=Point(0, 0, None),  # type: ignore[arg-type]
        theater=None,  # type: ignore[arg-type]
        starts_blue=player,
    )
    cp._coalition = SimpleNamespace(player=player)  # type: ignore[assignment]
    return cp


def _sam(cp: OffMapSpawn, name: str = "sam") -> SamGroundObject:
    location = PresetLocation(
        name="loc", position=Point(0, 0, None), heading=Heading(0)  # type: ignore[arg-type]
    )
    return SamGroundObject(name=name, location=location, control_point=cp, task=None)


def _red_site(
    *, known: bool, game: Any, reported_turn: int | None = None
) -> SamGroundObject:
    cp = _control_point(Player.RED)
    sam = _sam(cp, name="red-sam")
    if known:
        game.intel.report_site(
            sam.id,
            SiteObservation(
                position=(5000.0, 9000.0),
                units=(
                    UnitObservation(1, "SA-11", health_fraction=0.5),
                    UnitObservation(2, "SA-11", alive=False),
                ),
            ),
            turn=game.turn if reported_turn is None else reported_turn,
        )
    return sam


def _fog_game(*, enabled: bool, turn: int = 3) -> Any:
    return SimpleNamespace(
        settings=SimpleNamespace(campaign_fog_of_war=enabled),
        intel=IntelStore(),
        turn=turn,
        theater=SimpleNamespace(terrain=None, controlpoints=[]),
        get_culling_zones=lambda: [],
    )


# --- TGO serialization -------------------------------------------------------


def test_unknown_red_tgo_serializes_as_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=True)
    sam = _red_site(known=False, game=game)

    assert TgoJs.for_tgo_in_game(sam, game) is None
    assert TgoJs.all_in_game(game) == []


def test_unknown_red_tgo_get_route_is_404(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=True)
    sam = _red_site(known=False, game=game)
    game.db = SimpleNamespace(tgos=SimpleNamespace(get=lambda _id: sam))

    with pytest.raises(HTTPException) as exc:
        get_tgo(sam.id, game)
    assert exc.value.status_code == 404


def test_known_red_tgo_serializes_snapshot_not_live(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=True, turn=5)
    sam = _red_site(known=True, game=game, reported_turn=3)
    sam.groups = [SimpleNamespace(ground_object=SimpleNamespace(task=GroupTask.MERAD))]  # type: ignore[list-item]

    # The campaign moved and reinforced the site after the report; knowledge
    # must not follow the live object.
    sam.position = Point(12345.0, 42000.0, None)  # type: ignore[arg-type]

    js = TgoJs.for_tgo_in_game(sam, game)
    assert js is not None
    assert (js.position.lat, js.position.lng) == (5000.0, 9000.0)
    assert js.units == ["SA-11"]
    assert js.task is None
    assert js.dict()["task"] is None
    # Rings are live capability data the snapshot does not carry.
    assert js.threat_ranges == []
    assert js.detection_ranges == []
    assert js.dead is False
    assert js.intel_age_turns == 2
    assert js.health == "damaged"
    assert js.sidc[6] == str(Status.PRESENT_DAMAGED)

    # Unobserved loss and reinforcement do not change the dated symbol.
    sidc = js.sidc
    setattr(cast(Any, sam), "sidc", lambda: None)
    refreshed = TgoJs.for_tgo_in_game(sam, game)
    assert refreshed is not None
    assert refreshed.sidc == sidc
    assert refreshed.units == ["SA-11"]


def test_fog_off_tgo_serializes_live(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=False)
    sam = _red_site(known=True, game=game)

    js = TgoJs.for_tgo_in_game(sam, game)
    assert js is not None
    assert (js.position.lat, js.position.lng) == (0.0, 0.0)
    assert js.units == []
    assert js.intel_age_turns is None
    assert js.health is None


def test_blue_tgo_always_visible_live(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=True)
    cp = _control_point(Player.BLUE)
    sam = _sam(cp, name="blue-sam")

    js = TgoJs.for_tgo_in_game(sam, game)
    assert js is not None
    assert js.blue is True
    assert (js.position.lat, js.position.lng) == (0.0, 0.0)


def test_destroyed_known_site_serializes_dead(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=True)
    cp = _control_point(Player.RED)
    sam = _sam(cp)
    game.intel.report_site(
        sam.id,
        SiteObservation(
            position=(1.0, 2.0),
            units=(UnitObservation(1, "SA-11", alive=False),),
            confirmed_destroyed=True,
        ),
        turn=game.turn,
    )

    js = TgoJs.for_tgo_in_game(sam, game)
    assert js is not None
    assert js.dead is True
    assert js.units == []
    assert js.health == "destroyed"


def test_navmesh_player_projection_hides_both_sides_when_fogged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    true_polys = [SimpleNamespace(poly="threat geometry", threatened=True)]
    blue_mesh = SimpleNamespace(polys=true_polys)
    red_mesh = SimpleNamespace(polys=true_polys)
    game = _fog_game(enabled=True)
    game.blue = SimpleNamespace(nav_mesh=blue_mesh)
    game.red = SimpleNamespace(nav_mesh=red_mesh)
    game.coalition_for = lambda player: game.blue if player.is_blue else game.red
    monkeypatch.setattr(
        NavMeshJs,
        "from_navmesh",
        staticmethod(lambda mesh, _game: NavMeshJs(polys=mesh.polys)),
    )

    assert get_navmesh(Player.BLUE, game).polys == []
    assert get_navmesh(Player.RED, game).polys == []
    meshes = NavMeshesJs.from_game(game)
    assert meshes.blue.polys == []
    assert meshes.red.polys == []

    # The policy filters only player-facing serialization, not true route data.
    assert game.red.nav_mesh.polys[0].threatened is True


def test_navmesh_projection_preserves_both_sides_without_fog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    true_poly = NavMeshPolyJs(poly=[], threatened=True)
    game = _fog_game(enabled=False)
    game.blue = SimpleNamespace(nav_mesh=SimpleNamespace(polys=[true_poly]))
    game.red = SimpleNamespace(nav_mesh=SimpleNamespace(polys=[true_poly]))
    game.coalition_for = lambda player: game.blue if player.is_blue else game.red
    monkeypatch.setattr(
        NavMeshJs,
        "from_navmesh",
        staticmethod(lambda mesh, _game: NavMeshJs(polys=mesh.polys)),
    )

    assert len(get_navmesh(Player.BLUE, game).polys) == 1
    assert len(get_navmesh(Player.RED, game).polys) == 1
    meshes = NavMeshesJs.from_game(game)
    assert len(meshes.blue.polys) == 1
    assert len(meshes.red.polys) == 1


# --- Control point serialization ---------------------------------------------


def _navy_cp(player: Player, cp_id: Any = None) -> Any:
    return SimpleNamespace(
        id=cp_id or uuid4(),
        name="CV Group",
        captured=player,
        moveable=True,
        position=SimpleNamespace(latlng=lambda: LatLng(1.0, 2.0)),
        target_position=None,
        sidc=lambda: "100",
    )


def test_unknown_red_navy_cp_serializes_as_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    game = _fog_game(enabled=True)
    cp = _navy_cp(Player.RED)

    assert ControlPointJs.for_control_point_in_game(cp, game) is None
    assert ControlPointJs.all_in_game(game) == []


def test_known_red_navy_cp_serializes_snapshot(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=True, turn=4)
    cp = _navy_cp(Player.RED)
    naval_site = SimpleNamespace(id=uuid4(), is_naval_control_point=True)
    cp.ground_objects = [naval_site]
    game.intel.report_site(
        naval_site.id,
        SiteObservation(position=(7000.0, 8000.0)),
        turn=2,
    )

    js = ControlPointJs.for_control_point_in_game(cp, game)
    assert js is not None
    assert (js.position.lat, js.position.lng) == (7000.0, 8000.0)
    assert js.destination is None
    assert js.mobile is False


def test_red_fixed_cp_is_public_geography(monkeypatch: pytest.MonkeyPatch) -> None:
    game = _fog_game(enabled=True)
    cp = _navy_cp(Player.RED)
    cp.moveable = False

    js = ControlPointJs.for_control_point_in_game(cp, game)
    assert js is not None
    assert (js.position.lat, js.position.lng) == (1.0, 2.0)


def test_blue_navy_cp_destination_stays_visible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=True)
    cp = _navy_cp(Player.BLUE)
    cp.target_position = Point(9.0, 9.0, None)  # type: ignore[arg-type]

    js = ControlPointJs.for_control_point_in_game(cp, game)
    assert js is not None
    assert js.destination is not None


def test_hidden_red_navy_cp_get_route_is_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    game = _fog_game(enabled=True)
    cp = _navy_cp(Player.RED)
    game.theater.find_control_point_by_id = lambda _id: cp

    with pytest.raises(HTTPException) as exc:
        get_control_point(cp.id, game)
    assert exc.value.status_code == 404


# --- Event stream serialization ----------------------------------------------


def test_eventstream_tgo_updates_respect_fog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=True)
    unknown = _red_site(known=False, game=game)
    known = _red_site(known=True, game=game)
    events = GameUpdateEvents()
    events.update_tgo(unknown)
    events.update_tgo(known)

    js = GameUpdateEventsJs.from_events(events, game)
    assert [tgo.name for tgo in js.updated_tgos] == ["red-sam"]
    assert js.updated_tgos[0].intel_age_turns == 0


def test_eventstream_tgo_updates_live_without_fog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=False)
    site = _red_site(known=False, game=game)
    events = GameUpdateEvents()
    events.update_tgo(site)

    js = GameUpdateEventsJs.from_events(events, game)
    assert [tgo.name for tgo in js.updated_tgos] == ["red-sam"]
    assert js.updated_tgos[0].intel_age_turns is None


def test_eventstream_refresh_flag_is_explicit_for_empty_and_normal_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=True)
    serialized_zones: list[Any] = []
    monkeypatch.setattr(UnculledZoneJs, "from_game", lambda _game: serialized_zones)

    normal = GameUpdateEvents()
    normal.update_flight_position(
        cast(Any, SimpleNamespace(id=uuid4())), Point(1, 2, cast(Any, None))
    )
    normal_js = GameUpdateEventsJs.from_events(normal, game)
    assert normal_js.refresh_game_state is False
    assert len(normal_js.updated_flight_positions) == 1
    assert normal_js.updated_unculled_zones == []

    refresh = GameUpdateEvents()
    refresh.refresh_game_state = True
    refresh_js = GameUpdateEventsJs.from_events(refresh, game)
    assert refresh_js.refresh_game_state is True
    assert refresh_js.updated_unculled_zones == []


def test_navmesh_event_updates_use_fog_projection() -> None:
    true_poly = SimpleNamespace(poly="hidden", threatened=True)
    game = _fog_game(enabled=True)
    events = GameUpdateEvents()
    events.update_navmesh(Player.BLUE, NavMesh([], cast(Any, None)))
    events.update_navmesh(Player.RED, NavMesh([], cast(Any, None)))

    serialized = GameUpdateEventsJs.from_events(events, game)

    assert serialized.navmesh_updates[Player.BLUE].polys == []
    assert serialized.navmesh_updates[Player.RED].polys == []
    assert true_poly.threatened is True


# --- Threat zone projection ---------------------------------------------------


def _red_aa_site(cp: Any, name: str, x: float, y: float) -> SamGroundObject:
    """A real SAM TGO at a true position.

    Only the unit-level threat range is stubbed (it requires the DCS unit
    database to compute); the visibility filter, the ThreatZones.for_threats
    projection, shapely buffering, and leaflet conversion all run real code.
    """
    location = PresetLocation(
        name=f"{name}-loc",
        position=Point(x, y, None),  # type: ignore[arg-type]
        heading=Heading(0),
    )
    sam = SamGroundObject(name=name, location=location, control_point=cp, task=None)
    sam.groups = [
        SimpleNamespace(  # type: ignore[list-item]
            units=[SimpleNamespace(alive=True, is_anti_air=True)],
            max_threat_range=lambda radar_only=False: nautical_miles(25),
            max_detection_range=lambda: nautical_miles(40),
        )
    ]
    return sam


def _red_cp(sams: list[SamGroundObject]) -> Any:
    return SimpleNamespace(
        id=uuid4(),
        captured=Player.RED,
        moveable=True,
        position=Point(500000, 500000, None),  # type: ignore[arg-type]
        ground_objects=sams,
    )


def _projection_game(*, enabled: bool, red_cp: Any) -> Any:
    theater = SimpleNamespace(
        terrain=None,
        controlpoints=[
            # for_threats reads the threat-range cap through the first
            # control point's coalition game settings.
            SimpleNamespace(
                coalition=SimpleNamespace(
                    game=SimpleNamespace(settings=SimpleNamespace(max_threat_range=40))
                )
            )
        ],
        control_points_for=lambda player: [red_cp],
    )
    true_zones = SimpleNamespace(
        all=Polygon(),
        airbases=Polygon(),
        air_defenses=Polygon(),
        radar_sam_threats=Polygon(),
    )
    return SimpleNamespace(
        settings=SimpleNamespace(campaign_fog_of_war=enabled),
        intel=IntelStore(),
        turn=1,
        theater=theater,
        threat_zone_for=lambda player: true_zones,
        faction_for=lambda player: SimpleNamespace(doctrine=None),
    )


def _projected_rings(game: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    from game.server.mapzones.models import ThreatZonesJs

    _patch_latlng(monkeypatch)
    return ThreatZonesJs.for_player_in_game(Player.RED, game)


def test_red_threat_zones_empty_when_all_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sams: list[SamGroundObject] = []
    cp = _red_cp(sams)
    sams.append(_red_aa_site(cp, "hidden-sam", 0, 0))
    game = _projection_game(enabled=True, red_cp=cp)

    js = _projected_rings(game, monkeypatch)
    # The live AA site projects no ring before it is reported, and the
    # unknown moving CP projects no BARCAP ring. The serializer may emit
    # empty geometry placeholders; what must not happen is a drawn ring.
    assert not any(ring for ring in js.air_defenses)
    assert not any(ring for ring in js.full)
    assert not any(ring for ring in js.radar_sams)


def test_red_threat_zones_project_known_sites_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sams: list[SamGroundObject] = []
    cp = _red_cp(sams)
    unknown = _red_aa_site(cp, "hidden-sam", 0, 0)
    known = _red_aa_site(cp, "found-sam", 100000, 100000)
    sams.extend([unknown, known])
    game = _projection_game(enabled=True, red_cp=cp)
    game.intel.report_site(
        known.id,
        SiteObservation(position=(100000.0, 100000.0)),
        turn=game.turn,
    )

    js = _projected_rings(game, monkeypatch)
    # A location snapshot does not record threat capabilities. Neither known
    # nor unknown enemy sites may project rings from their live campaign units.
    assert not any(js.air_defenses)
    assert not any(js.full)


def test_red_threat_zones_unprojected_without_fog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cp = _red_cp([])
    game = _projection_game(enabled=False, red_cp=cp)
    true_ring = ShapelyPoint(0.0, 0.0).buffer(25000.0)
    game.threat_zone_for = lambda player: SimpleNamespace(
        all=Polygon(),
        airbases=Polygon(),
        air_defenses=true_ring,
        radar_sam_threats=Polygon(),
    )

    js = _projected_rings(game, monkeypatch)
    # Fog off exposes the true zone untouched, unknown sites included.
    assert len(js.air_defenses) == 1


# --- IADS connections ---------------------------------------------------------


def _iads_node(*, tgo_id: Any, connection_ids: list[Any], blue: bool) -> Any:
    captured = Player.BLUE if blue else Player.RED
    tgo = SimpleNamespace(
        id=tgo_id,
        position=SimpleNamespace(latlng=lambda: LatLng(0.0, 0.0)),
        category="sam",
        is_friendly=lambda player: captured == player,
    )
    connections = {
        uuid4(): SimpleNamespace(
            ground_object=SimpleNamespace(
                id=cid,
                position=SimpleNamespace(latlng=lambda: LatLng(1.0, 1.0)),
                category="sam",
                alive_units=1,
                is_friendly=lambda player: captured == player,
            ),
            alive_units=1,
        )
        for cid in connection_ids
    }
    return SimpleNamespace(
        group=SimpleNamespace(
            ground_object=tgo,
            alive_units=1,
            iads_role=SimpleNamespace(participate=True),
        ),
        connections=connections,
    )


def test_iads_enemy_connection_needs_known_endpoints() -> None:
    from game.server.iadsnetwork.models import IadsConnectionJs

    game = _fog_game(enabled=True)
    known_id = uuid4()
    unknown_id = uuid4()
    game.intel.report_site(
        known_id, SiteObservation(position=(0.0, 0.0)), turn=game.turn
    )

    # Unknown node connected to a known endpoint still leaks the unknown end.
    node = _iads_node(tgo_id=unknown_id, connection_ids=[known_id], blue=False)
    assert IadsConnectionJs.connections_for_node_in_game(node, game) == []

    known_node = _iads_node(tgo_id=known_id, connection_ids=[known_id], blue=False)
    # Known positions do not authorize live topology or activity disclosures.
    assert IadsConnectionJs.connections_for_node_in_game(known_node, game) == []

    blue_node = _iads_node(tgo_id=uuid4(), connection_ids=[uuid4()], blue=True)
    assert len(IadsConnectionJs.connections_for_node_in_game(blue_node, game)) == 1


def test_iads_connections_unfiltered_without_fog() -> None:
    from game.server.iadsnetwork.models import IadsConnectionJs

    game = _fog_game(enabled=False)
    node = _iads_node(tgo_id=uuid4(), connection_ids=[uuid4()], blue=False)
    assert len(IadsConnectionJs.connections_for_node_in_game(node, game)) == 1


# --- Combat serialization -----------------------------------------------------


def _defending_sam(game: Any, sams: list[Any]) -> Any:
    from game.sim.combat.defendingsam import DefendingSam
    from datetime import timedelta

    flight = SimpleNamespace(
        position=lambda: SimpleNamespace(latlng=lambda: LatLng(0.0, 0.0))
    )
    return DefendingSam(timedelta(seconds=30), flight, sams)  # type: ignore[arg-type]


def test_combat_hides_unknown_site_defenders(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_latlng(monkeypatch)
    from game.server.combat.models import FrozenCombatJs

    game = _fog_game(enabled=True)
    known_cp = _control_point(Player.RED)
    known_sam = _sam(known_cp)
    game.intel.report_site(
        known_sam.id, SiteObservation(position=(0.0, 0.0)), turn=game.turn
    )
    unknown_sam = _red_site(known=False, game=game)

    combat = _defending_sam(game, [known_sam, unknown_sam])
    js = FrozenCombatJs.for_combat_in_game(combat, None, game)  # type: ignore[arg-type]
    assert js.target_positions is not None
    # Only the known defender's position serializes; the flight engagement
    # itself stays visible.
    assert len(js.target_positions) == 1


def test_atip_naval_control_point_uses_report_site_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    from datetime import timedelta
    from unittest.mock import MagicMock

    from game.server.combat.models import FrozenCombatJs
    from game.sim.combat.atip import AtIp
    from game.theater.controlpoint import ControlPoint

    game = _fog_game(enabled=True)
    site_id = uuid4()
    cp_id = uuid4()
    naval_tgo = SimpleNamespace(id=site_id, is_naval_control_point=True)
    target = MagicMock(spec=ControlPoint)
    target.id = cp_id
    target.ground_objects = [naval_tgo]
    target.captured = Player.RED
    target.moveable = True
    target.position = Point(900.0, 800.0, None)  # type: ignore[arg-type]
    target.target_position = Point(900.0, 800.0, None)  # type: ignore[arg-type]
    game.intel.report_site(
        site_id, SiteObservation(position=(100.0, 200.0)), turn=game.turn
    )
    flight = SimpleNamespace(
        package=SimpleNamespace(target=target),
        position=lambda: Point(0.0, 0.0, None),  # type: ignore[arg-type]
    )
    combat = AtIp(timedelta(seconds=30), flight)  # type: ignore[arg-type]

    js = FrozenCombatJs.for_combat_in_game(combat, None, game)  # type: ignore[arg-type]

    assert target.id != site_id
    assert js.target_positions is not None
    assert [(p.lat, p.lng) for p in js.target_positions] == [(100.0, 200.0)]


def test_atip_fob_control_point_uses_dated_structure_intel_not_live_position(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    from datetime import timedelta
    from unittest.mock import MagicMock

    from game.server.combat.models import FrozenCombatJs
    from game.sim.combat.atip import AtIp
    from game.theater.controlpoint import ControlPoint

    game = _fog_game(enabled=True, turn=6)
    site_id = uuid4()
    fob = MagicMock(spec=ControlPoint)
    fob.id = uuid4()
    fob.is_fob = True
    fob.ground_objects = [SimpleNamespace(id=site_id, is_fob_structure=True)]
    fob.captured = Player.RED
    fob.moveable = False
    fob.position = Point(900.0, 800.0, None)  # type: ignore[arg-type]
    fob.target_position = None
    game.intel.report_site(site_id, SiteObservation(position=(100.0, 200.0)), turn=3)
    flight = SimpleNamespace(
        package=SimpleNamespace(target=fob),
        position=lambda: Point(0.0, 0.0, None),  # type: ignore[arg-type]
    )
    combat = AtIp(timedelta(seconds=30), flight)  # type: ignore[arg-type]

    js = FrozenCombatJs.for_combat_in_game(combat, None, game)  # type: ignore[arg-type]

    assert fob.id != site_id
    assert js.target_positions is not None
    assert [(p.lat, p.lng) for p in js.target_positions] == [(100.0, 200.0)]


def test_combat_target_positions_live_without_fog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    from game.server.combat.models import FrozenCombatJs

    game = _fog_game(enabled=False)
    unknown_sam = _red_site(known=False, game=game)
    combat = _defending_sam(game, [unknown_sam])
    js = FrozenCombatJs.for_combat_in_game(combat, None, game)  # type: ignore[arg-type]
    assert js.target_positions is not None
    assert len(js.target_positions) == 1


# --- Fog policy helpers -------------------------------------------------------


def test_fog_off_makes_every_location_known() -> None:
    game = _fog_game(enabled=False)
    assert fog.site_known(game, uuid4()) is True


def test_fog_on_requires_intel_for_red_but_not_blue() -> None:
    game = _fog_game(enabled=True)
    assert fog.site_known(game, uuid4()) is False
    blue_cp = _control_point(Player.BLUE)
    assert fog.player_visible_control_point(game, blue_cp) is True


def test_unknown_enemy_fob_is_hidden_and_range_route_is_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=True)
    non_building = SimpleNamespace(id=uuid4())
    structure = SimpleNamespace(id=uuid4(), is_fob_structure=True)
    fob = SimpleNamespace(
        id=uuid4(),
        name="enemy fob",
        captured=Player.RED,
        is_fob=True,
        moveable=False,
        ground_objects=[non_building, structure],
    )
    neutral_fob = SimpleNamespace(
        id=uuid4(),
        name="neutral fob",
        captured=Player.NEUTRAL,
        is_fob=True,
        moveable=False,
        ground_objects=[],
        position=Point(2000.0, 3000.0, cast(Any, None)),
        target_position=None,
        sidc=lambda: _control_point(Player.NEUTRAL).sidc(),
    )
    game.theater.controlpoints = [fob, neutral_fob]
    game.theater.find_control_point_by_id = lambda cp_id: {
        fob.id: fob,
        neutral_fob.id: neutral_fob,
    }.get(cp_id)

    assert ControlPointJs.for_control_point_in_game(cast(Any, fob), game) is None
    from game.server.controlpoints.routes import get_control_point, list_control_points

    assert [cp.id for cp in list_control_points(game)] == [neutral_fob.id]
    assert get_control_point(neutral_fob.id, game).name == "neutral fob"
    assert ControlPointJs.all_in_game(game)[0].id == neutral_fob.id
    from game.server.controlpoints.routes import destination_in_range

    with pytest.raises(HTTPException) as exc:
        destination_in_range(fob.id, 1.0, 2.0, game)
    assert exc.value.status_code == 403


def test_known_enemy_fob_uses_dated_structure_intel_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_latlng(monkeypatch)
    game = _fog_game(enabled=True, turn=5)
    non_building = SimpleNamespace(id=uuid4())
    structure = SimpleNamespace(id=uuid4(), is_fob_structure=True)
    fob = SimpleNamespace(
        id=uuid4(),
        name="enemy fob",
        captured=Player.RED,
        is_fob=True,
        moveable=False,
        position=Point(12345.0, 42000.0, cast(Any, None)),
        ground_objects=[non_building, structure],
    )
    fob.sidc = lambda: _control_point(Player.RED).sidc()
    game.intel.report_site(
        structure.id,
        SiteObservation(position=(5000.0, 9000.0), units=(UnitObservation(1, "FOB"),)),
        turn=3,
    )

    js = ControlPointJs.for_control_point_in_game(cast(Any, fob), game)

    assert js is not None
    assert (js.position.lat, js.position.lng) == (5000.0, 9000.0)
    assert js.destination is None
    assert js.mobile is False


def test_friendly_fob_and_fixed_red_base_remain_visible() -> None:
    game = _fog_game(enabled=True)
    friendly_fob = SimpleNamespace(
        captured=Player.BLUE, is_fob=True, moveable=False, ground_objects=[]
    )
    fixed_red_base = SimpleNamespace(
        captured=Player.RED, is_fob=False, moveable=False, ground_objects=[]
    )

    assert fog.player_visible_control_point(game, cast(Any, friendly_fob)) is True
    assert fog.player_visible_control_point(game, cast(Any, fixed_red_base)) is True
