import pickle

from dcs.weapons_data import Weapons

from game.ato.loadouts import Loadout
from game.data.weapons import Weapon


def test_save_with_removed_weapon_loads_without_it() -> None:
    known = Weapon.with_clsid(str(Weapons.AIM_9M_Sidewinder_IR_AAM["clsid"]))
    assert known is not None
    # A weapon whose mod no longer defines it, e.g. {CH_AASM250} in CH Ukraine 2.0.0.
    removed = Weapon("{RETRIBUTION_TEST_REMOVED_WEAPON}", known.weapon_group)
    loadout = Loadout(
        "test", {1: removed, 2: known}, None, pylon_settings={1: {"a": 1}}
    )

    restored = pickle.loads(pickle.dumps(loadout))

    assert restored.pylons == {2: known}
    assert restored.pylon_settings == {}


def test_unknown_weapon_survives_unpickling() -> None:
    known = Weapon.with_clsid(str(Weapons.AIM_9M_Sidewinder_IR_AAM["clsid"]))
    assert known is not None
    removed = Weapon("{RETRIBUTION_TEST_REMOVED_WEAPON}", known.weapon_group)

    restored = pickle.loads(pickle.dumps(removed))

    assert restored.clsid == "{RETRIBUTION_TEST_REMOVED_WEAPON}"
    assert not restored.is_known
    hash(restored)
