from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Optional, cast

import pytest
from dcs.countries import Greece, Israel, UK, USA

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


def _assigner(defs: list[Any], nations: list[Any]) -> DefaultSquadronAssigner:
    assigner = DefaultSquadronAssigner.__new__(DefaultSquadronAssigner)
    assigner.air_wing = cast(Any, SimpleNamespace(squadron_defs={"F-16C": defs}))
    assigner.coalition = cast(
        Any, SimpleNamespace(faction=SimpleNamespace(squadron_countries=nations))
    )
    return assigner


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
    DefaultSquadronAssigner.override_squadron_defaults(squadron_def, _config("USA"))
    assert squadron_def.country.id == USA.id


def test_generated_squadron_uses_first_listed_nation() -> None:
    faction = SimpleNamespace(country=Greece(), squadron_countries=[USA()])
    generator = SquadronDefGenerator(cast(Any, faction))
    aircraft = SimpleNamespace(iter_task_capabilities=lambda: [])
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "game.campaignloader.squadrondefgenerator.OperatingBases.default_for_aircraft",
            lambda aircraft: None,
        )
        patch.setattr(generator, "random_nickname", lambda: "Nick")
        squadron_def = generator.generate_for_aircraft(cast(Any, aircraft))
    assert squadron_def.country.id == USA.id
