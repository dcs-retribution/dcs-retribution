"""Per-flight DTC cartridge choices.

Pickled with the :class:`Flight`: the Edit Flight dialog writes it and the next
mission generation reads it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from game.settings.settings import DtcCartridgeLoading


@dataclass
class DtcOptions:
    """What this flight's cartridge carries and how it is loaded.

    A section that is off is left out or written empty.
    """

    #: None follows the campaign-wide ``dtc_cartridge_loading`` setting.
    loading: Optional[DtcCartridgeLoading] = None
    #: Radio presets with channel names (Hornet; the Viper's channel schema has
    #: no name field), and the F-14B(U)'s datalink send-to list.
    comms: bool = True
    #: The path from the IP over the target to the split (Hornet SA corridor).
    attack_lane: bool = True
    #: Recovery aids: TACAN/ICLS/ACLS pre-tune, FPAS home waypoint and the
    #: TACAN station list (Hornet); the bullseye, divert and defended points
    #: (F-14B(U)).
    nav_aids: bool = True
    #: The active front line(s) (SA FLOT, HSD GEO or plot lines), and the
    #: Viper's box on a CAS or SEAD flight's working area.
    flot_and_zones: bool = True
    #: The flight's own orbit and the tanker/AEW&C orbits (Hornet SA
    #: racetracks, F-14B(U) points), and a box around each tanker orbit.
    friendly_orbits: bool = True
    #: Enemy SAM sites, as rings where the jet draws them.
    threat_rings: bool = True
    #: Friendly recovery fields as Destination steerpoints (Viper only -- the
    #: Hornet descriptor has no equivalent section).
    destinations: bool = True

    def __setstate__(self, state: dict[str, Any]) -> None:
        """A field added after a save was written unpickles to its default."""
        self.__dict__.update(DtcOptions().__dict__)
        self.__dict__.update(state)

    def resolve_enabled(self, campaign_default: DtcCartridgeLoading) -> bool:
        """The effective on/off for this flight."""
        return (self.loading or campaign_default) is not DtcCartridgeLoading.OFF

    def resolve_auto_load(
        self, campaign_default: DtcCartridgeLoading, cold_start: bool
    ) -> bool:
        """Whether the jet spawns with the cartridge loaded.

        Matching the start follows the F-16C manual's Pre-Load DTC: a jet that
        spawns running was loaded on the ground, a cold one was not.
        """
        loading = self.loading or campaign_default
        if loading is DtcCartridgeLoading.MATCH_START:
            return not cold_start
        return loading is DtcCartridgeLoading.SPAWN
