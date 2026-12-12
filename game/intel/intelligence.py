"""Campaign-owned dated intelligence for reported enemy locations.

This module is the persistent player-facing intelligence model for the shared
Recon/KICAS reporting system. It stores *dated snapshots* of enemy sites the
player has explicitly reported (or later refreshed), never live pointers into
campaign state:

* Every record is built from plain data supplied by the caller. The model does
  not hold references to campaign objects, so unobserved reinforcement,
  movement, or damage can never leak into player knowledge merely because the
  campaign changed.
* A location report authorizes only the units assigned to the reported site.
  Discovering one site never reveals nearby unrelated sites.
* Refreshes are stamped with the completed turn they occurred in. Multiple
  reports, callbacks, or replayed results within the same turn are inherently
  idempotent because the stamp saturates at ``max``; no replay ledger exists.
* Expiry is driven by completed inactive turns: a refresh in turn T has age 0,
  the next three inactive completed turns retain knowledge, and after the
  fourth inactive turn commits, an undestroyed location is hidden again.
  Locations confirmed fully destroyed keep a historical destroyed marker and
  do not fog again; later occupation is not automatically known.

Missing health telemetry stays unknown. Nothing here fabricates 100% health or
current ground truth.
"""

from dataclasses import dataclass, field
from enum import Enum, unique
from typing import Iterator, Optional
from uuid import UUID

#: Number of completed inactive turns an unrefreshed report stays known. A
#: refresh in turn T is age 0; T+1 through T+3 retain knowledge; the commit of
#: T+4 expires an undestroyed location.
EXPIRY_AFTER_INACTIVE_TURNS = 4


@unique
class SiteHealth(Enum):
    """Normalized health of a reported site, derived from its unit snapshot.

    Health is reported only for units the observation explicitly covered. A
    site observed without unit telemetry stays UNKNOWN rather than being
    assumed intact or destroyed.
    """

    UNKNOWN = "unknown"
    INTACT = "intact"
    DAMAGED = "damaged"
    DESTROYED = "destroyed"


@dataclass(frozen=True)
class UnitObservation:
    """One unit as observed at a site, supplied by the reporting caller.

    ``health_fraction`` is the normalized available health in [0, 1]. ``None``
    means health was not sampled and must stay unknown; it is never assumed
    intact or destroyed from a missing sample.
    """

    unit_id: int
    unit_type: str
    alive: Optional[bool] = True
    health_fraction: Optional[float] = None

    def __post_init__(self) -> None:
        if self.health_fraction is not None:
            # Health samples are bounded; clamp stray values rather than
            # rejecting the whole observation.
            object.__setattr__(
                self,
                "health_fraction",
                min(max(float(self.health_fraction), 0.0), 1.0),
            )


@dataclass(frozen=True)
class SiteObservation:
    """A caller-supplied snapshot of everything observed at one site.

    The units listed here are exactly the units the report authorizes for
    reconciliation: the units assigned to the reported location. Nearby
    unrelated sites are never implied.
    """

    position: tuple[float, float]
    units: tuple[UnitObservation, ...] = ()
    confirmed_destroyed: bool = False


@dataclass(frozen=True)
class UnitIntel:
    """Dated snapshot of a single known unit."""

    unit_id: int
    unit_type: str
    alive: Optional[bool]
    health_fraction: Optional[float]
    observed_turn: int
    alive_observed_turn: Optional[int] = None


@dataclass(frozen=True)
class SiteIntel:
    """Dated snapshot of one reported enemy location.

    This is intelligence, not a live pointer: the fields record what was last
    observed, when, and nothing else.
    """

    site_id: UUID
    position: tuple[float, float]
    discovered_turn: int
    last_refreshed_turn: int
    #: Turn in which every observed unit was confirmed dead, if that has
    #: happened. Historical tombstones are retained past expiry.
    destroyed_turn: Optional[int]
    units: tuple[UnitIntel, ...] = field(default=())

    @property
    def is_destroyed(self) -> bool:
        return self.destroyed_turn is not None

    @property
    def health(self) -> SiteHealth:
        if self.is_destroyed:
            return SiteHealth.DESTROYED
        if not self.units:
            return SiteHealth.UNKNOWN
        alive = [unit.alive for unit in self.units]
        if any(state is None for state in alive):
            return SiteHealth.UNKNOWN
        if any(state is False for state in alive):
            return SiteHealth.DAMAGED
        return SiteHealth.INTACT

    def age_at(self, turn: int) -> int:
        """Inactive completed turns since the last refresh, at ``turn``."""
        return turn - self.last_refreshed_turn


@dataclass
class IntelStore:
    """Campaign-owned store of reported enemy locations.

    Owned by the campaign (``Game``), persisted with the save game, and aged by
    completed turns regardless of the fog setting: the fog setting controls
    display only, so toggling fog neither destroys records nor resets age.
    """

    sites: dict[UUID, SiteIntel] = field(default_factory=dict)

    def report_site(
        self, site_id: UUID, observation: SiteObservation, turn: int
    ) -> SiteIntel:
        """Record a player report of a site: discovery or re-report refresh.

        A report of an unknown site discovers it. A report of a known site
        refreshes its snapshot with the new observation. Reports replayed or
        repeated within the same turn (or an older turn) cannot age the record
        twice because the refresh stamp only ever moves forward.
        """
        snapshot = self._snapshot_for(
            site_id, self.sites.get(site_id), observation, turn
        )
        self.sites[site_id] = snapshot
        return snapshot

    def refresh_known_site(
        self, site_id: UUID, observation: SiteObservation, turn: int
    ) -> Optional[SiteIntel]:
        """Refresh a known site from an executed sortie against it.

        Distinct from discovery: an executed target sortie refreshes intel the
        player already holds, but never creates it. Unknown sites return
        ``None``. A sortie that merely crossed a search box, or was planned,
        reserved, or canceled without execution, never reaches this path.
        """
        existing = self.sites.get(site_id)
        if existing is None:
            return None
        snapshot = self._snapshot_for(site_id, existing, observation, turn)
        self.sites[site_id] = snapshot
        return snapshot

    def expire_stale(self, current_turn: int) -> None:
        """Hide locations whose knowledge went inactive for too long.

        Called exactly once per completed turn by the turn-commit owner, before
        the turn counter increments. Refresh at T: age 0 at the commit of T,
        known through T+3, hidden at the commit of T+4. Confirmed destroyed
        locations keep their historical marker instead of fogging again;
        partially destroyed sites still expire, exempting only the dead.
        """
        expired = [
            site_id
            for site_id, site in self.sites.items()
            if not site.is_destroyed
            and site.age_at(current_turn) >= EXPIRY_AFTER_INACTIVE_TURNS
        ]
        for site_id in expired:
            del self.sites[site_id]

    def known_site(self, site_id: UUID) -> Optional[SiteIntel]:
        return self.sites.get(site_id)

    def known_sites(self) -> Iterator[SiteIntel]:
        yield from self.sites.values()

    def is_known(self, site_id: UUID) -> bool:
        return site_id in self.sites

    def _snapshot_for(
        self,
        site_id: UUID,
        existing: Optional[SiteIntel],
        observation: SiteObservation,
        turn: int,
    ) -> SiteIntel:
        """Build the snapshot that replaces a site's current record.

        ``existing`` is the previous snapshot, or ``None`` for a first report.
        The refresh stamp saturates at ``max`` so late or repeated results for
        an older turn cannot make knowledge appear fresher.
        """
        if existing is not None and turn < existing.last_refreshed_turn:
            return existing
        if (
            existing is not None
            and existing.destroyed_turn == turn
            and observation.confirmed_destroyed is False
        ):
            # Once destruction is confirmed, contradictory reports from the
            # same turn cannot replace either the marker or its unit evidence.
            return existing
        if existing is None:
            discovered_turn = turn
            last_refreshed_turn = turn
        else:
            discovered_turn = existing.discovered_turn
            last_refreshed_turn = max(existing.last_refreshed_turn, turn)

        # A report may cover only part of a site. Keep each omitted unit's
        # last evidence and date, while replacing evidence only for IDs covered
        # by this observation. Within one turn, a replay cannot overwrite newer
        # evidence with an older snapshot.
        revived_after_destruction = (
            existing is not None
            and existing.destroyed_turn is not None
            and turn > existing.destroyed_turn
            and any(unit.alive is True for unit in observation.units)
        )
        prior_units = (
            {unit.unit_id: unit for unit in existing.units}
            if existing is not None and not revived_after_destruction
            else {}
        )
        units_by_id = dict(prior_units)
        for unit in observation.units:
            prior = prior_units.get(unit.unit_id)
            prior_alive_observed_turn = (
                getattr(prior, "alive_observed_turn", None)
                if prior is not None
                else None
            )
            if (
                prior is not None
                and "alive_observed_turn" not in vars(prior)
                and prior.alive is not None
            ):
                # Older saves predate the liveness-specific date. Their
                # observed_turn is the best available date for definite state.
                prior_alive_observed_turn = prior.observed_turn
            if prior is not None and prior.observed_turn > turn:
                continue
            if (
                prior is not None
                and prior_alive_observed_turn == turn
                and prior.alive is False
                and unit.alive is True
            ):
                # A same-turn replay cannot reverse definite per-unit death.
                continue
            observed_turn = (
                max(prior.observed_turn, turn) if prior is not None else turn
            )
            alive = unit.alive
            health_fraction = unit.health_fraction
            if prior is not None:
                if unit.alive is None and health_fraction is None:
                    # No measurement for this unit: retain its last complete
                    # evidence and date rather than recording an empty report.
                    alive = prior.alive
                    health_fraction = prior.health_fraction
                else:
                    if alive is None:
                        alive = prior.alive
                    if unit.alive is False and health_fraction is None:
                        # A definite new death has no current health sample; an
                        # earlier fraction must not be presented as current.
                        health_fraction = None
            has_unit_telemetry = (
                unit.alive is not None or unit.health_fraction is not None
            )
            units_by_id[unit.unit_id] = UnitIntel(
                unit_id=unit.unit_id,
                unit_type=unit.unit_type,
                alive=alive,
                health_fraction=health_fraction,
                observed_turn=(
                    observed_turn
                    if has_unit_telemetry or prior is None
                    else prior.observed_turn
                ),
                alive_observed_turn=(
                    turn if unit.alive is not None else prior_alive_observed_turn
                ),
            )
        units = tuple(units_by_id.values())
        if observation.confirmed_destroyed:
            destroyed_turn: Optional[int] = last_refreshed_turn
        elif revived_after_destruction or (
            (existing is None or not existing.is_destroyed)
            and any(unit.alive is True for unit in observation.units)
        ):
            destroyed_turn = None
        else:
            destroyed_turn = existing.destroyed_turn if existing is not None else None
        return SiteIntel(
            site_id=site_id,
            position=observation.position,
            discovered_turn=discovered_turn,
            last_refreshed_turn=last_refreshed_turn,
            destroyed_turn=destroyed_turn,
            units=units,
        )
