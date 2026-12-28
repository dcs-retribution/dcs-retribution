# update-pydcs reference

## Repos and branches

| Repo | Upstream | Base branch | Notes |
|---|---|---|---|
| pydcs (Retribution fork) | https://github.com/dcs-retribution/pydcs | `retribution` | Fork of upstream pydcs. Keep agent files **out** of this repo. |
| dcs-retribution | https://github.com/dcs-retribution/dcs-retribution | `dev` | Pins pydcs by commit in `requirements.txt`. |

Maintainers often have `origin` pointing at a personal fork. If there's no `upstream` remote:
`git remote add upstream https://github.com/dcs-retribution/<repo>.git`, then sync the
base branch from it before branching.

## Export files → destinations

The export script (`pydcs/tools/pydcs_export.lua`) always writes to `%USERPROFILE%\pydcs_exports\`.

| Export file | Copy to | Notes |
|---|---|---|
| `planes.py` | `pydcs/dcs/planes.py` | generated, flake8-excluded |
| `helicopters.py` | `pydcs/dcs/helicopters.py` | generated |
| `vehicles.py` | `pydcs/dcs/vehicles.py` | generated |
| `ships.py` | `pydcs/dcs/ships.py` | generated |
| `statics.py` | `pydcs/dcs/statics.py` | generated |
| `countries.py` | `pydcs/dcs/countries.py` | generated |
| `weapons_data.py` | `pydcs/dcs/weapons_data.py` | generated; weapon attr names can change between versions (same clsid) |
| `weapon_settings_data.py` | `pydcs/dcs/weapon_settings_data.py` | generated |
| `export.log` | not copied | export script's own log, read by check_export.py |

**Not produced by this export (out of scope):**
- `dcs/terrain/*/airports.py`: separate airport export, done per map update.
- `resources/dcs/beacons/*.json` in Retribution: `resources/tools/import_beacons.py`,
  only for map updates. See the wiki page *New-terrain-module-checklist*.
- `pydcs_extensions/*` mod data: the *Modded-Unit-Support* workflow (vanilla export, then
  a modded export, then diff).

## Commands that match CI

pydcs (`.github/workflows/pythonpackage.yml`): `mypy dcs`, `flake8 .`, `pytest` (Python 3.11–3.13).

Retribution (`.github/workflows/lint.yml`, `test.yml`, `.github/actions/mypy`):
`black --check .`, `mypy game`, `mypy tests`, `pytest tests` (CI uses Python 3.11).
A local venv may be older (e.g. 3.10). If a failure looks version-specific, say so and
don't work around it.

## How Retribution consumes pydcs

- `requirements.txt`: `pydcs @ git+https://github.com/dcs-retribution/pydcs@<commit>`.
  Use the merge commit on `retribution` (history: `3a79b8e` = merge of PR #38).
- For local testing before the merge: `venv/Scripts/python.exe -m pip install ../pydcs`.
  `pip install -r requirements.txt` restores the pinned version.
- Unit yaml files are named by DCS unit id:
  `resources/units/aircraft/<id>.yaml` (planes + helicopters),
  `resources/units/ground_units/<id>.yaml`, `resources/units/ships/<id>.yaml`.
- Aircraft icons: `resources/ui/units/aircrafts/icons/<id>_24.jpg`, or an alias in
  `qt_ui/uiconstants.py::load_aircraft_icons` for variants
  (e.g. `AIRCRAFT_ICONS["F-14BU"] = AIRCRAFT_ICONS["F-14A-135-GR"]`).

## Past updates to learn from

| DCS version | pydcs commit | Retribution commit | What else changed |
|---|---|---|---|
| 2.9.28.26283 | `38d634a` (merged as `3a79b8e`) | `871d7a9c` (#904) | 116 weapon renames (`BRU_42_with_…` → `BRU_42___…`) broke `pydcs_extensions/a6a`, `f4`, …; new F-14BU got yaml, squadrons, icon alias. The same PR also updated mods and beacons, which this workflow now leaves to their own workflows. |
| (prior) | `e21affb` (merged `b0fc06a`) | | |
| 2.9.25 | `7632cdf` | | |
| 2.9.22.17790 | `d3dd449` | | |
| 2.9.20.15010 | `5c5cafa` | | |

`git -C ../pydcs show --stat <commit>` shows the shape of a normal update: only the
generated files, sometimes a one-line `tools/pydcs_export.lua` tweak.

## Gotchas

- **DCS updates overwrite `me_mission.lua`**, which removes the `dofile` hook. Re-add it for each export.
- **Leaving the hook in** makes DCS stall at 10% on every launch. Remove it after exporting.
- **Mods in `Saved Games/DCS/Mods/aircraft` or `/tech` end up in the export.** Utility mods
  (Tacview, SRS) are harmless; `check_mods.py` knows them.
- **Line endings:** the export writes CRLF; the repo stores LF. With `core.autocrlf=true`
  (Windows default) git normalises this. If `git diff` shows every line changed, run
  `git config core.autocrlf true` in pydcs and re-checkout the files, or convert with
  `dos2unix`.
- **Stale export:** the folder isn't cleared between runs. If DCS failed partway, old files
  stay behind. check_export.py warns when files come from different runs or are old.
- **Weapon renames vs removals:** check_export.py pairs removed and added weapon names by clsid.
  A pair is a rename and is safe to replace mechanically. A removal with no matching clsid
  needs a human decision.
- **Hand-written pydcs code** (`dcs/weapon_settings.py`, `dcs/unittype.py`, `dcs/flyingunit.py`)
  sometimes needs a small change when the export format changes (e.g. `7001743` added weapon settings).
  That counts as a pydcs code change and must be called out in the PR, not hidden in the export commit.

## Testing the skill without DCS (replay)

Reproduce a past update: clone pydcs at the pre-update commit (e.g. `b0fc06a`), build a fake
export dir from the post-update commit's generated files
(`git show 38d634a:dcs/<file>.py > <dir>/<file>.py`), and point the scripts at it with
`--export-dir` / `PYDCS_SKILL_EXPORT_DIR` and `--mods-dir` / `PYDCS_SKILL_MODS_DIR`.
Compare the agent's result with the real commits.
