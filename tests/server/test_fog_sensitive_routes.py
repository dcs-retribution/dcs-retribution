from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

import pytest
from dcs.mapping import LatLng, Point
from fastapi import HTTPException

from game.intel import IntelStore, SiteObservation
from game.server.controlpoints.routes import destination_in_range
from game.server.eventstream.models import GameUpdateEventsJs
from game.server.supplyroutes.models import SupplyRouteJs
from game.sim import GameUpdateEvents
from game.theater.controlpoint import Player


class _ControlPoint(SimpleNamespace):
    def __hash__(self) -> int:  # type: ignore[override]
        return object.__hash__(self)


def _cp(*, blue: bool, fob: bool = False, mobile: bool = False) -> Any:
    cp = _ControlPoint(
        id=uuid4(),
        name=f"cp-{uuid4()}",
        captured=Player.BLUE if blue else Player.RED,
        is_fob=fob,
        moveable=mobile,
        convoy_routes={},
        shipping_lanes={},
        front_is_active=lambda _other: True,
    )
    return cp


def _game(*, fog_enabled: bool, controlpoints: list[Any]) -> Any:
    empty_map = SimpleNamespace(find_transport=lambda _a, _b: None)
    transfers = SimpleNamespace(convoys=empty_map, cargo_ships=empty_map)
    return SimpleNamespace(
        settings=SimpleNamespace(campaign_fog_of_war=fog_enabled),
        intel=IntelStore(),
        blue=SimpleNamespace(transfers=transfers),
        red=SimpleNamespace(transfers=transfers),
        theater=SimpleNamespace(controlpoints=controlpoints, terrain=None),
    )


def test_supply_routes_hide_enemy_fob_links_but_keep_friendly_and_fixed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Point, "latlng", lambda self: LatLng(self.x, self.y))
    friendly = _cp(blue=True)
    hidden_fob = _cp(blue=False, fob=True)
    fixed_red = _cp(blue=False)
    route = [Point(1, 2, cast(Any, None))]
    friendly.convoy_routes[hidden_fob] = route
    friendly.convoy_routes[fixed_red] = route
    hidden_fob.convoy_routes[fixed_red] = route

    fog_on = SupplyRouteJs.all_in_game(
        _game(fog_enabled=True, controlpoints=[friendly, hidden_fob, fixed_red])
    )
    assert len(fog_on) == 1
    assert fog_on[0].id == f"{friendly}:{fixed_red}"
    assert SupplyRouteJs.all_in_game(
        _game(fog_enabled=False, controlpoints=[friendly, hidden_fob, fixed_red])
    )


def test_public_fixed_route_hides_red_live_activity_but_keeps_blue_and_geometry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Point, "latlng", lambda self: LatLng(self.x, self.y))
    blue = _cp(blue=True)
    red = _cp(blue=False)
    route_points = [Point(100, 200, cast(Any, None))]
    blue.convoy_routes[red] = route_points
    game = _game(fog_enabled=True, controlpoints=[blue, red])
    blue_transport = SimpleNamespace(size=3, origin=blue, destination=red)
    red_transport = SimpleNamespace(size=7, origin=red, destination=blue)

    class _TransportMap:
        def __init__(self, transport: Any) -> None:
            self.transport = transport

        def find_transport(self, origin: Any, destination: Any) -> Any:
            if (
                origin is self.transport.origin
                and destination is self.transport.destination
            ):
                return self.transport
            return None

    game.blue.transfers = SimpleNamespace(
        convoys=_TransportMap(blue_transport), cargo_ships=_TransportMap(blue_transport)
    )
    game.red.transfers = SimpleNamespace(
        convoys=_TransportMap(red_transport), cargo_ships=_TransportMap(red_transport)
    )

    fogged = SupplyRouteJs.all_in_game(game)
    assert len(fogged) == 1
    assert [(point.lat, point.lng) for point in fogged[0].points] == [(100, 200)]
    assert fogged[0].active_transports == [f"3 units transferring from {blue} to {red}"]

    game.settings.campaign_fog_of_war = False
    unfogged = SupplyRouteJs.all_in_game(game)
    assert len(unfogged[0].active_transports) == 2


def test_stream_uses_filtered_route_serializer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Point, "latlng", lambda self: LatLng(self.x, self.y))
    friendly = _cp(blue=True)
    enemy_fob = _cp(blue=False, fob=True)
    friendly.convoy_routes[enemy_fob] = [Point(100, 200, cast(Any, None))]
    game = _game(fog_enabled=True, controlpoints=[friendly, enemy_fob])

    assert SupplyRouteJs.all_in_game(game) == []
    events = GameUpdateEvents()
    events.updated_supply_routes = True
    stream = GameUpdateEventsJs.from_events(events, game)
    assert stream.updated_supply_routes == []


def test_supply_routes_hide_reported_enemy_mobile_link_instead_of_live_geometry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(Point, "latlng", lambda self: LatLng(self.x, self.y))
    friendly = _cp(blue=True)
    enemy_mobile = _cp(blue=False, mobile=True)
    friendly.convoy_routes[enemy_mobile] = [Point(100, 200, cast(Any, None))]
    game = _game(fog_enabled=True, controlpoints=[friendly, enemy_mobile])
    site_id = uuid4()
    enemy_mobile.ground_objects = [
        SimpleNamespace(is_naval_control_point=True, id=site_id)
    ]
    game.intel.report_site(site_id, SiteObservation(position=(5.0, 6.0)), turn=1)

    assert SupplyRouteJs.all_in_game(game) == []
    assert SupplyRouteJs.all_in_game(
        _game(fog_enabled=False, controlpoints=[friendly, enemy_mobile])
    )


def test_destination_range_rejects_enemy_mobile_position_oracle() -> None:
    enemy_mobile = _cp(blue=False, mobile=True)
    enemy_mobile.position = Point(10, 20, cast(Any, None))
    enemy_mobile.destination_in_range = lambda _point: True
    game = _game(fog_enabled=True, controlpoints=[enemy_mobile])
    game.theater.find_control_point_by_id = lambda _id: enemy_mobile

    with pytest.raises(HTTPException) as exc:
        destination_in_range(enemy_mobile.id, 10, 20, game)
    assert exc.value.status_code == 403


def test_destination_range_allows_player_owned_mobile() -> None:
    player_mobile = _cp(blue=True, mobile=True)
    player_mobile.destination_in_range = lambda _point: True
    game = _game(fog_enabled=True, controlpoints=[player_mobile])
    game.theater.terrain = SimpleNamespace(
        _ll_to_point_transformer=SimpleNamespace(transform=lambda lat, lng: (lat, lng))
    )
    game.theater.find_control_point_by_id = lambda _id: player_mobile

    assert destination_in_range(player_mobile.id, 10, 20, game) is True
