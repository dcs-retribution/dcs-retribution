from __future__ import annotations

from dataclasses import dataclass

from game.ato.flighttype import FlightType
from game.commander.missionproposals import EscortType
from game.commander.tasks.packageplanningtask import PackagePlanningTask
from game.commander.theaterstate import TheaterState
from game.theater.theatergroundobject import MotorpoolGroundObject


@dataclass
class PlanMotorpoolAttack(PackagePlanningTask[MotorpoolGroundObject]):
    """Plans a strike or BAI package (with escorts) against an enemy motorpool
    depot, destroying parked reserve armor so the owner must repurchase it.

    The motorpool's groups are populated ephemerally at mission generation *after*
    planning (see MotorpoolPopulator), so flight sizing is derived from the
    shared-cap projection carried in ``TheaterState.motorpool_targets`` rather
    than the stale ``alive_unit_count``.
    """

    #: BAI is the doctrinal primary (parked ground forces, not in contact); STRIKE
    #: is the fallback so the package can still form when no BAI-capable aircraft
    #: are available. Both match what the manual planner offers for a motorpool.
    task: FlightType

    #: The projected vehicle count captured from ``TheaterState.motorpool_targets``
    #: while checking preconditions, so flight sizing sees the same planning-pass
    #: snapshot that target selection used instead of recomputing the projection.
    #: Reset at the start of every precondition check so a retried task instance
    #: never keeps a stale count. Flights proposed without a precondition pass
    #: fall back to a fresh projection.
    projected_unit_count: int = 0

    def preconditions_met(self, state: TheaterState) -> bool:
        # Reset any count captured by an earlier precondition pass so a retried
        # task instance never sizes flights from a stale planning state.
        self.projected_unit_count = 0
        projected = state.motorpool_targets.get(self.target, 0)
        if projected <= 0:
            return False
        self.projected_unit_count = projected
        if not self.target_area_preconditions_met(state):
            return False
        return super().preconditions_met(state)

    def apply_effects(self, state: TheaterState) -> None:
        del state.motorpool_targets[self.target]
        super().apply_effects(state)

    def propose_flights(self) -> None:
        target_count = self.projected_unit_count or self._rendered_unit_count()
        if self.task is FlightType.BAI:
            self.propose_flight(FlightType.BAI, min(4, (target_count // 4) + 1))
        else:
            self.propose_flight(
                FlightType.STRIKE,
                min(4, (target_count // 2) + target_count % 2),
            )
            if (
                self.target.control_point.coalition.game.settings.autoplan_tankers_for_strike
            ):
                self.propose_flight(FlightType.REFUELING, 1, EscortType.Refuel)
        self.propose_common_escorts()

    def _rendered_unit_count(self) -> int:
        """Fallback projection of how many vehicles this motorpool will render
        this turn (0 when nothing will spawn, so the planner proposes no attack
        flight). Only used when flights are proposed without running the
        precondition pass; the planning pass reads the count from the state."""
        settings = self.target.control_point.coalition.game.settings
        cap = settings.motorpool_spawn_cap
        if cap <= 0 or not settings.motorpool_enabled:
            return 0
        from game.missiongenerator.motorpoolpopulator import projected_motorpool_count

        return projected_motorpool_count(self.target, cap)
