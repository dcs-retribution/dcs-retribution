"""Regression coverage for dated player-facing secondary projections."""

from datetime import timedelta
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest
from dcs.mapping import LatLng, Point
from shapely.geometry import Polygon

from game.intel import IntelStore, SiteObservation, UnitObservation
from game.server.combat.models import FrozenCombatJs
from game.server.iadsnetwork.models import IadsConnectionJs
from game.server.mapzones.models import ThreatZonesJs
from game.sim.combat.defendingsam import DefendingSam
from game.theater.controlpoint import OffMapSpawn, Player
from game.theater.iadsnetwork.iadsnetwork import IadsNetworkNode
from game.theater.presetlocation import PresetLocation
from game.theater.theatergroundobject import SamGroundObject
from game.utils import Heading


def _game(*, fog_enabled: bool = True) -> Any:
    theater = SimpleNamespace(
        terrain=None,
        controlpoints=[],
        control_points_for=lambda _player: [],
    )
    return SimpleNamespace(
        settings=SimpleNamespace(campaign_fog_of_war=fog_enabled),
        intel=IntelStore(),
        turn=2,
        theater=theater,
        threat_zone_for=lambda _player: SimpleNamespace(
            all=Polygon(),
            airbases=Polygon(),
            air_defenses=Polygon(),
            radar_sam_threats=Polygon(),
        ),
        faction_for=lambda _player: SimpleNamespace(doctrine=None),
        get_culling_zones=lambda: [],
    )


def _sam() -> SamGroundObject:
    cp = OffMapSpawn(
        name="enemy base",
        position=Point(0, 0, None),  # type: ignore[arg-type]
        theater=None,  # type: ignore[arg-type]
        starts_blue=Player.RED,
    )
    cp._coalition = SimpleNamespace(player=Player.RED)  # type: ignore[assignment]
    location = PresetLocation(
        name="sam site",
        position=Point(0, 0, None),  # type: ignore[arg-type]
        heading=Heading(0),
    )
    return SamGroundObject(name="SAM", location=location, control_point=cp, task=None)


def _combat(sam: SamGroundObject) -> DefendingSam:
    flight = SimpleNamespace(
        position=lambda: SimpleNamespace(latlng=lambda: LatLng(0.0, 0.0))
    )
    return DefendingSam(timedelta(seconds=30), flight, [sam])  # type: ignore[arg-type]


def test_event_projection_stays_unchanged_after_live_enemy_mutations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("dcs.mapping.Point.latlng", lambda self: LatLng(self.x, self.y))
    game = _game()
    sam = _sam()
    game.intel.report_site(
        sam.id,
        SiteObservation(
            position=(5000.0, 9000.0),
            units=(UnitObservation(1, "SA-11", alive=True),),
        ),
        turn=game.turn,
    )

    node_id, connected_id = sam.id, uuid4()

    class Node:
        __hash__ = object.__hash__
        group: Any
        connections: Any

    node = Node()
    node.group = SimpleNamespace(
        ground_object=SimpleNamespace(
            id=node_id,
            position=SimpleNamespace(latlng=lambda: LatLng(10.0, 20.0)),
            category="sam",
            is_friendly=lambda _player: False,
        ),
        alive_units=1,
    )
    node.connections = {
        uuid4(): SimpleNamespace(
            ground_object=SimpleNamespace(
                id=connected_id,
                position=SimpleNamespace(latlng=lambda: LatLng(30.0, 40.0)),
                category="sam",
                alive_units=1,
                is_friendly=lambda _player: False,
            ),
            alive_units=1,
        )
    }
    from game.sim import GameUpdateEvents

    events = GameUpdateEvents()
    events.new_combat(_combat(sam))
    events.update_threat_zones(Player.RED, object())  # type: ignore[arg-type]
    events.update_iads_node(node)  # type: ignore[arg-type]

    from game.server.eventstream.models import GameUpdateEventsJs

    before = GameUpdateEventsJs.from_events(events, game).dict()
    sam.position = Point(12345.0, 42000.0, None)  # type: ignore[arg-type]
    sam.groups = []
    node.group.alive_units = 0
    node.connections[next(iter(node.connections))].alive_units = 0
    after = GameUpdateEventsJs.from_events(events, game).dict()

    assert before == after
    assert before["new_combats"][0]["target_positions"] == [
        {"lat": 5000.0, "lng": 9000.0}
    ]
    assert before["updated_iads"] == []


def test_known_enemy_threat_rings_do_not_follow_live_capabilities(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("dcs.mapping.Point.latlng", lambda self: LatLng(self.x, self.y))
    game = _game()
    sam = _sam()
    game.intel.report_site(
        sam.id,
        SiteObservation(position=(5000.0, 9000.0)),
        turn=game.turn,
    )
    cp = SimpleNamespace(
        id=uuid4(),
        captured=Player.RED,
        moveable=True,
        position=Point(20000.0, 30000.0, None),  # type: ignore[arg-type]
        ground_objects=[sam],
    )
    game.theater.control_points_for = lambda _player: [cp]

    before = ThreatZonesJs.for_player_in_game(Player.RED, game).dict()
    sam.groups = [SimpleNamespace(units=[SimpleNamespace(alive=True)])]  # type: ignore[list-item]
    sam.position = Point(70000.0, 80000.0, None)  # type: ignore[arg-type]
    after = ThreatZonesJs.for_player_in_game(Player.RED, game).dict()

    assert before == after
    assert not any(
        polygon
        for key in ("full", "aircraft", "air_defenses", "radar_sams")
        for polygon in before[key]
    )


def test_enemy_iads_link_omitted_even_when_sites_are_known() -> None:
    game = _game()
    node_id, connected_id = uuid4(), uuid4()
    for site_id, position in ((node_id, (1.0, 2.0)), (connected_id, (3.0, 4.0))):
        game.intel.report_site(
            site_id, SiteObservation(position=position), turn=game.turn
        )

    class Node:
        __hash__ = object.__hash__
        group: Any
        connections: Any

    node = Node()
    node.group = SimpleNamespace(
        ground_object=SimpleNamespace(
            id=node_id,
            position=SimpleNamespace(latlng=lambda: LatLng(10.0, 20.0)),
            category="sam",
            is_friendly=lambda _player: False,
        ),
        alive_units=1,
    )
    node.connections = {
        uuid4(): SimpleNamespace(
            ground_object=SimpleNamespace(
                id=connected_id,
                position=SimpleNamespace(latlng=lambda: LatLng(30.0, 40.0)),
                category="sam",
                alive_units=1,
                is_friendly=lambda _player: False,
            ),
            alive_units=1,
        )
    }

    before = IadsConnectionJs.connections_for_node_in_game(
        cast(IadsNetworkNode, node), game
    )
    node.group.alive_units = 0
    node.connections[next(iter(node.connections))].alive_units = 0
    after = IadsConnectionJs.connections_for_node_in_game(
        cast(IadsNetworkNode, node), game
    )

    assert before == after == []
