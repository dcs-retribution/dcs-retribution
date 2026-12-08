"""Tests for the manual search-area creation route.

The route must accept the typed role/lat/lng request and open the package
dialog with a search area of the role's fixed box size, and reject unknown
roles, non-search-area roles, and centers that cannot be represented on the
terrain with actionable errors (the position is never clamped).
"""

from types import SimpleNamespace
from typing import Any

import pytest
from dcs.mapping import LatLng, Point
from fastapi import HTTPException

from game.ato.flighttype import FlightType
from game.server.qt.routes import NewSearchAreaPackage, new_search_area_package
from game.theater.searcharea import SearchArea
from game.utils import nautical_miles


@pytest.fixture(autouse=True)
def _stub_projection(monkeypatch: pytest.MonkeyPatch) -> None:
    # The route projects the requested position through the terrain; stub
    # the projection so tests run without a real terrain.
    monkeypatch.setattr(
        "dcs.mapping.Point.from_latlng",
        lambda latlng, terrain: Point(latlng.lat * 1000, latlng.lng * 1000, terrain),
    )


def _game(center_in_bounds: bool) -> Any:
    theater = SimpleNamespace(
        terrain=SimpleNamespace(
            bounds=SimpleNamespace(point_in_rect=lambda point: center_in_bounds)
        )
    )
    coalition = SimpleNamespace(name="blue")
    return SimpleNamespace(
        theater=theater,
        coalition_for=lambda player: coalition,
    )


def _qt(captured: list[Any]) -> Any:
    return SimpleNamespace(create_new_package=captured.append)


def test_recon_role_creates_100nm_search_area() -> None:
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


def test_kicas_role_creates_50nm_search_area() -> None:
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


def test_unknown_role_is_rejected() -> None:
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


def test_non_search_area_role_is_rejected() -> None:
    captured: list[Any] = []
    with pytest.raises(HTTPException) as excinfo:
        new_search_area_package(
            NewSearchAreaPackage(role="BARCAP", lat=43.0, lng=43.0),
            game=_game(True),
            qt=_qt(captured),
        )
    assert excinfo.value.status_code == 422
    assert captured == []


def test_off_terrain_center_is_rejected_without_clamping() -> None:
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
