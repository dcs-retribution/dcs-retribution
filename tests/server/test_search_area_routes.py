"""Tests for the manual search-area creation route.

The route must accept the typed role/lat/lng request and open the package
dialog with a search area of the role's fixed box size, and reject unknown
roles, non-search-area roles, and centers that cannot be represented on the
terrain with actionable errors (the position is never clamped).
"""

from types import SimpleNamespace
from typing import Any, cast

import pytest
from dcs.mapping import LatLng, Point
from dcs.terrain.syria import Syria
from fastapi import HTTPException

from game import Game
from game.ato.flighttype import FlightType
from game.server.qt.routes import NewSearchAreaPackage, new_search_area_package
from game.theater.searcharea import SearchArea, manual_search_area
from game.utils import nautical_miles


@pytest.fixture
def _stub_projection(monkeypatch: pytest.MonkeyPatch) -> None:
    # The route projects the requested position through the terrain; stub
    # the projection so tests run without a real terrain.
    monkeypatch.setattr(
        "dcs.mapping.Point.from_latlng",
        lambda latlng, terrain: Point(latlng.lat * 1000, latlng.lng * 1000, terrain),
    )


def _game(center_in_bounds: bool) -> Any:
    if center_in_bounds:
        bounds = SimpleNamespace(
            bottom=-1000000, top=1000000, left=-1000000, right=1000000
        )
    else:
        bounds = SimpleNamespace(bottom=-100, top=100, left=-100, right=100)
    theater = SimpleNamespace(terrain=SimpleNamespace(bounds=bounds))
    coalition = SimpleNamespace(name="blue")
    return SimpleNamespace(
        theater=theater,
        coalition_for=lambda player: coalition,
    )


def _qt(captured: list[Any]) -> Any:
    return SimpleNamespace(create_new_package=captured.append)


@pytest.mark.parametrize(
    ("role", "size_nm"),
    [("Recon", 100), ("KICAS", 50)],
)
def test_syria_golan_route_accepts_center_and_role_size(
    role: str, size_nm: int
) -> None:
    terrain = Syria()
    position = LatLng(33.0, 35.75)
    projected = Point.from_latlng(position, terrain)
    bounds = terrain.bounds
    captured: list[Any] = []
    game = SimpleNamespace(
        theater=SimpleNamespace(terrain=terrain),
        coalition_for=lambda player: SimpleNamespace(name="blue"),
    )

    # This is the original rejection: Syria stores reversed x endpoints, so
    # point_in_rect rejects this geographically bounded Golan center.
    assert not bounds.point_in_rect(projected)
    assert (
        min(bounds.bottom, bounds.top) <= projected.x <= max(bounds.bottom, bounds.top)
    )
    assert (
        min(bounds.left, bounds.right) <= projected.y <= max(bounds.left, bounds.right)
    )

    new_search_area_package(
        NewSearchAreaPackage(role=role, lat=position.lat, lng=position.lng),
        game=cast(Game, game),
        qt=_qt(captured),
    )

    assert len(captured) == 1
    area = captured[0]
    assert isinstance(area, SearchArea)
    assert area.role is FlightType.from_name(role)
    assert area.position.x == pytest.approx(projected.x)
    assert area.position.y == pytest.approx(projected.y)
    assert area.width == nautical_miles(size_nm)
    assert area.length == nautical_miles(size_nm)


def test_syria_route_rejects_genuinely_out_of_bounds_coordinate() -> None:
    terrain = Syria()
    position = LatLng(0.0, 0.0)
    projected = Point.from_latlng(position, terrain)
    bounds = terrain.bounds
    assert not (
        min(bounds.bottom, bounds.top) <= projected.x <= max(bounds.bottom, bounds.top)
        and min(bounds.left, bounds.right)
        <= projected.y
        <= max(bounds.left, bounds.right)
    )

    captured: list[Any] = []
    game = SimpleNamespace(
        theater=SimpleNamespace(terrain=terrain),
        coalition_for=lambda player: SimpleNamespace(name="blue"),
    )
    with pytest.raises(HTTPException) as excinfo:
        new_search_area_package(
            NewSearchAreaPackage(role="Recon", lat=position.lat, lng=position.lng),
            game=cast(Game, game),
            qt=_qt(captured),
        )
    assert excinfo.value.status_code == 422
    assert "terrain" in excinfo.value.detail
    assert captured == []


def test_recon_role_creates_100nm_search_area(_stub_projection: None) -> None:
    captured: list[Any] = []
    new_search_area_package(
        NewSearchAreaPackage(role="Recon", lat=43.0, lng=43.0),
        game=_game(True),
        qt=_qt(captured),
    )
    assert len(captured) == 1
    area = captured[0]
    assert isinstance(area, SearchArea)
    assert area.role is FlightType.RECON
    assert area.width == nautical_miles(100)
    assert area.length == nautical_miles(100)
    assert area.position.x == pytest.approx(43000)
    assert area.position.y == pytest.approx(43000)


def test_kicas_role_creates_50nm_search_area(_stub_projection: None) -> None:
    captured: list[Any] = []
    new_search_area_package(
        NewSearchAreaPackage(role="KICAS", lat=12.0, lng=-5.0),
        game=_game(True),
        qt=_qt(captured),
    )
    assert len(captured) == 1
    area = captured[0]
    assert isinstance(area, SearchArea)
    assert area.role is FlightType.KICAS
    assert area.width == nautical_miles(50)
    assert area.length == nautical_miles(50)


def test_unknown_role_is_rejected(_stub_projection: None) -> None:
    captured: list[Any] = []
    with pytest.raises(HTTPException) as excinfo:
        new_search_area_package(
            NewSearchAreaPackage(role="Owlbear", lat=43.0, lng=43.0),
            game=_game(True),
            qt=_qt(captured),
        )
    assert excinfo.value.status_code == 422
    assert "Recon" in excinfo.value.detail
    assert captured == []


def test_non_search_area_role_is_rejected(_stub_projection: None) -> None:
    captured: list[Any] = []
    with pytest.raises(HTTPException) as excinfo:
        new_search_area_package(
            NewSearchAreaPackage(role="BARCAP", lat=43.0, lng=43.0),
            game=_game(True),
            qt=_qt(captured),
        )
    assert excinfo.value.status_code == 422
    assert captured == []


def test_off_terrain_center_is_rejected_without_clamping(
    _stub_projection: None,
) -> None:
    captured: list[Any] = []
    with pytest.raises(HTTPException) as excinfo:
        new_search_area_package(
            NewSearchAreaPackage(role="Recon", lat=43.0, lng=43.0),
            game=_game(False),
            qt=_qt(captured),
        )
    assert excinfo.value.status_code == 422
    assert "terrain" in excinfo.value.detail
    assert captured == []
