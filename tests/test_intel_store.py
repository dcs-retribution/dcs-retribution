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
    unit_id: int, alive: bool | None = True, health: float | None = None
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


def test_older_live_report_cannot_revive_confirmed_destroyed_site() -> None:
    store = IntelStore()
    site_id = uuid4()
    live = _observation(_unit(1))
    store.report_site(site_id, live, turn=3)
    destroyed = SiteObservation(
        position=live.position,
        units=(UnitObservation(1, "Tank", alive=False),),
        confirmed_destroyed=True,
    )
    confirmed = store.report_site(site_id, destroyed, turn=4)

    assert store.report_site(site_id, live, turn=3) == confirmed
    assert store.refresh_known_site(site_id, live, turn=3) == confirmed
    assert _known(store, site_id).destroyed_turn == 4


def test_same_turn_live_replay_cannot_reverse_confirmed_destruction() -> None:
    store = IntelStore()
    site_id = uuid4()
    live = _observation(_unit(1), _unit(2))
    store.report_site(site_id, live, turn=8)
    destroyed = _observation(
        _unit(1, alive=False), _unit(2, alive=False), confirmed_destroyed=True
    )
    confirmed = store.report_site(site_id, destroyed, turn=8)

    replay = store.report_site(site_id, _observation(_unit(1)), turn=8)

    assert replay.is_destroyed
    assert replay.destroyed_turn == 8
    assert replay.units == confirmed.units


def test_later_turn_live_report_can_reoccupy_destroyed_site() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(
        site_id, _observation(_unit(1, alive=False), confirmed_destroyed=True), turn=8
    )

    revived = store.report_site(site_id, _observation(_unit(9)), turn=9)

    assert not revived.is_destroyed
    assert revived.destroyed_turn is None
    assert [unit.unit_id for unit in revived.units] == [9]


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


def test_dead_observation_with_unknown_sibling_is_not_destroyed() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(
        site_id,
        _observation(_unit(1, alive=False), _unit(2, alive=None)),
        turn=10,
    )

    assert _known(store, site_id).health is SiteHealth.UNKNOWN
    assert not _known(store, site_id).is_destroyed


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


def test_partial_observation_merges_by_unit_id_and_preserves_omitted_dates() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(
        site_id,
        _observation(_unit(1, health=0.8), _unit(2, alive=False)),
        turn=7,
    )
    store.report_site(site_id, _observation(_unit(1, health=0.5)), turn=8)

    snapshot = _known(store, site_id)
    assert [(unit.unit_id, unit.observed_turn) for unit in snapshot.units] == [
        (1, 8),
        (2, 7),
    ]
    assert snapshot.units[0].health_fraction == 0.5
    assert snapshot.units[1].alive is False

    # Saved campaign state retains the merged evidence and per-unit dates.
    restored: IntelStore = pickle.loads(pickle.dumps(store))
    assert _known(restored, site_id) == snapshot

    # Replaying the partial observation cannot add duplicates or regress B.
    store.report_site(site_id, _observation(_unit(1, health=0.5)), turn=8)
    replayed = _known(store, site_id)
    assert replayed == snapshot
    assert len(replayed.units) == 2


def test_new_liveness_without_health_clears_previous_fraction() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(_unit(1, health=0.8)), turn=7)
    store.report_site(site_id, _observation(_unit(1, alive=True)), turn=8)

    unit = _known(store, site_id).units[0]
    assert unit.alive is True
    assert unit.health_fraction is None
    assert unit.observed_turn == 8


def test_unmeasured_unit_keeps_previous_evidence_and_date() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(_unit(1, health=0.8)), turn=7)
    store.report_site(site_id, _observation(_unit(1, alive=None)), turn=8)

    unit = _known(store, site_id).units[0]
    assert unit.alive is True
    assert unit.health_fraction == 0.8
    assert unit.observed_turn == 7


def test_new_death_without_health_does_not_reuse_previous_fraction() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(_unit(1, health=0.8)), turn=7)
    store.report_site(site_id, _observation(_unit(1, alive=False)), turn=8)

    unit = _known(store, site_id).units[0]
    assert unit.alive is False
    assert unit.health_fraction is None
    assert unit.observed_turn == 8


def test_health_only_merge_does_not_make_old_death_block_live_evidence() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(
        site_id,
        _observation(_unit(1, alive=False), _unit(2, alive=True)),
        turn=7,
    )
    store.report_site(site_id, _observation(_unit(1, alive=None, health=0.4)), turn=8)

    snapshot = store.report_site(
        site_id, _observation(_unit(1, alive=True, health=0.6)), turn=8
    )

    unit_a, unit_b = snapshot.units
    assert unit_a.alive is True
    assert unit_a.health_fraction == 0.6
    assert unit_a.observed_turn == 8
    assert unit_b.alive is True
    assert unit_b.observed_turn == 7
    assert not snapshot.is_destroyed


def test_same_turn_live_replay_cannot_reverse_per_unit_death() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(_unit(1, health=0.8), _unit(2)), turn=7)
    store.report_site(site_id, _observation(_unit(1, alive=False)), turn=7)

    replay = store.report_site(site_id, _observation(_unit(1, health=0.8)), turn=7)

    assert replay is not None
    unit_a, unit_b = replay.units
    assert unit_a.alive is False
    assert unit_a.health_fraction is None
    assert unit_a.observed_turn == 7
    assert unit_b.alive is True
    assert unit_b.observed_turn == 7
    assert not replay.is_destroyed

    later = store.report_site(site_id, _observation(_unit(1, health=0.6)), turn=8)
    assert later is not None
    unit = later.units[0]
    assert unit.alive is True
    assert unit.health_fraction == 0.6
    assert unit.observed_turn == 8


def test_legacy_pickle_infers_liveness_date_and_protects_same_turn_death() -> None:
    store = IntelStore()
    site_id = uuid4()
    store.report_site(site_id, _observation(_unit(1, alive=False)), turn=7)

    # Simulate a save written before UnitIntel gained alive_observed_turn.
    legacy_unit = _known(store, site_id).units[0]
    del vars(legacy_unit)["alive_observed_turn"]
    restored: IntelStore = pickle.loads(pickle.dumps(store))
    legacy_unit = _known(restored, site_id).units[0]
    assert "alive_observed_turn" not in vars(legacy_unit)

    # A health-only observation must preserve the inferred liveness date.
    restored.report_site(
        site_id, _observation(_unit(1, alive=None, health=0.4)), turn=7
    )
    same_turn_replay = restored.report_site(
        site_id, _observation(_unit(1, alive=True, health=0.6)), turn=7
    )
    assert same_turn_replay.units[0].alive is False
    assert same_turn_replay.units[0].health_fraction == 0.4
    assert same_turn_replay.units[0].alive_observed_turn == 7

    next_turn = restored.report_site(
        site_id, _observation(_unit(1, alive=True, health=0.6)), turn=8
    )
    assert next_turn.units[0].alive is True
    assert next_turn.units[0].alive_observed_turn == 8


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
    assert _known(restored, destroyed).health is SiteHealth.DESTROYED
    assert restored.known_site(known) == store.known_site(known)
    assert _known(restored, known).units[0].health_fraction == 0.75


def test_reports_are_independent_of_the_fog_setting() -> None:
    # Ageing is turn-driven and record retention is unconditional: the fog
    # setting only governs display, so there is no fog-dependent store state.
    store = IntelStore()
    assert not hasattr(store, "settings")
