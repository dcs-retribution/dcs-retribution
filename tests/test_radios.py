from typing import Callable

import pytest
from dcs.task import Modulation

from game.radio.radios import MHz, RadioFrequency, get_radio, kHz


@pytest.mark.parametrize("units,factory", [("kHz", kHz), ("MHz", MHz)])
def test_radio_parsing(units: str, factory: Callable[..., RadioFrequency]) -> None:
    assert RadioFrequency.parse(f"0 {units}") == factory(0)
    assert RadioFrequency.parse(f"0.0 {units}") == factory(0)
    assert RadioFrequency.parse(f"255 {units}") == factory(255)
    assert RadioFrequency.parse(f"255.5 {units}") == factory(255, 500)
    assert RadioFrequency.parse(f"255.500 {units}") == factory(255, 500)
    assert RadioFrequency.parse(f"255.050 {units}") == factory(255, 50)
    assert RadioFrequency.parse(f"255.005 {units}") == factory(255, 5)
    assert RadioFrequency.parse(f"255.0 {units}") == factory(255)

    with pytest.raises(ValueError):
        RadioFrequency.parse("")
    with pytest.raises(ValueError):
        RadioFrequency.parse("255")
    with pytest.raises(ValueError):
        RadioFrequency.parse(f" 255 {units}")
    with pytest.raises(ValueError):
        RadioFrequency.parse(f"255 {units} ")
    with pytest.raises(ValueError):
        RadioFrequency.parse(f"255 {units.lower()}")
    with pytest.raises(ValueError):
        RadioFrequency.parse(f"255. {units}")
    with pytest.raises(ValueError):
        RadioFrequency.parse(f".0 {units}")
    with pytest.raises(ValueError):
        RadioFrequency.parse(f"0. {units}")
    with pytest.raises(ValueError):
        RadioFrequency.parse(f"255.5555 {units}")


def test_can_tune_frequency_within_range() -> None:
    arc_164 = get_radio("AN/ARC-164")
    assert arc_164.can_tune(MHz(250, modulation=Modulation.AM))


def test_can_tune_range_boundaries() -> None:
    arc_164 = get_radio("AN/ARC-164")
    # The minimum is inclusive and the maximum is exclusive.
    assert arc_164.can_tune(MHz(225, modulation=Modulation.AM))
    assert not arc_164.can_tune(MHz(400, modulation=Modulation.AM))


def test_can_tune_rejects_out_of_range_frequency() -> None:
    arc_164 = get_radio("AN/ARC-164")
    assert not arc_164.can_tune(MHz(100, modulation=Modulation.AM))


def test_can_tune_requires_matching_modulation() -> None:
    arc_186_fm = get_radio("AN/ARC-186(V) FM")
    # The AN/ARC-186(V) FM covers 30-88 MHz with FM only, so it can never
    # tune a UHF AM frequency like the shared Overlord frequency.
    assert not arc_186_fm.can_tune(MHz(250, modulation=Modulation.AM))
    assert not arc_186_fm.can_tune(MHz(50, modulation=Modulation.AM))
    assert arc_186_fm.can_tune(MHz(50, modulation=Modulation.FM))


def test_can_tune_matches_any_range() -> None:
    arc_210 = get_radio("AN/ARC-210")
    # The AN/ARC-210 has several ranges: 156-174 MHz is FM only, while both
    # AM and FM cover 225-400 MHz.
    assert arc_210.can_tune(MHz(160, modulation=Modulation.FM))
    assert not arc_210.can_tune(MHz(160, modulation=Modulation.AM))
    assert arc_210.can_tune(MHz(250, modulation=Modulation.FM))
