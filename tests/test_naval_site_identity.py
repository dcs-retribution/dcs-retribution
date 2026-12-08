from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from uuid import uuid4

from dcs.mapping import LatLng, Point

from game import fog
from game.game import Game
from game.sidc import SeaSurfaceEntity, StandardIdentity, SymbolSet
from game.intel import IntelStore
from game.missiongenerator.reportingmetadata import ReportingMetadataGenerator
from game.server.controlpoints.models import ControlPointJs
from game.server.tgos.models import TgoJs
from game.sim.missionresultsprocessor import MissionResultsProcessor
from game.theater.player import Player
from tests.test_debriefing_recon_reports import SITE_A, make_debriefing
from tests.test_results_recon_reporting import recon_payload, site_report, unit


def make_naval_control_point(site_id: Any) -> Any:
    naval_tgo = SimpleNamespace(id=site_id, is_naval_control_point=True)
    control_point = SimpleNamespace(
        id=uuid4(),
        name="Enemy fleet",
        captured=Player.RED,
        moveable=True,
        position=Point(10.0, 20.0, cast(Any, None)),
        target_position=Point(30.0, 40.0, cast(Any, None)),
        ground_objects=[naval_tgo],
        sidc=lambda: "100",
    )
    naval_tgo.control_point = control_point
    return control_point


def make_game() -> Any:
    return SimpleNamespace(
        settings=SimpleNamespace(campaign_fog_of_war=True),
        intel=IntelStore(),
        turn=3,
        theater=SimpleNamespace(terrain=None, controlpoints=[]),
    )


def test_naval_report_identity_reaches_debrief_results_and_snapshot(
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr("dcs.mapping.Point.latlng", lambda self: LatLng(self.x, self.y))
    cp = make_naval_control_point(SITE_A)
    game = make_game()

    # The generated report key comes from the owned naval TGO, not the CP API id.
    unit_mapping = SimpleNamespace(
        theater_unit=SimpleNamespace(
            ground_object=SimpleNamespace(
                id=SITE_A,
                is_friendly=lambda to_player: False,
                position=Point(10.0, 20.0, cast(Any, None)),
            ),
            unit_type=None,
            id=100,
            name="Fleet unit",
            type=SimpleNamespace(id="Destroyer"),
            is_anti_air=False,
        ),
        dcs_unit=SimpleNamespace(name="Fleet unit", id=100),
    )
    generator = ReportingMetadataGenerator.__new__(ReportingMetadataGenerator)
    generator.unit_map = cast(
        Any, SimpleNamespace(theater_objects={"unit": unit_mapping})
    )
    generator.sites = {}
    generator._collect_sites()
    assert list(generator.sites) == [SITE_A]
    assert cp.id != SITE_A

    report = make_debriefing(
        recon_payload(
            [
                site_report(
                    [unit("Site A radar", alive=True, health=0.5, unit_type="SA-10")]
                )
            ]
        )
    )
    processor = MissionResultsProcessor.__new__(MissionResultsProcessor)
    processor.game = cast(Game, SimpleNamespace(intel=game.intel, turn=3))
    processor.commit_recon_reporting(report)
    assert game.intel.known_site(cp.id) is None
    known = game.intel.known_site(SITE_A)
    assert known is not None
    assert known.position == (1.5, 2.5)

    cp_js = ControlPointJs.for_control_point_in_game(cp, game)
    assert cp_js is not None
    assert cp_js.id == cp.id
    assert (cp_js.position.lat, cp_js.position.lng) == (1.5, 2.5)
    assert cp_js.destination is None

    # The TGO API identity is unchanged and its serialized state is the same
    # dated intel snapshot, not the current campaign position.
    tgo = SimpleNamespace(
        id=SITE_A,
        control_point=cp,
        name="Enemy fleet",
        category="naval",
        standard_identity=StandardIdentity.HOSTILE_FAKER,
        symbol_set_and_entity=(
            SymbolSet.SEA_SURFACE,
            SeaSurfaceEntity.SURFACE_COMBATANT_LINE,
        ),
        groups=[],
        position=Point(900.0, 800.0, cast(Any, None)),
        is_dead=False,
        sidc=lambda: "100",
    )
    tgo_js = TgoJs.for_tgo_in_game(cast(Any, tgo), game)
    assert tgo_js is not None
    assert tgo_js.id == SITE_A
    assert (tgo_js.position.lat, tgo_js.position.lng) == (1.5, 2.5)

    # A known-target sortie refreshes the existing key; it cannot seed the CP id.
    game.turn = 5
    refresh = make_debriefing(
        recon_payload(
            [],
            sorties=[{"group": "Strike 2", "site": str(SITE_A)}],
        )
    )
    processor.game.turn = 5
    processor.commit_recon_reporting(refresh)
    refreshed = game.intel.known_site(SITE_A)
    assert refreshed is not None
    assert refreshed.last_refreshed_turn == 5
    assert refreshed.position == (1.5, 2.5)
    assert refreshed.units[0].health_fraction == 0.5
    assert game.intel.known_site(cp.id) is None
    assert fog.control_point_site_id(cp) == SITE_A
