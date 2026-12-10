from __future__ import annotations

from game.collateral import (
    HitEvidence,
    VictimEvidence,
    parse_collateral_records,
    protected_scenery,
    resolve_victim,
)


def test_direct_kicas_kill_precedes_earlier_non_kicas_hit() -> None:
    result = resolve_victim(
        VictimEvidence(
            "building-1",
            "terrain_building",
            "KICAS-1",
            "KICAS",
            100,
            (HitEvidence("strike-1", "STRIKE", 90),),
        )
    )
    assert result.qualifies
    assert result.attribution == "direct"


def test_non_kicas_direct_killer_supersedes_kicas_hit() -> None:
    result = resolve_victim(
        VictimEvidence(
            "building-1",
            "terrain_building",
            "strike-1",
            "STRIKE",
            100,
            (HitEvidence("KICAS-1", "KICAS", 99),),
        )
    )
    assert not result.qualifies


def test_latest_non_kicas_hit_supersedes_earlier_kicas_hit() -> None:
    result = resolve_victim(
        VictimEvidence(
            "building-1",
            "terrain_building",
            None,
            None,
            100,
            (
                HitEvidence("KICAS-1", "KICAS", 90),
                HitEvidence("strike-1", "STRIKE", 99),
            ),
        )
    )
    assert not result.qualifies


def test_latest_unknown_hit_and_conflicting_latest_hits_are_unattributed() -> None:
    unknown = resolve_victim(
        VictimEvidence(
            "b1",
            "terrain_building",
            None,
            None,
            100,
            (HitEvidence("KICAS-1", "KICAS", 90), HitEvidence(None, None, 99)),
        )
    )
    conflict = resolve_victim(
        VictimEvidence(
            "b2",
            "terrain_building",
            None,
            None,
            100,
            (
                HitEvidence("KICAS-1", "KICAS", 99),
                HitEvidence("KICAS-2", "KICAS", 99),
            ),
        )
    )
    assert not unknown.qualifies
    assert not conflict.qualifies


def test_latest_kicas_hit_inclusive_120_seconds_and_expiry() -> None:
    within = resolve_victim(
        VictimEvidence(
            "b1",
            "terrain_building",
            None,
            None,
            220,
            (HitEvidence("KICAS-1", "KICAS", 100),),
        )
    )
    expired = resolve_victim(
        VictimEvidence(
            "b2",
            "terrain_building",
            None,
            None,
            220.001,
            (HitEvidence("KICAS-1", "KICAS", 100),),
        )
    )
    assert within.qualifies and within.attribution == "inferred"
    assert not expired.qualifies


def test_duplicate_records_collapse_by_stable_victim_id_and_old_payload_is_empty() -> (
    None
):
    parsed = parse_collateral_records(
        [
            {
                "victim_id": "b1",
                "victim_kind": "campaign_asset",
                "killed_at": 20,
                "direct_killer": "KICAS-1",
                "direct_killer_role": "KICAS",
            },
            {
                "victim_id": "b1",
                "victim_kind": "campaign_asset",
                "killed_at": 21,
                "direct_killer": "KICAS-2",
                "direct_killer_role": "KICAS",
            },
            None,
            {"victim_id": "bad"},
        ]
    )
    assert len(parsed) == 1
    assert parsed[0].victim_id == "b1"
    assert parsed[0].actor == "KICAS-2"
    assert parse_collateral_records(None) == ()


def test_lua_payload_field_names_resolve_with_the_python_policy() -> None:
    import json

    payload = {
        "results": [
            {
                "victim_id": "building-1",
                "victim_kind": "terrain_building",
                "killed_at": 220,
                "hits": [
                    {
                        "actor": "KICAS-1",
                        "flight_role": "KICAS",
                        "occurred_at": 100,
                    }
                ],
            }
        ]
    }
    parsed = parse_collateral_records(json.dumps(payload))
    assert len(parsed) == 1
    assert parsed[0].qualifies and parsed[0].attribution == "inferred"
    assert parsed[0].actor == "KICAS-1"


def test_only_explicit_supported_building_kinds_are_protected() -> None:
    assert protected_scenery("campaign_asset", opposing_owned=False)
    assert protected_scenery("terrain_building", opposing_owned=False)
    assert not protected_scenery("terrain_building", opposing_owned=True)
    assert not protected_scenery("fence", opposing_owned=False)
    assert not protected_scenery("vegetation", opposing_owned=False)
