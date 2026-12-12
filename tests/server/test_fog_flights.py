from datetime import datetime
from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

from dcs.mapping import LatLng, Point

from game import fog
from game.ato.flightwaypoint import FlightWaypoint
from game.ato.flightwaypointtype import FlightWaypointType
from game.intel import IntelStore, SiteObservation
from game.server.eventstream.models import GameUpdateEventsJs
from game.server.flights.models import FlightJs
from game.server.flights.routes import get_flight, list_flights
from game.server.mapzones.models import UnculledZoneJs
from game.server.waypoints.routes import all_waypoints_for_flight, waypoints_for_flight
from game.sim import GameUpdateEvents
from game.theater.controlpoint import Player
from game.utils import meters


class _Flight(SimpleNamespace):
    def __hash__(self) -> int:  # type: ignore[override]
        return id(self)


def _game(*, fog_enabled: bool = True) -> Any:
    return SimpleNamespace(
        settings=SimpleNamespace(
            campaign_fog_of_war=fog_enabled,
            perf_culling_distance=25,
        ),
        intel=IntelStore(),
        theater=SimpleNamespace(terrain=None),
        get_culling_zones=lambda: [
            Point(4, 5, None),  # type: ignore[arg-type]
        ],
    )


def _flight(game: Any, *, known: bool, moved: bool = False) -> Any:
    site_id = uuid4()
    reported = (100.0, 200.0)
    position = Point(110.0 if moved else reported[0], reported[1], None)  # type: ignore[arg-type]
    endpoint = SimpleNamespace(
        captured=Player.RED,
        moveable=True,
        is_fob=False,
        ground_objects=[SimpleNamespace(is_naval_control_point=True, id=site_id)],
        position=position,
    )
    if known:
        game.intel.report_site(site_id, SiteObservation(position=reported), turn=1)
    waypoint = FlightWaypoint(
        "initial",
        FlightWaypointType.NAV,
        Point(*reported, None),  # type: ignore[arg-type]
        meters(0),
        "RADIO",
    )
    return _Flight(
        id=uuid4(),
        blue=Player.RED,
        departure=endpoint,
        arrival=endpoint,
        coalition=SimpleNamespace(game=game),
        flight_plan=SimpleNamespace(
            waypoints=[waypoint],
            takeoff_time=lambda: datetime(2020, 1, 1),
            tot_for_waypoint=lambda _waypoint: None,
            depart_time_for_waypoint=lambda _waypoint: None,
        ),
        state=SimpleNamespace(),
        position=lambda: Point(5, 6, None),  # type: ignore[arg-type]
        sidc=lambda: "sidc",
    )


def test_red_flight_routes_are_omitted_when_endpoint_hidden_or_moved(
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(Point, "latlng", lambda self: LatLng(self.x, self.y))
    game = _game()
    hidden = _flight(game, known=False)
    moved = _flight(game, known=True, moved=True)
    known = _flight(game, known=True)
    game.db = SimpleNamespace(flights=SimpleNamespace(get=lambda _flight_id: hidden))
    game.coalitions = [
        SimpleNamespace(
            ato=SimpleNamespace(packages=[SimpleNamespace(flights=[hidden])])
        )
    ]

    assert FlightJs.for_flight(hidden, with_waypoints=True).waypoints is None
    assert list_flights(with_waypoints=True, game=game)[0].waypoints is None
    assert get_flight(hidden.id, with_waypoints=True, game=game).waypoints is None
    assert all_waypoints_for_flight(hidden.id, game=game) == []
    assert FlightJs.for_flight(moved, with_waypoints=True).waypoints is None
    assert FlightJs.for_flight(known, with_waypoints=True).waypoints
    assert waypoints_for_flight(hidden, game) == []

    events = GameUpdateEvents()
    events.update_flight(hidden)
    streamed = GameUpdateEventsJs.from_events(events, game)
    assert streamed.updated_flights[0].waypoints is None


def test_hidden_divert_hides_red_route_but_known_divert_is_serialized(
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(Point, "latlng", lambda self: LatLng(self.x, self.y))
    game = _game()
    departure = SimpleNamespace(
        captured=Player.RED,
        moveable=False,
        is_fob=False,
        position=Point(100.0, 200.0, None),  # type: ignore[arg-type]
    )
    arrival = SimpleNamespace(
        captured=Player.RED,
        moveable=False,
        is_fob=False,
        position=Point(300.0, 400.0, None),  # type: ignore[arg-type]
    )
    divert_id = uuid4()
    divert = SimpleNamespace(
        captured=Player.RED,
        moveable=True,
        is_fob=False,
        ground_objects=[SimpleNamespace(is_naval_control_point=True, id=divert_id)],
        position=Point(500.0, 600.0, None),  # type: ignore[arg-type]
    )
    initial = FlightWaypoint(
        "initial",
        FlightWaypointType.NAV,
        Point(100.0, 200.0, None),  # type: ignore[arg-type]
        meters(0),
        "RADIO",
    )
    divert_waypoint = FlightWaypoint(
        "DIVERT",
        FlightWaypointType.DIVERT,
        Point(500.0, 600.0, None),  # type: ignore[arg-type]
        meters(0),
        "RADIO",
        control_point=cast(Any, divert),
    )
    flight = _Flight(
        id=uuid4(),
        blue=Player.RED,
        departure=departure,
        arrival=arrival,
        coalition=SimpleNamespace(game=game),
        flight_plan=SimpleNamespace(
            waypoints=[initial, divert_waypoint],
            takeoff_time=lambda: datetime(2020, 1, 1),
            tot_for_waypoint=lambda _waypoint: None,
            depart_time_for_waypoint=lambda _waypoint: None,
        ),
        state=SimpleNamespace(),
        position=lambda: Point(5, 6, None),  # type: ignore[arg-type]
        sidc=lambda: "sidc",
    )

    assert FlightJs.for_flight(cast(Any, flight), with_waypoints=True).waypoints is None
    assert waypoints_for_flight(cast(Any, flight), game) == []

    game.intel.report_site(divert_id, SiteObservation(position=(500.0, 600.0)), 1)
    known_route = FlightJs.for_flight(cast(Any, flight), with_waypoints=True).waypoints
    assert known_route is not None
    assert known_route[-1].name == "DIVERT"
    assert known_route[-1].position.lat == 500.0
    assert known_route[-1].position.lng == 600.0


def test_arrival_landing_waypoint_must_match_dated_site_position(
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(Point, "latlng", lambda self: LatLng(self.x, self.y))
    game = _game()
    departure_id = uuid4()
    arrival_id = uuid4()
    departure = SimpleNamespace(
        captured=Player.RED,
        moveable=True,
        is_fob=False,
        ground_objects=[SimpleNamespace(is_naval_control_point=True, id=departure_id)],
        position=Point(100.0, 200.0, None),  # type: ignore[arg-type]
    )
    arrival = SimpleNamespace(
        captured=Player.RED,
        moveable=True,
        is_fob=False,
        ground_objects=[SimpleNamespace(is_naval_control_point=True, id=arrival_id)],
        position=Point(300.0, 400.0, None),  # type: ignore[arg-type]
    )
    game.intel.report_site(departure_id, SiteObservation(position=(100.0, 200.0)), 1)
    game.intel.report_site(arrival_id, SiteObservation(position=(300.0, 400.0)), 1)
    initial = FlightWaypoint(
        "initial",
        FlightWaypointType.NAV,
        Point(100.0, 200.0, cast(Any, None)),
        meters(0),
        "RADIO",
    )
    landing = FlightWaypoint(
        "LANDING",
        FlightWaypointType.LANDING_POINT,
        Point(500.0, 600.0, cast(Any, None)),
        meters(0),
        "RADIO",
    )
    trailing = FlightWaypoint(
        "post-landing",
        FlightWaypointType.NAV,
        Point(700.0, 800.0, cast(Any, None)),
        meters(0),
        "RADIO",
    )
    flight = _Flight(
        blue=Player.RED,
        departure=departure,
        arrival=arrival,
        flight_plan=SimpleNamespace(waypoints=[initial, landing, trailing]),
    )

    assert not fog.flight_route_visible(game, cast(Any, flight))

    landing.position = Point(300.0, 400.0, None)  # type: ignore[arg-type]
    assert fog.flight_route_visible(game, cast(Any, flight))


def test_friendly_flights_and_fog_off_keep_routes(monkeypatch: Any) -> None:
    monkeypatch.setattr(Point, "latlng", lambda self: LatLng(self.x, self.y))
    fogged = _game()
    red_flight = _flight(fogged, known=False)
    friendly = cast(Any, SimpleNamespace(**vars(red_flight)))
    friendly.blue = Player.BLUE
    assert FlightJs.for_flight(friendly, with_waypoints=True).waypoints

    unfogged = _game(fog_enabled=False)
    assert FlightJs.for_flight(
        _flight(unfogged, known=False), with_waypoints=True
    ).waypoints


def test_neutral_mobile_control_point_is_visible_under_fog() -> None:
    game = _game()
    neutral = SimpleNamespace(
        captured=Player.NEUTRAL,
        is_fob=False,
        moveable=True,
        ground_objects=[],
    )
    assert fog.player_visible_control_point(game, cast(Any, neutral))
    neutral.moveable = False
    assert fog.player_visible_control_point(game, cast(Any, neutral))


def test_culling_zones_are_omitted_only_from_fogged_player_projection(
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(Point, "latlng", lambda self: LatLng(self.x, self.y))
    assert UnculledZoneJs.from_game(_game()) == []
    assert len(UnculledZoneJs.from_game(_game(fog_enabled=False))) == 1
