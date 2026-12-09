---
name: mod-support
description: Add support for a new DCS mod (aircraft, helicopter, vehicle/ship asset pack, weapons pack) to DCS Retribution, or update an existing supported mod to a new version, from a pydcs export made with the mod installed. Covers pydcs_extensions code, mod settings wiring, unit yaml, factions, radar_db, layouts, and save/faction migrations when a mod removes or renames units or ED moves them into the base game. Use for "add mod X", "update <mod> to vX", "new version of the CurrentHill pack", "mod units moved to vanilla". Not for vanilla DCS updates (use update-pydcs).
---

# Add or update a mod

The modded export is diffed against **pydcs**, which is the vanilla baseline because the
update-pydcs skill keeps it in sync with the installed DCS. Anything extra in the export
is the mod. One DCS run (with only this mod installed) is enough.

```
[human] export with ONLY this mod ─► [you] mod_report.py ─► extension code ─► wiring ─► data (yaml, factions,
                                                            radar_db, layouts) ─► migrations ─► checks ─► CHECKPOINT
[human] payloads, icons/banners, playtest, yaml review ◄────────────────────────────────────────────────┘
```

Read [reference.md](reference.md) for code snippets, yaml fields, migration recipes and
past PRs. The wiki pages *Modded-Unit-Support* and *New-aircraft-module-checklist* are
the human-facing versions of this workflow.

## Hard rules

1. **Never change pydcs.** Mod content lives only in `pydcs_extensions/`. If the baseline
   check says pydcs is stale, run update-pydcs first.
2. **Copy from the export, don't invent.** Unit classes, weapons and pylons come from
   `mod_report.py`'s generated code. Hand-written extras already in an extension
   (members only the extension has) are kept unless the human says otherwise.
3. **Old saves and factions must keep loading.** Every removed or renamed unit gets a
   migration decision (Phase 6). Never just delete a class that's still referenced.
4. **Flag, don't fake:**
   - **Payloads** (`resources/customized_payloads/*.lua`), **icons/banners**, and the
     **playtest** are human work. List them; don't create them.
   - **Unit yaml** may be drafted. Mark every drafted value you aren't sure of
     (price, dates, task weights) for review.
5. **Follow the mod's existing patterns:** naming of variants (default: the unit's display name from code),
   file layout, and faction choices. Look at the sibling units of the same pack first.
6. **No pushes or PRs without explicit approval.** Commit locally and stop at the checkpoint.

## Phase 0: Preflight

- Find out which mod and version. Use the human's request, or the folder name under
  `Saved Games/DCS/Mods/{aircraft,tech}` (e.g. `CH Military Asset Pack China 1.1.6`).
- Find out whether Retribution already supports it: `grep -ril "<mod name>" pydcs_extensions`
  and the mod label list in `qt_ui/windows/newgame/WizardPages/QGeneratorSettings.py`.
  **Update** = an extension exists; **new mod** = it doesn't.
- Working tree clean, on an up-to-date `dev`. Branch: `mod-<mod>-<version>`.
- Paths: pydcs at `../pydcs`, Python `venv/Scripts/python.exe`, export `~/pydcs_exports`.

## Phase 1: Export (human checkpoint)

1. Run `venv/Scripts/python.exe .claude/skills/update-pydcs/scripts/check_mods.py`.
   The **only** `[UNIT]` entry must be the target mod. Other unit mods must be moved out
   of `Saved Games/DCS/Mods`: their units would end up in the report. Exit code 1 is
   expected here, because the target mod is installed. Read the list, not the exit code.
2. Give the human the export steps from update-pydcs Phase 1 (the `dofile` hook, launch
   DCS, wait until it stalls at about 10%, close DCS, remove the hook). This time the
   target mod stays installed. Then **stop and wait**.

## Phase 2: Report

```
venv/Scripts/python.exe .claude/skills/mod-support/scripts/mod_report.py \
    --pydcs ../pydcs --retribution . [--extension pydcs_extensions/<mod>]
```

- `RESULT: STOP` → fix the listed problem first. Common causes: pydcs is stale, other
  mods were installed, or the mod wasn't loaded.
- Without `--extension` (new mod) it lists all mod units and weapons. With it, it also
  shows ADDED / REMOVED / CHANGED units, weapon changes, migration candidates, references
  and a checklist.
- Generated code goes to `<temp>/retribution_mod_report/`:
  `generated_full_module.py` (everything) and `generated_changed_units.py` (only what an
  update needs). Keep the report: it's your work list and goes into the final summary.
- Decide the **update level** and tell the human:
  - **L1, values only:** only CHANGED units and weapon changes.
  - **L2, units added:** ADDED is not empty.
  - **L3, units removed or renamed:** REMOVED is not empty. Needs Phase 6.

## Phase 3: Extension code

**New mod:**
- Create `pydcs_extensions/<mod>/__init__.py` (`from .<mod> import *`) and
  `pydcs_extensions/<mod>/<mod>.py` from `generated_full_module.py`.
- Add `from .<mod> import *` to `pydcs_extensions/__init__.py`.
- Class names come from the export. Keep the generated decorators
  (`@planemod`/`@helicoptermod`/`@vehiclemod`/`@shipmod`/`@cargomod`/`@fortificationmod`).

**Update:**
- Replace each CHANGED and ADDED class with its version from `generated_changed_units.py`.
  A member listed with a `-` prefix exists only in the old extension. It's either a hand
  addition (keep it) or something the mod removed (drop it). Check `git log -p` on the
  extension file to tell which.
- Delete classes for REMOVED units **only after** Phase 6 has decided their migration.
- Weapons: add new entries to the mod's `Weapons<Mod>` class, which is followed by
  `inject_weapons(...)`. For weapons "now in vanilla pydcs", delete them from the mod
  class and point pylons at `Weapons.<vanilla name>`.

**Both:**
- A mod that changes **stock** aircraft (the report's "Stock units changed by the export")
  uses `pydcs_extensions/pylon_injector.py`. See `f4e_expanded_weapons`.
- Cloud presets use `cloud_injector.py`.
- Run `venv/Scripts/python.exe -c "import game, pydcs_extensions"` and `black`.

## Phase 4: Mod settings wiring

**New mod:** add one boolean in all of these places. Use the same field name everywhere,
in the same position as its neighbours. Snippets are in reference.md.
1. `game/theater/start_generator.py`: the `ModSettings` dataclass field.
2. `qt_ui/windows/newgame/QNewGameWizard.py`: `ModSettings(... <field>=self.field("<field>"))`.
3. `qt_ui/windows/newgame/WizardPages/QGeneratorSettings.py`, three spots:
   - the `QCheckBox()` with `registerField`
   - the `mod_pairs` label with the version, e.g. `"<Mod name> (v1.2.3)"`, in alphabetical order
   - the `update_settings` restore line `s.get("<field>", False)`
4. `game/factions/faction.py` `apply_mod_settings`: an `if not mod_settings.<field>:` block
   with one `remove_aircraft` / `remove_vehicle` / `remove_ship` per unit ID, plus
   `remove_preset("<preset>")` for presets built from mod units.

**Update:**
- Bump the version in the `mod_pairs` label. The report prints the current label.
- Add `remove_*` lines for ADDED units, and act on "Stale entries for removed units".

## Phase 5: Data

- **Unit yaml (draft):** one per new unit, at `resources/units/{aircraft,ground_units,ships}/<id>.yaml`.
  The file name is the DCS unit ID. Copy the structure of the closest sibling in the same
  pack. Field lists and allowed `class:` values are in reference.md.
  - Aircraft also need `tasks`. Use valid `FlightType` names and weights relative to
    similar aircraft (`dcs-retribution.exe dump-task-priorities` writes the current table).
  - Aircraft also get `radios` (known radios: `game/radio/radios.py`) and `max_range`.
    Add `carrier_capable`, `lha_capable`, `cabin_size`, `can_carry_crates`,
    `has_built_in_ecm` and `has_built_in_jamming` when they apply.
  - List every drafted yaml under "needs review".
- **radar_db** (`game/data/radar_db.py`): add the class of each search/track radar,
  radar SAM, or radar ship (import alias pattern: `from pydcs_extensions import <mod> as xmap`).
- **Groups/layouts:**
  - A new SAM system or battery needs `resources/groups/*.yaml`, which uses variant names.
  - It may also need `resources/layouts/...`, which uses unit IDs. Reuse an existing
    layout where one fits (see `docs/modding/layouts.rst`).
  - Draft these only by following an existing system of the same shape. Otherwise flag.
- **Factions:**
  - Update: add new units to the factions that already use this pack
    (`grep -l "<pack variant prefix>" resources/factions/*.json`).
  - New mod: ask the human which factions to add it to, and whether to create a new one.
  - Retribution hides mod units automatically when the mod is disabled.
- **Aircraft extras (flag for the human):**
  - icon `resources/ui/units/aircrafts/icons/<id>_24.jpg` (91x24 JPEG)
  - banner `.../banners/<id>.jpg` (720x360 JPEG). A variant of an existing aircraft can
    reuse an image through an alias in `qt_ui/uiconstants.py`; propose that.
  - default payloads for every supported task
  - squadrons (`resources/squadrons/<variant>/`)
  - fuel consumption data (P2)
  - custom waypoint behaviour, only for aircraft with constrained waypoints (P0 if so)

## Phase 6: Migrations (L3 only)

For each REMOVED unit, the report gives base-game candidates and every reference (ID,
class name, variant names). Pick one recipe per unit. Details and code are in
reference.md, "Migration recipes".

| Situation | Recipe |
|---|---|
| Same ID now in base game | **A:** delete the extension class and its `remove_*` line. Keep the yaml. Map the old class to the `dcs` class in `persistency.py`. |
| Moved to base game under a new ID (e.g. `CH_BMD2` → `CHAP_BMD2`), no yaml for the new ID (**default**) | **B:** `git mv` the yaml to `<new id>.yaml` and rename its variant to the base-game unit's pydcs display name (the report prints it as "new variant name"), e.g. for CurrentHill `"[CH] PGZ-09 SPAAG"` → `"SPAAG PGZ-09 [CH]"`. Add a `_migrator()` entry (old variant → new variant) and replace the variant in factions, groups and campaigns. Delete the extension class and its `remove_*` line. Point `radar_db` at the `dcs` class. Add a `persistency.py` class mapping. |
| Moved to base game, and yaml for the new ID already exists | **C:** delete the old yaml. Add a `_migrator()` entry (old variant → existing variant) in `game/dcs/{groundunittype,shipunittype,aircrafttype}.py`. Replace the variant in factions/groups. Add a `persistency.py` class mapping. |
| Renamed inside the mod (old ID removed, matching new ID ADDED) | **D:** like B, but the target is the new extension class. |
| Dropped, no replacement | **E:** ask the human. Remove it from factions and groups. Optionally add a `_migrator()` fallback to the closest unit, as done for the HIMARS variants in #856. |

The `persistency.py` handler is per pack (`_handle_ch_<pack>_assets`), registered in
`MigrationUnpickler.find_class`. Add one if the pack doesn't have one yet. Variant names
also appear in `resources/campaigns/*.yaml` (squadron aircraft), so grep there as well.

## Phase 7: Changelog, checks, checkpoint

- `changelog.md`, under the top version's Features/Improvements:
  - `* **[Modding]** Update <Mod name> to v<version>`
  - or `* **[Modding]** Added support for <Mod name> (v<version>)`
  
  Mention new units or factions briefly.
- Checks (all must pass, and report the real results):
  ```
  venv/Scripts/python.exe -c "import game, pydcs_extensions"
  venv/Scripts/python.exe .claude/skills/mod-support/scripts/check_factions.py   # every faction loads
  venv/Scripts/python.exe -m pytest tests
  venv/Scripts/python.exe -m mypy game
  venv/Scripts/python.exe -m mypy tests
  venv/Scripts/python.exe -m black --check .
  ```
- Rerun `mod_report.py --extension ...`. ADDED, REMOVED and CHANGED should now be empty,
  and the checklist should list only human items.
- Commit `Update <Mod> to v<version>` or `Add <Mod> support (v<version>)`.
- **CHECKPOINT:** show the final report and ask before pushing or opening a PR against `dev`.

## Final report

```
## <Mod> <old version> → <new version>   (level L1/L2/L3 | new mod)
- Export: <path>, only-target-mod check: <ok>, baseline: <ok>
- Units: +<added> / -<removed> / ~<changed>; weapons: +<n> / -<n> / renamed <n>
- Migrations: <unit → recipe → target> ...
- Files changed: <list>
- Checks: import ✓ pytest ✓ mypy ✓ black ✓ (or the failures)
- NEEDS HUMAN:
  - Payloads: <aircraft ids>
  - Icons/banners: <aircraft ids>
  - Yaml to review: <files> (drafted: price/introduced/tasks ...)
  - Faction decisions: <...>
  - Playtest: generate a campaign with the mod enabled and fly or fast-forward a few turns
- Branch <name>, commit <sha>, PR: awaiting approval
```
