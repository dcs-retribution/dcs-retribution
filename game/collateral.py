"""Deterministic KICAS collateral attribution policy and debrief parsing."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

ATTRIBUTION_WINDOW_SECONDS = 120


@dataclass(frozen=True)
class HitEvidence:
    """One actor-bearing hit observation captured while both objects are valid."""

    actor: str | None
    flight_role: str | None
    occurred_at: float


@dataclass(frozen=True)
class VictimEvidence:
    """Evidence for one stable victim identity and its destruction."""

    victim_id: str
    victim_kind: str
    direct_killer: str | None
    direct_killer_role: str | None
    killed_at: float
    hits: tuple[HitEvidence, ...] = ()
    direct_killer_conflict: bool = False


@dataclass(frozen=True)
class CollateralResult:
    victim_id: str
    victim_kind: str
    attribution: str
    actor: str | None
    occurred_at: float

    @property
    def qualifies(self) -> bool:
        return self.attribution in {"direct", "inferred"}


def resolve_victim(evidence: VictimEvidence) -> CollateralResult:
    """Resolve qualifying KICAS attribution; ambiguity remains explicitly uncharged."""
    if evidence.direct_killer_conflict:
        return CollateralResult(
            evidence.victim_id,
            evidence.victim_kind,
            "unattributed",
            None,
            evidence.killed_at,
        )
    if evidence.direct_killer is not None:
        attribution = (
            "direct" if evidence.direct_killer_role == "KICAS" else "unattributed"
        )
        actor = evidence.direct_killer if attribution == "direct" else None
        return CollateralResult(
            evidence.victim_id,
            evidence.victim_kind,
            attribution,
            actor,
            evidence.killed_at,
        )

    if not evidence.hits:
        return CollateralResult(
            evidence.victim_id,
            evidence.victim_kind,
            "unattributed",
            None,
            evidence.killed_at,
        )

    latest_time = max(hit.occurred_at for hit in evidence.hits)
    latest = [hit for hit in evidence.hits if hit.occurred_at == latest_time]
    actors = {(hit.actor, hit.flight_role) for hit in latest}
    if len(actors) != 1:
        return CollateralResult(
            evidence.victim_id,
            evidence.victim_kind,
            "unattributed",
            None,
            evidence.killed_at,
        )
    actor, role = next(iter(actors))
    age = evidence.killed_at - latest_time
    if actor is None or age < 0 or age > ATTRIBUTION_WINDOW_SECONDS or role != "KICAS":
        return CollateralResult(
            evidence.victim_id,
            evidence.victim_kind,
            "unattributed",
            None,
            evidence.killed_at,
        )
    return CollateralResult(
        evidence.victim_id,
        evidence.victim_kind,
        "inferred",
        actor,
        evidence.killed_at,
    )


def parse_collateral_records(payload: Any) -> tuple[CollateralResult, ...]:
    """Read additive records defensively from JSON text or decoded payload."""
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (json.JSONDecodeError, TypeError):
            return ()
    if isinstance(payload, dict):
        payload = payload.get("results", payload.get("collateral", []))
    if not isinstance(payload, list):
        return ()
    results: dict[str, CollateralResult] = {}
    for raw in payload:
        if not isinstance(raw, dict):
            continue
        victim_id = raw.get("victim_id")
        victim_kind = raw.get("victim_kind")
        killed_at = raw.get("killed_at")
        if (
            not isinstance(victim_id, str)
            or not victim_id
            or not isinstance(victim_kind, str)
            or not isinstance(killed_at, (int, float))
        ):
            continue
        raw_hits = raw.get("hits", [])
        hits: list[HitEvidence] = []
        if isinstance(raw_hits, list):
            for raw_hit in raw_hits:
                if not isinstance(raw_hit, dict):
                    continue
                hit_time = raw_hit.get("occurred_at")
                if not isinstance(hit_time, (int, float)):
                    continue
                actor = raw_hit.get("actor")
                role = raw_hit.get("flight_role")
                hits.append(
                    HitEvidence(
                        actor if isinstance(actor, str) else None,
                        role if isinstance(role, str) else None,
                        float(hit_time),
                    )
                )
        killer = raw.get("direct_killer")
        killer_role = raw.get("direct_killer_role")
        evidence = VictimEvidence(
            victim_id=victim_id,
            victim_kind=victim_kind,
            direct_killer=killer if isinstance(killer, str) else None,
            direct_killer_role=(killer_role if isinstance(killer_role, str) else None),
            killed_at=float(killed_at),
            hits=tuple(hits),
            direct_killer_conflict=raw.get("direct_killer_conflict") is True,
        )
        results[victim_id] = resolve_victim(evidence)
    return tuple(results.values())


def protected_scenery(kind: str, opposing_owned: bool) -> bool:
    """Whether a mapped civilian asset is eligible for collateral attribution.

    Callers must classify terrain buildings from supported object metadata and
    provide explicit opposing ownership; this helper does not infer ownership.
    """
    return kind in {"campaign_asset", "terrain_building"} and not opposing_owned
