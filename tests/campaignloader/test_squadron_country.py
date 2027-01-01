from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Optional, cast

import pytest
from dcs.countries import CombinedJointTaskForcesBlue, Greece, Israel, Russia, UK, USA

from game.campaignloader.campaignairwingconfig import SquadronConfig
from game.campaignloader.squadrondefgenerator import SquadronDefGenerator
from game.campaignloader.defaultsquadronassigner import (
    DefaultSquadronAssigner,
    config_country,
)


def _config(country: Optional[str] = None) -> SquadronConfig:
    data: dict[str, Any] = {"primary": "BARCAP"}
    if country is not None:
        data["country"] = country
    return SquadronConfig.from_data(data)


def _def(country_id: int) -> Any:
    return SimpleNamespace(
        name="Preset",
        nickname=None,
        country=SimpleNamespace(id=country_id),
        claimed=False,
        operates_from=lambda cp: True,
        capable_of=lambda task: True,
        livery="livery",
        livery_set=[],
    )


def _assigner(
    defs: list[Any], nations: list[Any], blocked: Optional[set[int]] = None
) -> DefaultSquadronAssigner:
    assigner = DefaultSquadronAssigner.__new__(DefaultSquadronAssigner)
    assigner.air_wing = cast(Any, SimpleNamespace(squadron_defs={"F-16C": defs}))
    faction = SimpleNamespace(
        country=CombinedJointTaskForcesBlue(), squadron_countries=nations
    )
    assigner.coalition = cast(Any, SimpleNamespace(faction=faction))
    assigner.blocked_country_ids = blocked or set()
    return assigner


def _coalition(is_blue: bool, country: Any, squadron_countries: list[Any]) -> Any:
    return SimpleNamespace(
        player=SimpleNamespace(is_blue=is_blue),
        faction=SimpleNamespace(country=country),
        air_wing=SimpleNamespace(
            iter_squadrons=lambda: [
                SimpleNamespace(country=c) for c in squadron_countries
            ]
        ),
    )


def _pick(assigner: DefaultSquadronAssigner, config: SquadronConfig) -> Any:
    return assigner.find_squadron_for_airframe(
        cast(Any, "F-16C"), config, cast(Any, None)
    )


def test_unknown_country_name_raises() -> None:
    with pytest.raises(ValueError):
        config_country(_config("Atlantis"))
    with pytest.raises(ValueError):
        config_country(_config("Combined Joint Task Forces Red"))


def test_faction_list_picks_first_nation_with_a_preset() -> None:
    defs = [_def(Israel.id), _def(UK.id), _def(Greece.id)]
    assigner = _assigner(defs, [USA(), UK()])
    for _ in range(20):
        assert _pick(assigner, _config()).country.id == UK.id


def test_no_listed_nation_keeps_every_preset() -> None:
    defs = [_def(Israel.id), _def(Greece.id)]
    assigner = _assigner(defs, [USA()])
    assert _pick(assigner, _config()) in defs


def test_campaign_pin_beats_faction_list() -> None:
    defs = [_def(USA.id), _def(Greece.id)]
    assigner = _assigner(defs, [USA()])
    assert _pick(assigner, _config("Greece")).country.id == Greece.id


def test_pin_without_a_preset_falls_through() -> None:
    assigner = _assigner([_def(Israel.id)], [])
    assert _pick(assigner, _config("USA")) is None


def test_task_fallback_follows_faction_list() -> None:
    defs = [_def(Israel.id), _def(USA.id)]
    assigner = _assigner(defs, [USA()])
    found = assigner.find_squadron_for_task(_config(), cast(Any, None))
    assert found is not None and found.country.id == USA.id


def test_pin_stamps_the_country() -> None:
    squadron_def = _def(Israel.id)
    _assigner([], []).override_squadron_defaults(squadron_def, _config("USA"))
    assert squadron_def.country.id == USA.id


def test_red_skips_nations_blue_already_uses() -> None:
    blue = _coalition(True, USA(), [USA(), UK()])
    red = SimpleNamespace(player=SimpleNamespace(is_blue=False), opponent=blue)
    assigner = DefaultSquadronAssigner.__new__(DefaultSquadronAssigner)
    assigner.coalition = cast(Any, red)
    assert assigner.countries_taken_by_opponent() == {USA.id, UK.id}


def test_blue_skips_only_reds_faction_country() -> None:
    red = _coalition(False, Russia(), [Greece()])
    blue = SimpleNamespace(player=SimpleNamespace(is_blue=True), opponent=red)
    assigner = DefaultSquadronAssigner.__new__(DefaultSquadronAssigner)
    assigner.coalition = cast(Any, blue)
    assert assigner.countries_taken_by_opponent() == {Russia.id}


def test_faction_list_skips_blocked_nations() -> None:
    defs = [_def(USA.id), _def(UK.id)]
    assigner = _assigner(defs, [USA(), UK()], blocked={USA.id})
    for _ in range(20):
        assert _pick(assigner, _config()).country.id == UK.id


def test_blocked_pin_is_ignored() -> None:
    defs = [_def(USA.id), _def(Greece.id)]
    assigner = _assigner(defs, [Greece()], blocked={USA.id})
    assert _pick(assigner, _config("USA")).country.id == Greece.id
    squadron_def = _def(Israel.id)
    assigner.override_squadron_defaults(squadron_def, _config("USA"))
    assert squadron_def.country.id == Israel.id


def test_generated_country_skips_blocked_nations() -> None:
    assigner = _assigner([], [USA(), UK()], blocked={USA.id})
    assert assigner.generated_country(_config()).id == UK.id
    all_blocked = _assigner([], [USA()], blocked={USA.id})
    assert all_blocked.generated_country(_config()).id == CombinedJointTaskForcesBlue.id


def test_sanitized_faction_ignores_its_list() -> None:
    assigner = _assigner([_def(USA.id), _def(Greece.id)], [USA()])
    assigner.coalition.faction.country = Russia()
    assert assigner.nation_preference(_config()) == []
    assert assigner.generated_country(_config()).id == Russia.id


def _generate(faction_country: Any, country: Any = None) -> Any:
    faction = SimpleNamespace(country=faction_country, squadron_countries=[USA()])
    generator = SquadronDefGenerator(cast(Any, faction))
    aircraft = SimpleNamespace(iter_task_capabilities=lambda: [])
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "game.campaignloader.squadrondefgenerator.OperatingBases.default_for_aircraft",
            lambda aircraft: None,
        )
        patch.setattr(generator, "random_nickname", lambda: "Nick")
        return generator.generate_for_aircraft(cast(Any, aircraft), country)


def test_generated_squadron_uses_first_listed_nation() -> None:
    assert _generate(CombinedJointTaskForcesBlue()).country.id == USA.id


def test_generated_squadron_uses_sanitized_faction_country() -> None:
    # sanitize_sides moved this CJTF faction onto Russia; its list no longer applies.
    assert _generate(Russia()).country.id == Russia.id


def test_generated_squadron_takes_the_given_country() -> None:
    assert _generate(CombinedJointTaskForcesBlue(), UK()).country.id == UK.id
