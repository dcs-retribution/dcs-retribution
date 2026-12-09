# mod-support reference

## Past PRs to copy from

| PR | Level | Shows |
|---|---|---|
| #688 F-111C, #710 OH-6, #840 A-4E-C | L1 update | extension refresh + `mod_pairs` version label + changelog (+ payload tweaks) |
| #942 UH-60L 2.1.5 | L2 update | new helicopter (MH-60L DAP): class, `remove_aircraft`, yaml, payload, icon/banner |
| #886 CH Iran | new mod | full wiring in every place, new faction `CH_iran_2020.json`, radar_db, yaml |
| #856 CH USA 1.5.0 | L3 update | units moved to base game (`CHAP_*`), renamed inside the mod (`MIM104_*` → `CH_MIM104_*`), yaml `git mv`, `_migrator()`, `persistency.py`, groups/layouts, factions |
| #641 CH Russia 2.0 | L3 update | same as #856, plus aircraft and ship migrations |

`git show --stat <sha>` and `git show <sha> -- <file>` are the quickest way to see the shape.
Find a sha with `git log --oneline --grep "<mod name>"`.

## Extension module layout

```python
from typing import Any, Dict, List, Set          # aircraft only
from dcs import task, unittype
from dcs.planes import PlaneType                 # or dcs.helicopters.HelicopterType
from dcs.unitpropertydescription import UnitPropertyDescription
from dcs.weapons_data import Weapons
from game.modsupport import planemod, vehiclemod, shipmod   # what is used
from pydcs_extensions.weapon_injector import inject_weapons


class WeaponsMyMod:                              # only if the mod adds weapons
    Some_Pod = {"clsid": "{MYMOD_POD}", "name": "Some Pod", "weight": 50}


inject_weapons(WeaponsMyMod)


@planemod
class My_Plane(PlaneType):
    id = "My-Plane"
    ...
    class Pylon1:
        Some_Pod = (1, WeaponsMyMod.Some_Pod)
```

- Package: `pydcs_extensions/<mod>/__init__.py` contains `from .<mod> import *`.
  `pydcs_extensions/__init__.py` imports every package.
- Decorators register the class in pydcs's maps (`game/modsupport.py`). Statics use
  `@cargomod` or `@fortificationmod`.
- Weapon `"settings"`: when the export uses `weapon_settings_registry["<hash>"]` and that
  hash exists in vanilla pydcs, import `weapon_settings_registry` from
  `dcs.weapon_settings_data`. Otherwise copy the entry or reuse a vanilla weapon's settings
  (`Weapons.AGM_45A_Shrike_ARM["settings"]`, see `f4e_expanded_weapons`).
- Mods that change stock aircraft: `pylon_injector.inject_pylon(F_4E_45MC.Pylon1, MyPylon1)`
  inside an `inject_<x>()` function (see `f4e_expanded_weapons`, `f16i_idf`).

## New mod wiring snippets

`game/theater/start_generator.py`:
```python
class ModSettings:
    ...
    mymod: bool = False
```

`qt_ui/windows/newgame/QNewGameWizard.py`, inside `ModSettings(...)`:
```python
            mymod=self.field("mymod"),
```

`qt_ui/windows/newgame/WizardPages/QGeneratorSettings.py`:
```python
        self.mymod = QtWidgets.QCheckBox()
        self.registerField("mymod", self.mymod)
        ...
        mod_pairs = [
            ...
            ("My Mod (v1.2.3)", self.mymod),        # alphabetical; version in label
        ]
        ...
    def update_settings(self, campaign: Campaign) -> None:
        ...
        self.mymod.setChecked(s.get("mymod", False))
```

`game/factions/faction.py`, `apply_mod_settings`:
```python
        # My Mod
        if not mod_settings.mymod:
            self.remove_aircraft("My-Plane")       # unit ids, one per unit
            self.remove_vehicle("MYMOD_SAM_LN")
            self.remove_ship("MYMOD_FRIGATE")
            self.remove_preset("MyMod SAM")        # presets/groups built from mod units
```

`game/data/radar_db.py`: `from pydcs_extensions import mymod as mmap`, then `mmap.MYMOD_SAM_SR`
in the right list. There are separate lists for ground radars and for ships; put the unit
next to similar entries.

## Unit yaml fields

Unit yaml file name is the DCS unit id: `resources/units/{aircraft,ground_units,ships}/<id>.yaml`.

**Ground units** (`ground_units/`): `class`, `description`, `introduced`, `manufacturer`,
`origin`, `price`, `role`, `variants`. Optional: `spawn_weight`, `skynet_properties`,
`reversed_heading`.
`class:` values in use: Tank, Infantry, Artillery, Launcher, AAA, IFV, Logistics,
SearchRadar, Recon, SHORAD, TrackRadar, APC, CommandPost, SearchTrackRadar, ATGM, Missile,
SpecializedRadar, Manpad, TELAR, EarlyWarningRadar, AntiShipMissile, Power, SearchLight,
OpticalTracker, Fortification.

**Ships** (`ships/`): `class` (AircraftCarrier, Boat, Cruiser, Destroyer, Frigate,
HelicopterCarrier, LandingShip, Submarine), `price`, `variants`. Description fields are optional.

**Aircraft and helicopters** (`aircraft/`). Full example: `F-16C_50.yaml`; helicopter
example: `UH-60L_DAP.yaml`.
- Required: `price`, `variants`, `tasks`.
- Information: `description`, `introduced`, `manufacturer`, `origin`, `role`.
- Planning: `max_range` (the auto-planner's departure-to-target limit; it's conservative),
  `fuel` (P2, see `docs/modding/fuel-consumption-measurement.md`).
- Radios: `radios: {intra_flight, inter_flight, channels: {type, ...}}`. Radio names come
  from `game/radio/radios.py`; add new radios there if needed.
- Capabilities: `carrier_capable`, `lha_capable`, `cabin_size`, `can_carry_crates`,
  `has_built_in_ecm`, `has_built_in_jamming`, `has_built_in_target_pod`, `gunfighter`,
  `always_keeps_gun`, `max_group_size`, `patrol`, `altitudes`.
- Other: `kneeboard_units`, `utc_kneeboard`, `default_livery`, `laser_codes`,
  `weapon_injections`, `default_overrides`, `date_gated_properties`.
- `tasks:` maps a FlightType name to an integer weight. Higher means preferred; an omitted
  task means the aircraft can't fly it. Names (`game/ato/flighttype.py`): TARCAP, BARCAP,
  CAS, Intercept, Strike, Anti-ship, SEAD, DEAD, Escort, BAI, Fighter sweep, OCA/Runway,
  OCA/Aircraft, AEW&C, Transport, SEAD Escort, Refueling, Ferry, Air Assault, SEAD Sweep,
  Cargo Transport, Armed Recon, Recovery. Pick weights relative to comparable aircraft.
  `dcs-retribution.exe dump-task-priorities` (or `python qt_ui/main.py dump-task-priorities`)
  writes the current ranking to `Saved Games/DCS/Retribution/Debug/priorities.yaml`.

**Variants** are the names shown in the UI and used by factions and groups. At least one is
required. Default to the unit's display name as defined in code (`name = ...` in the class):
- **Mod units:** the `name` from the export / extension class, unless the pack's existing yaml
  uses a different established convention. Then follow the siblings.
- **Base-game units:** the `name` from pydcs (`dcs/vehicles.py`, `dcs/ships.py`, ...).

Because the two names usually differ, mod and base-game versions of a unit stay distinguishable.
Example, CurrentHill only: the mod names its units with a `[CH]` *prefix*
(`"[CH] PGZ-09 SPAAG"`), and the base-game CHAP versions carry it as a *suffix*
(`"SPAAG PGZ-09 [CH]"`). Other mods have their own conventions, and most have no tag at all.

## Images (human)

| What | Path | Format |
|---|---|---|
| Aircraft icon | `resources/ui/units/aircrafts/icons/<id>_24.jpg` | 91x24 JPEG |
| Aircraft banner | `resources/ui/units/aircrafts/banners/<id>.jpg` | 720x360 JPEG |
| Icon alias for variants | `qt_ui/uiconstants.py` `load_aircraft_icons`: `AIRCRAFT_ICONS["<new id>"] = AIRCRAFT_ICONS["<existing id>"]` | code |
| Ship pictures (some) | `resources/ui/units/ships/<name>.png` | PNG |

## Migration recipes (L3)

Base-game equivalents of CurrentHill units are `CHAP_*` classes in `dcs.vehicles.<Category>`
or `dcs.ships`. `mod_report.py` prints the exact `file/Category.Class`.

**Save files** store pydcs classes by module and name. When a class leaves
`pydcs_extensions`, add a mapping in `game/persistency.py`. Use one handler per pack,
registered in `MigrationUnpickler.find_class`'s `handlers` list:
```python
    def _handle_ch_chinese_assets(self, module: str, name: str) -> Any:
        """Chinese pack <version>: units ED moved into the base game / renamed in the mod."""
        if module != "pydcs_extensions.chinesemilitaryassetspack.chinesemilitaryassetspack":
            return None
        from dcs.vehicles import AirDefence, Armor

        native = {
            "CH_PGZ09": AirDefence.CHAP_PGZ09,   # recipe B/C
            "CH_ZTQ_15": Armor.CHAP_ZTQ15,
        }
        return native.get(name)
```

**Variant-name migrations** (recipes B, C and E). Add to `_migrator()` in
`game/dcs/groundunittype.py`, `shipunittype.py` or `aircrafttype.py`. The key is the old
variant and the value is the new variant (the name `named()` resolves). Add a comment with
the target unit id, as in the #856 entries:
```python
            "[CH] PGZ-09 SPAAG": "SPAAG PGZ-09 [CH]",  # CHAP_PGZ09
```
The migrator keeps old saves and user-made factions working. Still replace the variant in
the repo's own factions, groups and campaigns, so nothing in the repo relies on it.

**Recipe B in practice** (the default; unit moved to base game under a new id, no yaml yet):
```
git mv resources/units/ground_units/CH_PGZ09.yaml resources/units/ground_units/CHAP_PGZ09.yaml
```
Then:
- In the moved yaml, rename the variant to the base-game class's pydcs display name
  (`mod_report.py` prints it as "new variant name"). Here that's `"[CH] PGZ-09 SPAAG"` →
  `"SPAAG PGZ-09 [CH]"`. Keep the other fields (description, price, ...).
- Add the `_migrator()` entry old → new variant.
- Replace the old variant in `resources/factions`, `resources/groups` and
  `resources/campaigns`. The report lists these under "References to removed units".
- Remove the class from the extension and its `remove_vehicle("CH_PGZ09")` line.
- Change `radar_db` `cmap.CH_PGZ09` → `AirDefence.CHAP_PGZ09`.
- Add the persistency class mapping.

The unit is now available without the mod, which is the point.

**Always after migrations:**
- Rerun `mod_report.py`. "References to removed units" should list only the files you
  intentionally kept, such as `_migrator()` and `persistency.py`.
- `grep` the old variant names in `resources/campaigns/*.yaml` too. Campaigns list squadron
  aircraft by variant (e.g. `"[CH] B-21"` in `clash_of_the_titans.yaml`). These need the
  same `_migrator()` or edit.
- Run `scripts/check_factions.py`. `FactionLoader` only *logs* faction load errors, and
  `pytest` doesn't load every faction, so this is the only check that catches a dangling
  variant name.

## Known data issues

- `resources/units/ground_units/CH_ZTQ_15.yaml` uses the variant `"[CH] ZTZ-99A2 MBT"`, a
  duplicate of `ZTZ_99A2.yaml`. It should probably be `"[CH] ZTQ-15 LT"`. Fix it when you
  touch the Chinese pack. A changed variant needs a `_migrator()` entry or matching faction edits.

## Testing the skill without DCS (replay)

Build a fake modded export: copy a vanilla export (or `pydcs/dcs/*.py`) and paste the
extension's classes, without decorators, into the matching export file. Then remove, add
or modify a few, and run `mod_report.py --export-dir <fixture> --extension ...`.
Compare the agent's result with the real PR.
