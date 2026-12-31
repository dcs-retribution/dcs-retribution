from __future__ import annotations

import logging
import random
from typing import Optional, TYPE_CHECKING

from dcs.country import Country

from game.squadrons import Squadron
from game.squadrons.squadrondef import SquadronDef
from .campaignairwingconfig import CampaignAirWingConfig, SquadronConfig
from ..ato.flighttype import FlightType
from ..dcs.aircrafttype import AircraftType
from ..dcs.countries import CJTF_PREFIX, country_with_name
from ..theater import ControlPoint

if TYPE_CHECKING:
    from game import Game
    from game.coalition import Coalition


def config_country(config: SquadronConfig) -> Optional[Country]:
    if config.country is None:
        return None
    # A pin is a real nation; a CJTF country could land on both coalitions.
    if config.country.startswith(CJTF_PREFIX):
        raise ValueError(f"Squadron country {config.country!r} is not a nation")
    try:
        return country_with_name(config.country)
    except KeyError as ex:
        raise ValueError(
            f"Squadron country {config.country!r} is not a DCS country name"
        ) from ex


class DefaultSquadronAssigner:
    def __init__(
        self, config: CampaignAirWingConfig, game: Game, coalition: Coalition
    ) -> None:
        self.config = config
        self.game = game
        self.coalition = coalition
        self.air_wing = coalition.air_wing
        self.blocked_country_ids = self.countries_taken_by_opponent()

    def countries_taken_by_opponent(self) -> set[int]:
        """Nations this side cannot spawn under, as CountryAssigner resolves them.

        Each side's faction country is exclusive to it. Blue registers its squadron
        countries first, so red cannot use those either. Blue's air wing is assigned
        before red's, so its squadron countries are known here.
        """
        opponent = self.coalition.opponent
        blocked = {opponent.faction.country.id}
        if not self.coalition.player.is_blue:
            blocked.update(s.country.id for s in opponent.air_wing.iter_squadrons())
        return blocked

    def assign(self) -> None:
        for control_point in self.game.theater.control_points_for(
            self.coalition.player
        ):
            for squadron_config in self.config.by_location[control_point]:
                pinned = config_country(squadron_config)
                if pinned is not None and pinned.id in self.blocked_country_ids:
                    logging.warning(
                        "%s squadron at %s is pinned to %s, which the other side "
                        "already uses; ignoring the pin",
                        self.coalition.faction.name,
                        control_point,
                        pinned.name,
                    )
                squadron_def = self.override_squadron_defaults(
                    self.find_squadron_for(squadron_config, control_point),
                    squadron_config,
                )

                if squadron_def is None:
                    logging.info(
                        f"{self.coalition.faction.name} has no aircraft compatible "
                        f"with {squadron_config.primary} at {control_point}"
                    )
                    continue

                squadron = Squadron.create_from(
                    squadron_def,
                    squadron_config.primary,
                    squadron_config.max_size,
                    control_point,
                    self.coalition,
                    self.game,
                )
                squadron.set_auto_assignable_mission_types(
                    squadron_config.auto_assignable
                )
                self.air_wing.add_squadron(squadron)

    def usable_pin(self, config: SquadronConfig) -> Optional[Country]:
        """The campaign's country pin, unless the other side already uses it."""
        pinned = config_country(config)
        if pinned is None or pinned.id in self.blocked_country_ids:
            return None
        return pinned

    def nation_preference(self, config: SquadronConfig) -> list[Country]:
        pinned = self.usable_pin(config)
        if pinned is not None:
            return [pinned]
        faction = self.coalition.faction
        if not faction.country.name.startswith(CJTF_PREFIX):
            # Game.sanitize_sides moved this faction onto a real nation; its
            # squadrons belong to that nation now.
            return []
        return [
            c
            for c in faction.squadron_countries
            if c.id not in self.blocked_country_ids
        ]

    def generated_country(self, config: SquadronConfig) -> Country:
        """The first usable preferred nation, else the faction country."""
        return next(
            iter(self.nation_preference(config)), self.coalition.faction.country
        )

    def prefer_nations(
        self, choices: list[SquadronDef], config: SquadronConfig
    ) -> list[SquadronDef]:
        """The choices from the first preferred nation that has any.

        A pinned country allows only that nation. Otherwise, with no listed nation
        available, every choice stays eligible. Nations the other side already uses
        are skipped: units there would spawn under the faction country and lose the
        nation's voiceover.
        """
        nations = self.nation_preference(config)
        for nation in nations:
            matching = [s for s in choices if s.country.id == nation.id]
            if matching:
                return matching
        if self.usable_pin(config) is not None:
            return []
        return choices

    def find_squadron_for(
        self, config: SquadronConfig, control_point: ControlPoint
    ) -> Optional[SquadronDef]:
        for preferred_aircraft in config.aircraft:
            squadron_def = self.find_preferred_squadron(
                preferred_aircraft, config, control_point
            )
            if squadron_def is not None:
                return squadron_def

        # If we didn't find any of the preferred types we should use any squadron
        # compatible with the primary task.
        squadron_def = self.find_squadron_for_task(config, control_point)
        if squadron_def is not None:
            return squadron_def

        # If we can't find any squadron matching the requirement, we should
        # create one.
        return self.air_wing.squadron_def_generator.generate_for_task(
            config.primary, control_point, self.generated_country(config)
        )

    def find_preferred_squadron(
        self,
        preferred_aircraft: str,
        config: SquadronConfig,
        control_point: ControlPoint,
    ) -> Optional[SquadronDef]:
        aircraft_type = config.aircraft_type
        task = config.primary
        # Attempt to find a squadron with the name in the request.
        squadron_def = self.find_squadron_by_name(
            preferred_aircraft, task, control_point
        )
        if squadron_def is not None:
            return squadron_def

        # If the name didn't match a squadron available to this coalition, try to find
        # an aircraft with the matching name that meets the requirements.
        try:
            aircraft = AircraftType.named(aircraft_type or preferred_aircraft)
        except KeyError:
            logging.warning(
                "%s is neither a compatible squadron or a known aircraft type, "
                "ignoring",
                preferred_aircraft,
            )
            return None

        if aircraft not in self.coalition.faction.all_aircrafts:
            return None

        squadron_def = self.find_squadron_for_airframe(aircraft, config, control_point)
        if squadron_def is not None and (
            squadron_def.livery is not None or squadron_def.livery_set is not None
        ):
            return squadron_def

        # No premade squadron available for this aircraft that meets the requirements,
        # so generate one if possible.
        return self.air_wing.squadron_def_generator.generate_for_aircraft(
            aircraft, self.generated_country(config)
        )

    @staticmethod
    def squadron_compatible_with(
        squadron: SquadronDef,
        task: FlightType,
        control_point: ControlPoint,
        ignore_base_preference: bool = False,
    ) -> bool:
        if ignore_base_preference:
            return control_point.can_operate(squadron.aircraft)
        return squadron.operates_from(control_point) and squadron.capable_of(task)

    def find_squadron_for_airframe(
        self,
        aircraft: AircraftType,
        config: SquadronConfig,
        control_point: ControlPoint,
    ) -> Optional[SquadronDef]:
        choices = []
        for squadron in self.air_wing.squadron_defs[aircraft]:
            if not squadron.claimed and self.squadron_compatible_with(
                squadron, config.primary, control_point
            ):
                choices.append(squadron)
        choices = self.prefer_nations(choices, config)
        if choices:
            return random.choice(choices)
        return None

    def find_squadron_by_name(
        self, name: str, task: FlightType, control_point: ControlPoint
    ) -> Optional[SquadronDef]:
        for squadrons in self.air_wing.squadron_defs.values():
            for squadron in squadrons:
                if (
                    not squadron.claimed
                    and squadron.name == name
                    and self.squadron_compatible_with(
                        squadron, task, control_point, ignore_base_preference=True
                    )
                ):
                    return squadron
        return None

    def find_squadron_for_task(
        self, config: SquadronConfig, control_point: ControlPoint
    ) -> Optional[SquadronDef]:
        choices = [
            squadron
            for squadrons in self.air_wing.squadron_defs.values()
            for squadron in squadrons
            if not squadron.claimed
            and self.squadron_compatible_with(squadron, config.primary, control_point)
        ]
        choices = self.prefer_nations(choices, config)
        return choices[0] if choices else None

    def override_squadron_defaults(
        self, squadron_def: Optional[SquadronDef], config: SquadronConfig
    ) -> Optional[SquadronDef]:
        if squadron_def is None:
            return None

        if config.name is not None:
            squadron_def.name = config.name
        if config.nickname is not None:
            squadron_def.nickname = config.nickname
        if config.female_pilot_percentage is not None:
            squadron_def.female_pilot_percentage = config.female_pilot_percentage
        country = self.usable_pin(config)
        if country is not None:
            squadron_def.country = country

        return squadron_def
