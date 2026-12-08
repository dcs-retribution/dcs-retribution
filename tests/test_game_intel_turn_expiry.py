"""Turn-commit integration for intelligence expiry.

The expiry hook lives in ``Game.finish_turn`` because that is the guaranteed
once-per-turn commit owner. This test pins the ordering: expiry must evaluate
ages against the turn now completing (before the counter increments), so a
refresh stamped during this turn's results commit is age 0, not age 1.
"""

from unittest.mock import MagicMock
from uuid import UUID, uuid4

from game.game import Game
from game.intel import IntelStore, SiteIntel, SiteObservation, UnitObservation
from game.sim import GameUpdateEvents


def _known(store: IntelStore, site_id: UUID) -> SiteIntel:
    snapshot = store.known_site(site_id)
    assert snapshot is not None, f"site {site_id} unexpectedly unknown"
    return snapshot


def _bare_game_with_intel(turn: int) -> Game:
    # Game.__new__ skips heavy __init__; finish_turn only needs the pieces
    # exercised here (see tests/test_game_carcass_dedup.py for the pattern).
    game = Game.__new__(Game)
    game.turn = turn
    game.informations = []
    game.intel = IntelStore()
    game.blue = MagicMock()
    game.red = MagicMock()
    game.theater = MagicMock()
    game.theater.controlpoints = []
    # finish_turn regenerates conditions for every turn after the first;
    # weather generation is irrelevant to expiry, so stub it out.
    game.generate_conditions = lambda forced_time=None: MagicMock()  # type: ignore[method-assign]
    return game


def _report(game: Game) -> UUID:
    return game.intel.report_site(
        uuid4(),
        SiteObservation(position=(0.0, 0.0), units=(UnitObservation(1, "SA-11"),)),
        turn=game.turn,
    ).site_id


def test_refresh_in_turn_t_survives_three_inactive_commits() -> None:
    game = _bare_game_with_intel(turn=1)
    site_id = _report(game)
    # Commit of turn 1 (age 0), then commits of turns 2 and 3.
    for turn in (1, 2, 3):
        game.finish_turn(GameUpdateEvents(), skipped=True)
        assert game.turn == turn + 1
        assert game.intel.is_known(site_id), f"expired early after turn {turn}"


def test_fourth_inactive_commit_hides_undestroyed_location() -> None:
    game = _bare_game_with_intel(turn=1)
    site_id = _report(game)
    # Refresh stamped at turn 1: its own commit is age 0, commits of turns
    # 2-4 are the three inactive turns that retain knowledge, and the commit
    # of turn 5 is the fourth inactive turn that hides it again.
    for _ in range(5):
        game.finish_turn(GameUpdateEvents(), skipped=True)
    assert not game.intel.is_known(site_id)


def test_destroyed_marker_survives_turn_commits() -> None:
    game = _bare_game_with_intel(turn=1)
    site_id = game.intel.report_site(
        uuid4(),
        SiteObservation(
            position=(0.0, 0.0),
            units=(UnitObservation(1, "SA-11", alive=False),),
            confirmed_destroyed=True,
        ),
        turn=game.turn,
    ).site_id
    for _ in range(8):
        game.finish_turn(GameUpdateEvents(), skipped=True)
    assert game.intel.is_known(site_id)
    assert _known(game.intel, site_id).is_destroyed
