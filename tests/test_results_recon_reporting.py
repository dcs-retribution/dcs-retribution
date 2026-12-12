"""Results-processor integration tests for the Recon/KICAS reporting bridge
(tk dr-vcrn): reports discover/refresh intel; executed targeted sorties
refresh known sites only; unknown-alive units are never fabricated; unknown
types keep the previously reported type; replays cannot double-age.
"""

from typing import Any, cast
from types import SimpleNamespace
from uuid import UUID, uuid4

from game.debriefing import UNKNOWN_UNIT_TYPE
from game.game import Game
from game.intel import IntelStore, SiteHealth, SiteObservation, UnitObservation
from game.sim.missionresultsprocessor import MissionResultsProcessor

from tests.test_debriefing_recon_reports import SITE_A, make_debriefing


def make_processor(turn: int) -> MissionResultsProcessor:
    processor = MissionResultsProcessor.__new__(MissionResultsProcessor)
    processor.game = cast(Game, SimpleNamespace(intel=IntelStore(), turn=turn))
    return processor


def recon_payload(
    reports: list[dict[str, Any]], sorties: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    return {"recon_reporting": {"reports": reports, "targeted_sorties": sorties or []}}


def site_report(units: list[dict[str, Any]], site: UUID = SITE_A) -> dict[str, Any]:
    return {
        "site": str(site),
        "x": 1.5,
        "z": 2.5,
        "flights": ["Recon 1"],
        "units": units,
    }


def unit(
    name: str,
    alive: bool | None = None,
    health: float | None = None,
    unit_type: str | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {"name": name}
    if unit_type is not None:
        entry["type"] = unit_type
    if alive is not None:
        entry["alive"] = alive
    if health is not None:
        entry["health"] = health
    return entry


def test_report_discovers_site() -> None:
    processor = make_processor(turn=5)
    debriefing = make_debriefing(
        recon_payload(
            [
                site_report(
                    [unit("Site A radar", alive=True, health=0.75, unit_type="SA-10")]
                )
            ]
        )
    )
    processor.commit_recon_reporting(debriefing)

    intel = processor.game.intel
    site = intel.known_site(SITE_A)
    assert site is not None
    assert site.position == (1.5, 2.5)
    assert site.discovered_turn == 5
    assert site.last_refreshed_turn == 5
    assert len(site.units) == 1
    assert site.units[0].unit_id == 100
    assert site.units[0].unit_type == "SA-10"
    assert site.units[0].alive is True
    assert site.units[0].health_fraction == 0.75
    assert site.units[0].observed_turn == 5
    assert site.health is SiteHealth.INTACT


def test_report_of_destroyed_site_marks_destroyed() -> None:
    processor = make_processor(turn=3)
    debriefing = make_debriefing(
        recon_payload(
            [
                site_report(
                    [
                        unit("Site A radar", alive=False),
                        unit("Site A launcher", alive=False),
                    ]
                )
            ]
        )
    )
    processor.commit_recon_reporting(debriefing)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert site.health is SiteHealth.DESTROYED
    assert site.is_destroyed
    assert site.destroyed_turn == 3


def test_destroyed_tombstone_survives_same_debrief_sortie_and_later_refresh() -> None:
    processor = make_processor(turn=3)
    debriefing = make_debriefing(
        recon_payload(
            [
                site_report(
                    [
                        unit("Site A radar", alive=False),
                        unit("Site A launcher", alive=False),
                    ]
                )
            ],
            sorties=[
                {
                    "group": "Strike 2",
                    "site": str(SITE_A),
                    "x": 9.0,
                    "z": 8.0,
                    "units": [
                        unit("Site A radar", alive=False),
                        unit("Site A launcher", alive=False),
                    ],
                }
            ],
        )
    )
    processor.commit_recon_reporting(debriefing)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert site.is_destroyed
    assert site.destroyed_turn == 3

    # A subsequent sortie without telemetry may refresh position/freshness but
    # cannot erase confirmed history or create live occupation evidence.
    processor.game.turn = 4
    telemetryless_sortie = make_debriefing(
        recon_payload([], sorties=[{"group": "Strike 2", "site": str(SITE_A)}])
    )
    processor.commit_recon_reporting(telemetryless_sortie)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert site.is_destroyed
    assert site.destroyed_turn == 3
    processor.game.intel.expire_stale(8)
    assert processor.game.intel.known_site(SITE_A) is not None


def test_partial_dead_observation_with_unseen_sibling_is_not_destroyed() -> None:
    processor = make_processor(turn=1)
    processor.game.intel.report_site(
        SITE_A,
        SiteObservation(
            position=(1.5, 2.5),
            units=(
                UnitObservation(100, "SA-10", alive=None),
                UnitObservation(101, "SA-10", alive=None),
            ),
        ),
        turn=1,
    )
    processor.game.turn = 2
    debriefing = make_debriefing(
        recon_payload([site_report([unit("Site A radar", alive=False)])])
    )
    processor.commit_recon_reporting(debriefing)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert site.health is SiteHealth.UNKNOWN
    assert not site.is_destroyed


def test_partial_dead_observation_with_unseen_survivor_expires() -> None:
    processor = make_processor(turn=2)
    debriefing = make_debriefing(
        recon_payload([site_report([unit("Site A radar", alive=False)])])
    )
    processor.commit_recon_reporting(debriefing)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert [observed.unit_id for observed in site.units] == [100]
    assert not site.is_destroyed
    processor.game.intel.expire_stale(6)
    assert processor.game.intel.known_site(SITE_A) is None


def test_unknown_alive_unit_is_preserved_as_unknown_not_fabricated() -> None:
    processor = make_processor(turn=2)
    debriefing = make_debriefing(
        recon_payload(
            [
                site_report(
                    [
                        unit("Site A radar", health=0.5),  # health known, alive not
                        unit("Site A launcher", alive=False),
                    ]
                )
            ]
        )
    )
    processor.commit_recon_reporting(debriefing)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    # Both units are retained; the unobserved liveness remains unknown, so a
    # definite death plus unknown unit cannot establish site health.
    assert [u.unit_id for u in site.units] == [100, 101]
    assert site.units[0].alive is None
    assert site.units[0].health_fraction == 0.5
    assert site.units[0].observed_turn == 2
    assert site.units[1].alive is False
    assert site.health is SiteHealth.UNKNOWN
    assert not site.is_destroyed
    processor.game.intel.expire_stale(6)
    assert processor.game.intel.known_site(SITE_A) is None


def test_newer_unknown_alive_keeps_previous_liveness_and_observed_turn() -> None:
    processor = make_processor(turn=5)
    first = make_debriefing(
        recon_payload(
            [site_report([unit("Site A radar", alive=True, unit_type="SA-10")])]
        )
    )
    processor.commit_recon_reporting(first)

    processor.game.turn = 6
    second = make_debriefing(
        recon_payload(
            [site_report([unit("Site A radar", health=0.4, unit_type="SA-10")])]
        )
    )
    processor.commit_recon_reporting(second)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert len(site.units) == 1
    assert site.units[0].alive is True
    assert site.units[0].health_fraction == 0.4
    assert site.units[0].observed_turn == 6
    assert site.health is SiteHealth.INTACT


def test_unknown_type_keeps_previously_reported_type() -> None:
    processor = make_processor(turn=5)
    first = make_debriefing(
        recon_payload(
            [site_report([unit("Site A radar", alive=True, unit_type="SA-10")])]
        )
    )
    processor.commit_recon_reporting(first)

    processor.game.turn = 6
    second = make_debriefing(
        recon_payload(
            [
                site_report(
                    [unit("Site A radar", alive=True, unit_type=UNKNOWN_UNIT_TYPE)]
                )
            ]
        )
    )
    processor.commit_recon_reporting(second)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert site.units[0].unit_type == "SA-10"
    assert site.last_refreshed_turn == 6


def test_sortie_of_unknown_site_never_discovers() -> None:
    processor = make_processor(turn=5)
    debriefing = make_debriefing(
        recon_payload(
            [],
            sorties=[
                {
                    "group": "Recon 1",
                    "site": str(SITE_A),
                    "x": 1.5,
                    "z": 2.5,
                    "units": [unit("Site A radar", alive=True)],
                }
            ],
        )
    )
    processor.commit_recon_reporting(debriefing)
    assert processor.game.intel.known_site(SITE_A) is None


def test_sortie_confirms_destruction_for_complete_assigned_roster() -> None:
    processor = make_processor(turn=2)
    processor.game.intel.report_site(
        SITE_A,
        SiteObservation(
            position=(1.5, 2.5),
            units=(
                UnitObservation(100, "SA-10", alive=True),
                UnitObservation(101, "SA-10", alive=True),
            ),
        ),
        turn=2,
    )

    processor.game.turn = 5
    executed = make_debriefing(
        recon_payload(
            [],
            sorties=[
                {
                    "group": "Strike 2",
                    "site": str(SITE_A),
                    "units": [
                        unit("Site A radar", alive=False),
                        unit("Site A launcher", alive=False),
                    ],
                }
            ],
        )
    )
    processor.commit_recon_reporting(executed)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert site.is_destroyed
    assert site.health is SiteHealth.DESTROYED
    assert site.destroyed_turn == 5


def test_discovery_turn_destruction_keeps_reported_roster_on_replay() -> None:
    processor = make_processor(turn=5)
    debriefing = make_debriefing(
        recon_payload(
            [
                site_report(
                    [
                        unit("Site A radar", alive=True),
                        unit("Site A launcher", alive=True),
                    ]
                )
            ],
            sorties=[
                {
                    "group": "Strike 2",
                    "site": str(SITE_A),
                    "units": [
                        unit("Site A radar", alive=False),
                        unit("Site A launcher", alive=False),
                        unit("Site A unseen", alive=False),
                    ],
                }
            ],
        ),
        include_unseen=True,
    )

    processor.commit_recon_reporting(debriefing)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert site.is_destroyed
    assert site.destroyed_turn == 5
    assert {observed.unit_id for observed in site.units} == {100, 101}

    processor.commit_recon_reporting(debriefing)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert site.is_destroyed
    assert site.destroyed_turn == 5
    assert {observed.unit_id for observed in site.units} == {100, 101}


def test_previously_known_site_report_and_sortie_refreshes_sibling() -> None:
    processor = make_processor(turn=2)
    processor.commit_recon_reporting(
        make_debriefing(
            recon_payload([site_report([unit("Site A radar", alive=True)])])
        )
    )
    processor.game.turn = 5
    combined = make_debriefing(
        recon_payload(
            [site_report([unit("Site A radar", alive=True)])],
            sorties=[
                {
                    "group": "Recon 1",
                    "site": str(SITE_A),
                    "units": [
                        unit("Site A radar", alive=True),
                        unit("Site A launcher", alive=True),
                    ],
                }
            ],
        )
    )
    processor.commit_recon_reporting(combined)
    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert site.discovered_turn == 2
    assert {unit.unit_id for unit in site.units} == {100, 101}


def test_sortie_refreshes_known_site_with_end_state() -> None:
    processor = make_processor(turn=2)
    discovery = make_debriefing(
        recon_payload(
            [site_report([unit("Site A radar", alive=True, unit_type="SA-10")])]
        )
    )
    processor.commit_recon_reporting(discovery)

    processor.game.turn = 5
    executed = make_debriefing(
        recon_payload(
            [],
            sorties=[
                {
                    "group": "Strike 2",
                    "site": str(SITE_A),
                    "x": 9.0,
                    "z": 8.0,
                    "units": [unit("Site A radar", alive=False)],
                }
            ],
        )
    )
    processor.commit_recon_reporting(executed)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert site.last_refreshed_turn == 5
    assert site.position == (9.0, 8.0)
    assert site.units[0].alive is False
    assert site.health is SiteHealth.DAMAGED
    assert not site.is_destroyed
    # Refresh, not rediscovery: the original discovery turn is retained.
    assert site.discovered_turn == 2


def test_sortie_without_telemetry_does_not_restate_unit_observation_dates() -> None:
    """A minimal sortie refreshes site freshness without re-dating old units."""
    processor = make_processor(turn=2)
    discovery = make_debriefing(
        recon_payload(
            [
                site_report(
                    [unit("Site A radar", alive=True, health=0.6, unit_type="SA-10")]
                )
            ]
        )
    )
    processor.commit_recon_reporting(discovery)

    processor.game.turn = 5
    executed = make_debriefing(
        recon_payload([], sorties=[{"group": "Strike 2", "site": str(SITE_A)}])
    )
    processor.commit_recon_reporting(executed)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert site.last_refreshed_turn == 5
    assert len(site.units) == 1
    assert site.units[0].alive is True
    assert site.units[0].health_fraction == 0.6
    assert site.units[0].unit_type == "SA-10"
    assert site.units[0].observed_turn == 2
    assert site.position == (1.5, 2.5)


def test_replayed_results_cannot_double_age() -> None:
    processor = make_processor(turn=5)
    debriefing = make_debriefing(
        recon_payload([site_report([unit("Site A radar", alive=True)])])
    )
    processor.commit_recon_reporting(debriefing)
    processor.commit_recon_reporting(debriefing)

    site = processor.game.intel.known_site(SITE_A)
    assert site is not None
    assert site.last_refreshed_turn == 5
    assert site.discovered_turn == 5


def test_adjacent_unreported_site_not_revealed() -> None:
    processor = make_processor(turn=5)
    other = uuid4()
    debriefing = make_debriefing(
        recon_payload(
            [
                site_report(
                    [
                        unit("Site A radar", alive=True),
                        unit("Site A launcher", alive=True),
                    ]
                )
            ]
        )
    )
    processor.commit_recon_reporting(debriefing)
    assert processor.game.intel.known_site(SITE_A) is not None
    assert processor.game.intel.known_site(other) is None
    assert list(processor.game.intel.known_sites()) == [
        processor.game.intel.known_site(SITE_A)
    ]
