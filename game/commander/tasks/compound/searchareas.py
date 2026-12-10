from __future__ import annotations

from collections.abc import Iterator

from game.commander.tasks.primitive.searcharea import PlanKicas, PlanRecon
from game.commander.theaterstate import TheaterState
from game.htn import CompoundTask, Method


class PlanSearchAreas(CompoundTask[TheaterState]):
    def each_valid_method(self, state: TheaterState) -> Iterator[Method[TheaterState]]:
        for target in state.kicas_areas:
            yield [PlanKicas(target)]
        for target in state.recon_areas:
            yield [PlanRecon(target)]
