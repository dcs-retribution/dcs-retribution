"""Contract tests for the campaign intelligence store.

Covers the bounded shared-intelligence model: dated site snapshots built from
plain data, discovery vs executed-sortie refresh, idempotent same-turn
replays, the four-inactive-turn expiry boundary, destroyed tombstones, and
unknown health.
"""

from math import isclose
import pickle
from uuid import UUID, uuid4

from game.intel import (
    EXPIRY_AFTER_INACTIVE_TURNS,
    IntelStore,
    SiteHealth,
    SiteIntel,
    SiteObservation,
    UnitObservation,
)


def _known(store: IntelStore, site_id: UUID) -> SiteIntel:
    snapshot = store.known_site(site_id)
    assert snapshot is not None, f"site {site_id} unexpectedly unknown"
    return snapshot


def _unit(
    unit_id: int, alive: bool = True, health: float | None = None
) -> UnitObservation:
    return UnitObservation(
        unit_id=unit_id,
        unit_type=f"type-{unit_id}",
        alive=alive,
        health_fraction=health,
    )


def _observation(
    *units: UnitObservation,
    position: tuple[float, float] = (100.0, 200.0),
    confirmed_destroyed: bool = False,
) -> SiteObservation:
    return SiteObservation(
        position=position,
        units=tuple(units),
        confirmed_destroyed=confirmed_destroyed,
    )


def test_discovery_creates_dated_snapshot() -> None:
    store = IntelStore()
    site_id = uuid4()
    snapshot = store.report_site(site_id, _observation(_unit(1), _unit(2)), turn=7)
    assert snapshot is not None
    assert snapshot.site_id == site_id
    assert snapshot.discovered_turn == 7
    assert snapshot.last_refreshed_turn == 7
    assert snapshot.age_at(7) == 0
    assert snapshot.position == (100.0, 200.0)
    assert [u.unit_id for u in snapshot.units] == [1, 2]
    assert store.is_known(site_id)


def test_re_report_refreshes_without_duplicating() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(_unit(1)), turn=7)
    refreshed = store.report_site(site_id, _observation(_unit(1), _unit(2)), turn=9)
    assert refreshed is not None
    assert refreshed.discovered_turn == 7
    assert refreshed.last_refreshed_turn == 9
    assert [u.unit_id for u in refreshed.units] == [1, 2]
    assert len(list(store.known_sites())) == 1


def test_same_turn_replay_is_idempotent() -> None:
    store = IntelStore()
    site_id = uuid4()
    first = store.report_site(site_id, _observation(_unit(1)), turn=7)
    replay = store.report_site(site_id, _observation(_unit(1)), turn=7)
    assert first == replay
    assert replay.age_at(7) == 0


def test_stale_replay_does_not_un_age() -> None:
    # A replayed result from an earlier turn arriving after a newer refresh
    # must not roll the refresh stamp backwards.
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(_unit(1)), turn=9)
    store.report_site(site_id, _observation(_unit(1)), turn=7)
    assert _known(store, site_id).last_refreshed_turn == 9


def test_four_inactive_turn_boundary() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(_unit(1), _unit(2)), turn=10)
    # The refresh turn and the next three inactive completed turns keep it.
    for turn in (10, 11, 12, 13):
        store.expire_stale(turn)
        assert store.is_known(site_id), f"expired early at turn {turn}"
    # The fourth inactive completed turn hides the undestroyed location.
    store.expire_stale(14)
    assert not store.is_known(site_id)


def test_expiry_constant_is_four() -> None:
    assert EXPIRY_AFTER_INACTIVE_TURNS == 4


def test_sortie_refresh_of_known_site_resets_inactivity() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(_unit(1)), turn=10)
    refreshed = store.refresh_known_site(site_id, _observation(_unit(1)), turn=13)
    assert refreshed is not None
    assert refreshed.last_refreshed_turn == 13
    store.expire_stale(16)
    assert store.is_known(site_id)
    store.expire_stale(17)
    assert not store.is_known(site_id)


def test_sortie_refresh_does_not_discover_unknown_site() -> None:
    # Executed target sorties refresh already-known intel only; they are
    # distinct from discovery and must not create reports.
    store = IntelStore()
    assert store.refresh_known_site(uuid4(), _observation(_unit(1)), turn=3) is None
    assert not any(True for _ in store.known_sites())


def test_all_dead_subset_is_not_destroyed_without_confirmation() -> None:
    store = IntelStore()
    site_id = uuid4()
    snapshot = store.report_site(site_id, _observation(_unit(1, alive=False)), turn=10)

    assert not snapshot.is_destroyed
    store.expire_stale(14)
    assert not store.is_known(site_id)


def test_destroyed_tombstone_survives_expiry() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(
        site_id,
        _observation(
            _unit(1, alive=False), _unit(2, alive=False), confirmed_destroyed=True
        ),
        turn=10,
    )
    snapshot = _known(store, site_id)
    assert snapshot.is_destroyed
    assert snapshot.destroyed_turn == 10
    assert snapshot.health is SiteHealth.DESTROYED
    for turn in range(10, 40):
        store.expire_stale(turn)
    assert store.is_known(site_id)


def test_partial_destruction_still_expires() -> None:
    # Only confirmed total destruction is exempt; survivors fog again.
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(_unit(1, alive=False), _unit(2)), turn=10)
    assert _known(store, site_id).health is SiteHealth.DAMAGED
    for turn in (10, 11, 12, 13):
        store.expire_stale(turn)
    assert store.is_known(site_id)
    store.expire_stale(14)
    assert not store.is_known(site_id)


def test_later_occupation_is_not_automatically_known() -> None:
    # Snapshots are inert: once confirmed destroyed, the record keeps its
    # historical marker across turns regardless of what the campaign does.
    # Only a fresh explicit observation may replace the marker.
    store = IntelStore()
    site_id = uuid4()
    store.report_site(
        site_id,
        _observation(_unit(1, alive=False), confirmed_destroyed=True),
        turn=10,
    )
    for turn in range(10, 30):
        store.expire_stale(turn)
    assert store.is_known(site_id)
    assert _known(store, site_id).units[0].unit_id == 1
    # A later explicit report of occupation revives the record as a new
    # dated snapshot; it is never invented by ageing.
    revived = store.report_site(site_id, _observation(_unit(9)), turn=30)
    assert revived is not None
    assert not revived.is_destroyed
    assert revived.destroyed_turn is None
    assert [u.unit_id for u in revived.units] == [9]


def test_observation_replaces_snapshot_instead_of_accumulating() -> None:
    # Each observation authorizes exactly the units it lists for that site;
    # earlier snapshots are replaced, not merged with nearby units.
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(_unit(1), _unit(2)), turn=7)
    store.report_site(site_id, _observation(_unit(3)), turn=8)
    snapshot = _known(store, site_id)
    assert [u.unit_id for u in snapshot.units] == [3]


def test_missing_health_stays_unknown() -> None:
    # No telemetry means unknown health: the site is never fabricated intact
    # or destroyed from a missing sample.
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(), turn=5)
    snapshot = _known(store, site_id)
    assert snapshot.health is SiteHealth.UNKNOWN
    assert not snapshot.is_destroyed
    # Without confirmed destruction the record still ages out normally.
    for turn in (5, 6, 7, 8):
        store.expire_stale(turn)
    assert store.is_known(site_id)
    store.expire_stale(9)
    assert not store.is_known(site_id)


def test_unit_health_fraction_clamped_to_unit_interval() -> None:
    high = _unit(1, health=1.5)
    low = _unit(2, health=-0.5)
    assert high.health_fraction is not None and isclose(high.health_fraction, 1.0)
    assert low.health_fraction is not None and isclose(low.health_fraction, 0.0)


def test_health_summary_reflects_unit_liveness() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(_unit(1), _unit(2)), turn=5)
    assert _known(store, site_id).health is SiteHealth.INTACT
    store.report_site(site_id, _observation(_unit(1, alive=False), _unit(2)), turn=6)
    assert _known(store, site_id).health is SiteHealth.DAMAGED


def test_pickle_round_trip_preserves_records() -> None:
    store = IntelStore()
    destroyed = uuid4()
    store.report_site(
        destroyed,
        _observation(_unit(1, alive=False), confirmed_destroyed=True),
        turn=3,
    )
    known = uuid4()
    store.report_site(known, _observation(_unit(2, health=0.75)), turn=4)
    restored: IntelStore = pickle.loads(pickle.dumps(store))
    assert restored.known_site(destroyed) == store.known_site(destroyed)
    assert restored.known_site(known) == store.known_site(known)
    assert _known(restored, known).units[0].health_fraction == 0.75


def test_reports_are_independent_of_the_fog_setting() -> None:
    # Ageing is turn-driven and record retention is unconditional: the fog
    # setting only governs display, so there is no fog-dependent store state.
    store = IntelStore()
    assert not hasattr(store, "settings")
