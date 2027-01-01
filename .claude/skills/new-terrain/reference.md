# new-terrain reference

## Names

A terrain has three names. Mixing them up is the most common mistake.

| Name | Where it comes from | Used for | Sinai | Marianas WWII |
|---|---|---|---|---|
| DCS folder | `<DCS>/Mods/terrains/<folder>` | `import_beacons.py` output filename (lowercased), DCS theme icons | `Sinai` | `MarianasWWII` |
| Theatre id | `['id']` in that folder's `entry.lua` | pydcs `Terrain.name`, `mission.py` theatre string, the `.miz` `theatre` field, Retribution `info.yaml` `name`/`pydcs_name`, `TERRAINS_BY_NAME` key | `SinaiMap` | `MarianaIslandsWWII` |
| pydcs package / class | chosen by you | `dcs/terrain/<pkg>/`, `export_map_projection.py` key, Retribution theater dir (by convention) | `sinai` / `Sinai` | `marianaislandswwii` / `MarianaIslandsWWII` |

`terrain_status.py <name>` prints the folder and theatre id from the DCS install.

Where the names must agree:
- **Beacons**: Retribution loads `resources/dcs/beacons/<mapper.get(name.lower(), name.lower())>.json`,
  where `name` is the theatre id and the mapper is `beacons_filename_mapper` in
  `game/dcs/beacons.py`. The import tool names files after the DCS folder, so when the
  folder isn't the theatre id, add a mapper entry (`"sinaimap": "sinai"`).
- **Menu thumbnail**: `TheaterLoader.menu_thumbnail_dcs_relative_path` builds
  `Mods/terrains/<pydcs_name or name>/Theme/icon.png`. That uses the theatre id where DCS uses
  the folder, so for Sinai and Marianas WWII it never resolves and `icon.gif` is always used.
  This is a known limitation; flag it, don't fix it inside this workflow.
- **Campaigns**: campaign yaml `theater:` is the Retribution theater directory name
  (case-insensitive), not the theatre id. The campaign `.miz` must be made on the same
  terrain.

## Files

pydcs (`dcs-retribution/pydcs`, branch `retribution`):

| File | What | How |
|---|---|---|
| `dcs/terrain/<pkg>/__init__.py` | `from .<pkg> import <Class>` | by hand |
| `dcs/terrain/<pkg>/<pkg>.py` | `Terrain` subclass: name, bounds, map view, temperatures | by hand (template below) |
| `dcs/terrain/<pkg>/airports.py` | one class per airfield, `ALL_AIRPORTS` | **generated**: `tools/airport_import.py` |
| `dcs/terrain/<pkg>/projection.py` | `TransverseMercator` parameters | **generated**: `scripts/fit_projection.py` (or the export tool) |
| `dcs/terrain/__init__.py` | `from dcs.terrain.<pkg> import <Class>` | by hand |
| `dcs/mission.py` | `elif imp_mission["theatre"] == "<id>": self.terrain = terrain_.<Class>()` | by hand, before the `else: raise` |
| `setup.py` | `'dcs/terrain/<pkg>',` in `packages` (alphabetical) | by hand. **Without it `pip install` ships pydcs without the terrain** (#16 needed a fix-up for this) |
| `tools/export_map_projection.py` | import, `ARG_TO_TERRAIN_MAP["<pkg>"]`, `CENTRAL_MERIDIANS["<pkg>"]` | by hand |

Retribution:

| File | What |
|---|---|
| `game/theater/theaterloader.py` | import `<Class>` from `dcs.terrain`, add `<Class>()` to `ALL_TERRAINS`. Without it, loading the info.yaml raises `KeyError`. |
| `resources/theaters/<pkg>/info.yaml` | timezone, daytime, climate (template below) |
| `resources/theaters/<pkg>/icon.gif` | 24×24 fallback icon for users who don't own the map |
| `resources/dcs/beacons/<folder>.json` | from `resources/tools/import_beacons.py`; a missing file raises `RuntimeError` when Retribution first reads the beacons |
| `game/dcs/beacons.py` | `beacons_filename_mapper` entry if the json name isn't `<theatre id>.lower()` |
| `changelog.md` | `* **[Campaign Design]** Added support for <name> terrain` |
| `requirements.txt` | pydcs pin, after the pydcs PR merges |
| `resources/theaters/<pkg>/landmap.p` | copied from a same-grid sibling, otherwise **out of scope** (see Landmap) |
| `resources/dcs/beacons/<other>.json` | only for terrains whose airports the pin bump changes (SKILL.md Phase 4, step 8) |

## pydcs templates

`dcs/terrain/<pkg>/<pkg>.py`, modelled on `marianaislandswwii` (#40):

```python
import dcs.mapping as mapping
from dcs.terrain.terrain import Terrain, MapView
from .airports import ALL_AIRPORTS
from .projection import PARAMETERS


class <Class>(Terrain):
    # <source for the temperatures, e.g. https://en.wikipedia.org/wiki/<City>#Climate>
    center = {"lat": <lat>, "long": <lon>}
    temperature = [
        (<jan low>, <jan high>),
        # ... 12 (low, high) pairs in °C, January first
    ]
    assert len(temperature) == 12

    def __init__(self):
        # From the terrain's MissionGenerator/nodesMap.lua nodesMapBorders.
        bounds = mapping.Rectangle(<maxX>, <minZ>, <minX>, <maxZ>, self)
        super().__init__(
            "<theatre id>",
            PARAMETERS,
            bounds,
            map_view_default=MapView(bounds.center(), self, 1000000)
        )
        self.bullseye_blue = {"x": 0, "y": 0}
        self.bullseye_red = {"x": 0, "y": 0}

        self.airports = {a.name: a(self) for a in ALL_AIRPORTS}
```

- `map_view_default` sets where Retribution's map opens (`map_center`). `bounds.center()` is
  fine for a compact map. For a map that is mostly sea, use a point near the airfields
  instead, as Marianas WWII does (`mapping.Point(x, z, self)`, DCS x is north).
- `center` is unused by Retribution. Keep it for consistency with the other terrains.

Placeholder `airports.py` (replaced by the import in Phase 3):

```python
# flake8: noqa
from typing import List, Type

from dcs.terrain import Airport

ALL_AIRPORTS: List[Type[Airport]] = []
```

Placeholder `projection.py` (replaced by `fit_projection.py`). The central meridian only
needs to be plausible: `6 * floor((lon + 180) / 6) - 177` for the map's longitude.

```python
# DO NOT EDIT:
# This file is generated by tools/export_map_projection.py.
from dcs.terrain.projections import TransverseMercator

PARAMETERS = TransverseMercator(
    central_meridian=<guess>,
    false_easting=0,
    false_northing=0,
    scale_factor=0.9996,
)
```

## DCS session

`scripts/dcs_session.py` is the normal way (SKILL.md Phase 2):

- `setup <key> [--only airports|coords] [--standlist FILE]` checks everything before it
  changes anything. It refuses if DCS is running, a session is already open, a backup
  from an earlier session is still in the backup folder, the key isn't registered,
  `me_map_window.lua` already has a dump hook, or `MissionScripting.lua` is empty. Then it writes the backups and a `session.json` to
  `~/dcs-terrain-export-backup` (`--backup-dir`) and makes the changes. If it fails
  halfway, it puts every file back from its backup.
  - The dump hook writes only while the terrain being exported is loaded (it checks
    `terrainDATA.getTerrainDATA('id')` against the pydcs `Terrain.name`), so placing
    an aircraft on another map can't overwrite the standlist. The standlist defaults
    to `~/standlist.lua`.
  - `MissionScripting.lua` is left alone when it already allows `io` and `lfs`, as
    Retribution players usually have it. Otherwise it's swapped for pydcs's copy.
  - The export mission comes from pydcs's own `create_mission()`.
- `restore` puts the backups back, checks each byte for byte, and deletes them only
  once every file is back, so a failed restore can be rerun. A file that still carries
  setup's change (the dump hook, or io/lfs still allowed in a swapped
  `MissionScripting.lua`) is always restored, even if it was edited during the session.
  A file that doesn't (a DCS update or repair during the session) is left as it is, and
  its backup is renamed `<name>.kept-<time>`. `terrain_status.py` warns about kept
  copies, and about backups left without a session, in the default backup folder
  (not in a custom `--backup-dir`). It then reports whether each export was written
  after `setup`. STALE means an old file from an earlier run; MISSING means the DCS
  step didn't happen, or it ran on the wrong terrain.
- `status` shows an open session. `terrain_status.py` also warns about one.
- The DCS path, Saved Games folder (including a moved Windows Saved Games folder and
  `dcs_variant.txt` variants such as `DCS.openbeta`) and pydcs checkout are found as `dcs_paths.py` describes. Each has
  an option and an environment variable.
- To test changes to the script, point it at a fake install: copy the two DCS files
  into `<tmp>/dcs/MissionEditor/modules/` and `<tmp>/dcs/Scripts/`, create
  `<tmp>/dcs/Mods/terrains/`, and pass `--dcs-dir`, `--saved-games` and `--backup-dir`,
  plus `--force` if DCS happens to be running. A setup then restore must leave both
  files byte-identical.

### Manual DCS session

For a human who wants to do it by hand. Fill in `<DCS>`, `<pydcs>` (absolute), `<py>`
(absolute), `<key>` (the `export_map_projection.py` key) and `<STANDLIST>` (an absolute,
user-writable path such as `C:\Users\<you>\standlist.lua`, with backslashes doubled in
the Lua line). Then give the human this text:

> **Before launching DCS**
> 1. Make backup copies of `<DCS>\MissionEditor\modules\me_map_window.lua` and
>    `<DCS>\Scripts\MissionScripting.lua`.
> 2. In `me_map_window.lua`, find `function createAircraft(aircraftType, mapX, mapY)`. Paste
>    this function **above** it:
>    ```lua
>    function dumpairportdata()
>        local S = require('Serializer')
>        local airdromedump = {}
>        for k, v in base.pairs(terrainDATA.getTerrainDATA('Airdromes')) do
>            local sList = Terrain.getStandList(v.roadnet, {"SHELTER","FOR_HELICOPTERS","FOR_AIRPLANES","WIDTH","LENGTH","HEIGHT"})
>            local info = {}
>            info["airport"] = v
>            info["standlist"] = sList
>            info["frequencies"] = AirdromeData.getAirdrome(AirdromeData.getAirdromeId(k))
>            airdromedump[k] = info
>        end
>        local f = base.io.open("<STANDLIST>", 'w')
>        if f then
>            local s = S.new(f)
>            s:serialize_simple2('airports', airdromedump)
>            f:close()
>        end
>    end
>    ```
>    Then add `dumpairportdata()` as the first line inside `createAircraft`.
> 3. In a terminal (PowerShell):
>    ```
>    cd <pydcs>
>    $env:PYTHONPATH = "."
>    <py> tools\export_map_projection.py --dcs "<DCS>" <key>
>    ```
>    It writes `Saved Games\DCS\Missions\export_<theatre id lowercased>.miz`, temporarily
>    replaces `<DCS>\Scripts\MissionScripting.lua`, and waits. **Leave it waiting.**
>
> **In DCS**
> 4. Launch DCS and open the Mission Editor. Open `export_<...>.miz`.
> 5. Place any aircraft on the map. Check that `<STANDLIST>` now exists. If clicking the map
>    does nothing, the Lua has an error: see `Saved Games\DCS\Logs\dcs.log`.
> 6. Fly the mission (if asked to save, save). Once it is running, check that
>    `Saved Games\DCS\coords.json` exists, then quit DCS.
>
> **Afterwards**
> 7. Press Enter in the terminal. This restores `MissionScripting.lua`. It then prints the
>    projection, or "Found errors in projection parameters". Either is fine: the agent
>    redoes that step.
> 8. Restore `me_map_window.lua` from your backup. If `MissionScripting.lua` is now
>    empty, restore it from your backup too.
> 9. Tell the agent the paths of `standlist.lua` and `coords.json`.

If only one of the two exports is needed (airports for a terrain pydcs already has),
skip the other half: steps 1-2, 4-5 and 8 for airports; steps 3-4 and 6-7 for coords.
For airports only, open any mission on the terrain in step 4.

## Tool bugs and gotchas

- **The tools import whatever `dcs` is first on `sys.path`.** Run pydcs tools from the
  pydcs root with `PYTHONPATH=.`, or they silently use the venv's pinned pydcs.
- **`import_beacons.py` needs `PYTHONPATH=.`** when run from the Retribution root
  (`ModuleNotFoundError: No module named 'game'` otherwise). It also rewrites the json of
  **every** installed terrain in the output directory, which is why Phase 4 writes to scratch.
  A fresh import that differs from the repo's file for another terrain is a separate
  refresh, unless the pin bump changed that terrain's airports (SKILL.md Phase 4, step 8).
- **Beacon ids the airports reference but the json lacks** (overview `N miss`, checklist
  WARN): those runways get no TACAN/ILS in Retribution (`runways.py` logs `Could not
  find data for ...`) and their channels aren't reserved. A re-import fixes it when DCS
  defines the beacon. In 2026-12, Kola lacked `airfield37_*` and a fresh import added
  exactly those. Sinai's 12 missing ids aren't in DCS's `beacons.lua` either, so a
  re-import can't fix them. Don't add beacons by hand.
- **A map with no beacons** (Marianas WWII: empty `beacons = {}`) gives `{}`. Commit it:
  Retribution raises if the file is missing, not if it's empty. A map with no `beacons.lua`
  at all makes the tool crash, so write `{}` by hand.
- **`export_map_projection.py`**:
  - Waits on `input()` for the whole DCS session. An agent can't run it unattended:
    without a terminal, the prompt gets EOF at once, and the tool restores
    `MissionScripting.lua` before DCS has started. `dcs_session.py` does the same steps
    without waiting.
  - Only fits the meridian in `CENTRAL_MERIDIANS`, and that table is not reliable: it
    says 23 for Kola, but Kola's `projection.py` uses 21. `fit_projection.py` tries every
    meridian within 15° and keeps the one that fits.
  - Writes `dcs/terrain/projections/<key>.py`, not `dcs/terrain/<pkg>/projection.py`.
  - Needs `--dcs` (it crashes without it) and the terrain class to import, which is why
    Phase 1 creates placeholders first.
  - Backs up `MissionScripting.lua` only if it differs from pydcs's copy. If it doesn't,
    its "restore" writes an **empty** file. That happens after an interrupted run, and
    also for any Retribution player whose own desanitized file matches pydcs's
    byte for byte. That's why the manual steps back the file up first.
    `terrain_status.py` warns about an empty file. Restore it from the backup (a DCS
    repair would also resanitize it, which Retribution doesn't want).
  - Saves the mission under `Saved Games\DCS` even for OpenBeta (it sets the OpenBeta path
    only after saving).
- **`airport_import.py`**:
  - Writes with the default Windows encoding. Use `PYTHONUTF8=1` or non-ASCII airport
    names break.
  - Class names come from display names (`safename`). Two airfields with the same display
    name produce duplicate classes, and one silently replaces the other in
    `terrain.airports`. Display name `"H"` becomes `Helipad_<id>`. `terrain_status.py`
    flags duplicates. Fix them by improving `safename` or the import (and say so in the PR),
    not by editing `airports.py`.
  - Unpacks exactly four ATC frequencies. A different count is a crash: report it, don't
    guess the radio.
  - Its docstring says to write `C:\standlist.lua`. Writing to `C:\` can fail without admin
    rights, so the instructions above use a user-writable path.
- **No landmap**: `load_landmap` logs `Failed to load landmap` with a traceback and
  returns `None`. `is_on_land` is then always true and `is_in_sea` always false, so
  ground objects and front lines can end up in water. The theater still loads and
  generates.
- **Line endings**: generated files are written with CRLF on Windows; `core.autocrlf=true`
  normalises them. If every line shows as changed, see update-pydcs's reference.
- **Which pydcs the venv uses**: `pip install <pydcs>` without `-e` copies the checkout,
  so pydcs edits don't reach Retribution until you reinstall. A default editable install
  (`-e` without `editable_mode=compat`) uses an import hook that mypy can't see, which
  gives hundreds of `import-not-found` errors. `pip install -r requirements.txt` swaps
  in the pinned copy, replacing either.
- **flake8 on pydcs**: `--extend-exclude` given on the command line replaces the
  `extend-exclude` list in `setup.cfg`, so tests, tools and the generated unit files are
  linted (thousands of false failures). To skip a local `build/`, use
  `--exclude .git,__pycache__,build`.

## info.yaml

Start from the most similar existing terrain (same region or a sibling map) and change
what you can source. Example from `resources/theaters/iraq/info.yaml`:

```yaml
---
name: <theatre id>          # must be the pydcs Terrain.name; or use a display name here plus pydcs_name: <theatre id>
timezone: +3                # real-world standard offset in hours, no DST
daytime:                    # [start hour, end hour], local time
  dawn: [5, 7]
  day: [7, 17]
  dusk: [17, 19]
  night: [20, 4]
climate:
  day_night_temperature_difference: 15.26   # °C
  seasons:
    winter:                 # winter and summer must have pressure and temperature
      average_pressure: 30.02               # inHg
      average_temperature: 13.6             # °C
      weather:              # relative weights, not percentages
        thunderstorm: 1
        raining: 15
        cloudy: 40
        clear: 40
    spring: {...}           # pressure/temperature optional for spring and fall
    summer: {...}
    fall: {...}
  turbulence:               # copy from a terrain with a similar climate, and say which
    high_avg_yearly_turbulence_per_10cm: 11
    low_avg_yearly_turbulence_per_10cm: 2.3
    solar_noon_turbulence_per_10cm: 1.5
    midnight_turbulence_per_10cm: -2.5
```

The loader raises if any required value is missing. `terrain_status.py --load` loads
it. For a variant of an existing map (Marianas WWII ↔ Mariana Islands), copy the sibling's
file and change only `name` (and `pydcs_name`, if it has one). Marianas WWII uses
`name: Marianas WWII` with `pydcs_name: MarianaIslandsWWII`.

## Icon

DCS's `Theme/icon.png` (86×86 for Marianas WWII) is a tile with a soft drop shadow. GIF
has only 1-bit transparency, so a plain resize turns the shadow into noisy edge pixels,
and Pillow drops the alpha. Crop to the opaque tile, then quantize with an explicit
transparent index. Run with `<py>` from `<ret>`:

```python
from PIL import Image

src = r"<DCS>/Mods/terrains/<folder>/Theme/icon.png"
im = Image.open(src).convert("RGBA")
im = im.crop(im.getchannel("A").point(lambda a: 255 if a > 200 else 0).getbbox())
im = im.resize((24, 24), Image.LANCZOS)
transparent = im.getchannel("A").point(lambda a: 0 if a >= 128 else 255)
gif = im.convert("RGB").quantize(colors=255, method=Image.Quantize.MEDIANCUT)
gif.paste(255, mask=transparent)
gif.save(r"resources/theaters/<pkg>/icon.gif", transparency=255)
```

A fully opaque result is fine, as most existing icons are. Use `icon.png`, not
`icon-38x38.png`: the larger source gives a sharper 24×24. The existing icons are 24×24
GIFs (Germany CW's is 38×38). The DCS icons are a different art style from the old
fallback icons. Render the result enlarged next to an existing icon, and show it to the
human.

## Re-exporting airports for a supported terrain

DCS updates sometimes add or rename airfields (e.g. pydcs `f4df505` "Export new GCW
airfields", `151176c` "New Kola airfields"). Run `dcs_session.py setup <key> --only
airports` (coords don't change), then `airport_import.py -t <pkg>`, and diff
`airports.py`. Marianas WWII, re-exported in DCS 2.9.34 (2026-12-31), came out identical
to its #40 export, so there was no pydcs PR. Then:
- **Renamed or removed airport classes break old saves**, because saves pickle airport
  classes by module path and name. For each one, add old→new to
  `_handle_airport_migrations` in Retribution's `game/persistency.py` (precedents: Sinai
  `Palmahim` → `Palmachim`, Kola, Falklands, Germany CW). A removed airport can map to
  `dcs.terrain.Airport`, as Syria's helipads do.
- Campaign `.miz` files reference airports by id, so check campaigns on that map when ids
  change.
- `terrain_status.py` doesn't detect renames. Compare class names in the old and new
  `airports.py` yourself.
- New airfields often bring new runway beacon ids. Re-import that terrain's beacons in
  the Retribution PR that bumps the pin (the overview's `N miss` column).

## Landmap

**Same-grid variant:** reuse the sibling's file. Two terrains share a grid when pydcs
gives them the same `projection.py` and DCS the same `nodesMapBorders`. The pydcs
`bounds` can still differ, because older terrains used rounded bounds. Copy the
sibling's `landmap.p`, then run `terrain_status.py <name> --load`. It lists airfields
outside the land zones and inside sea zones. Put them in the PR. For Marianas WWII,
Charon Kanoa, a beach strip, is 21 m outside the land zones. Pagan is in a sea zone,
as Pagan Airstrip already is on Mariana Islands. Note that
`ConflictTheater.landmap_path_for_terrain_name` (used only for saves pickled without
`landmap_path`) matches theater directories by substring. A new terrain's saves always
store the path, so it doesn't matter for them.

**Otherwise it's out of scope for now.** `resources/theaters/<pkg>/landmap.p` holds the inclusion, exclusion and sea zones. The
recommended way is GIS shapefiles in `unshipped_data/arcgis_maps/<pkg>/` and
`resources/tools/arcgis_landmap_import.py <pkg>` (wiki: "Creating shape files in QGIS for
map data"). The legacy `generate_landmap.py` writes to `resources/<name>landmap.p`, not the
theater directory, so the file has to be moved. Report the landmap as follow-up work in
the PR.

## Not covered

- **Campaigns.** Without a campaign the map isn't selectable in the new-game wizard.
  Campaign creation is separate work (wiki: campaign design pages).
- **Plugins.** `resources/plugins/base/Moose.lua` has per-map tables (`DCSMAP`,
  `AIRBASE.<map>`). An older Moose may not know a new map. Updating plugins is separate.
- **Pretense** uses the landmap's sea zones and needs a landmap.

## Past terrain additions

| Terrain | pydcs | Retribution | Notes |
|---|---|---|---|
| Marianas WWII | `fd59efb` (#40) | branch `terrain-marianaislandswwii` (2026-12-31) | Bounds from nodesMapBorders, map view near the airfields, projection same as Mariana Islands. Example of a well-documented PR. Retribution reuses Mariana Islands' info.yaml and landmap, has an empty beacon file (`marianaswwii.json` via the mapper), and its pin bump brought in Germany CW and Kola airfields whose beacons had to be re-imported. |
| Germany Cold War | `32ae0a0` (#16) | `9a00a60c` (#518) | Forgot `setup.py` at first. Beacon file named after the package, so `germanycw → germanycoldwar` mapper. Also shipped a landmap from shapefiles. |
| Iraq | `8daba39` | `9c50c062` | Shows the minimal Retribution diff: loader, beacons, theater dir, landmap, changelog. |
| Afghanistan | `4067a58` | `8918d4e6`, beacons `6238830a` | Landed in several PRs. |
| Kola | `d64366b` (#4) | | |

`git show --stat <commit>` in the matching repo shows the shape of each change.

## Testing the skill

`fit_projection.py` can be checked without DCS. Build a synthetic `coords.json` from a
supported terrain's own airports and projection: for the origin and each airport, take
`mapping.Point(x, z, terrain).latlng()`. Then confirm the script recovers that terrain's
`projection.py`. It does for Kola (21), Iraq (45) and Germany CW (21). For a full replay of
the Retribution half, use a terrain whose pydcs package is merged but which the pinned
pydcs and Retribution don't have yet. `dcs_session.py` can be tested on a fake install
(see "DCS session").
