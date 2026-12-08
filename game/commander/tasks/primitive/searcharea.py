from __future__ import annotations

from dataclasses import dataclass

from game.ato.flighttype import FlightType
from game.commander.tasks.packageplanningtask import PackagePlanningTask
from game.commander.theaterstate import TheaterState
from game.theater import SearchArea


@dataclass
class PlanRecon(PackagePlanningTask[SearchArea]):
    def preconditions_met(self, state: TheaterState) -> bool:
        if self.target not in state.recon_areas:
            return False
        return super().preconditions_met(state)

    def apply_effects(self, state: TheaterState) -> None:
        state.recon_areas.remove(self.target)
        super().apply_effects(state)

    def propose_flights(self) -> None:
        # A single two-ship flight led by a player. Recon and KICAS flights
        # require a client slot; the planner omits the mission if none can be
        # reserved. No escorts and no automatic engagement tasks: the player
        # controls engagement decisions.
        self.propose_flight(FlightType.RECON, 2)


@dataclass
class PlanKicas(PackagePlanningTask[SearchArea]):
    def preconditions_met(self, state: TheaterState) -> bool:
        if self.target not in state.kicas_areas:
            return False
        return super().preconditions_met(state)

    def apply_effects(self, state: TheaterState) -> None:
        state.kicas_areas.remove(self.target)
        super().apply_effects(state)

    def propose_flights(self) -> None:
        self.propose_flight(FlightType.KICAS, 2)
