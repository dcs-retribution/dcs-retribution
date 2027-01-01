---
name: new-terrain
description: Add or update support for a DCS terrain (map) module in pydcs and DCS Retribution. Covers the pydcs terrain package (airports export, map projection, registration), then Retribution's theater loader, info.yaml, fallback icon, beacons, landmap reuse for sibling maps and changelog, through PRs to both repos. Use when a maintainer says "add/support terrain X", "new map module", "Retribution doesn't list map X", "update terrain X", or works from the wiki's New-terrain-module-checklist. Also covers a terrain that pydcs already has but Retribution doesn't, and re-exporting airports after DCS changes a map. Not for drawing a new landmap (still done by hand in GIS), new DCS versions (update-pydcs) or mods (mod-support).
---

# Add or update a terrain

The work touches **two repos** and needs **one DCS session with a human** (it changes DCS
install files and needs the Mission Editor). You do everything else, stop at the marked
checkpoints, and finish with a report.

```
[you] status + names ─► [you] pydcs scaffold/check ─► [human] DCS session ─► [you] import airports,
                                                  (airports [+ coords])     fit projection, checks ─► CHECKPOINT: pydcs PR
                                                                                                    │ (if anything changed; merged)
       [you] Retribution: loader, info.yaml, icon, beacons, landmap, changelog, pin ◄──────────────┘ ─► CHECKPOINT: PR
```

Read [reference.md](reference.md) for the names table, file templates, tool bugs and past
examples. `scripts/terrain_status.py` is your work list and your final check: it prints OK,
TODO and WARN for every step below. `scripts/dcs_session.py` prepares DCS for the exports
and restores it afterwards.

## Hard rules

1. **Do not touch the DCS install or launch DCS** unless the human explicitly asks you to.
   If they ask, make the changes only with `dcs_session.py setup`, and undo them only
   with `dcs_session.py restore` once DCS has exited. Never edit DCS files by hand.
2. **No pushes, PRs or merges without explicit approval.** Commit locally, then stop at the
   checkpoint and ask.
3. **Pin only merged commits.** `requirements.txt` points at a commit on
   `dcs-retribution/pydcs` `retribution`, never at a fork or unmerged branch.
4. **Don't edit generated files by hand.** `airports.py` comes from `tools/airport_import.py`,
   `projection.py` from `scripts/fit_projection.py`. If the output is wrong, fix the input or
   the tool and regenerate.
5. **Only the beacon files this PR needs.** `import_beacons.py` rewrites the beacon file of
   every installed terrain. Commit the new terrain's file, plus the file of any terrain
   whose airports the pin bump changes (Phase 4, step 8). Refreshing other terrains'
   beacons is a separate PR.
6. **Don't make up data.** Climate, timezone and temperatures come from a cited source or
   from a sibling terrain, and the PR says which. Mark estimates `# TODO: Find real-world
   data`, as `germanycw/info.yaml` does.
7. **Don't draw a landmap.** Don't generate `landmap.p` and don't fake one. The one
   exception: a variant on the same grid as a supported terrain (same `projection.py` and
   `nodesMapBorders`, e.g. Marianas WWII and Mariana Islands) reuses that terrain's file.
   Otherwise, report the landmap as follow-up work.

## Setup words

The skill works on any maintainer's machine. Find these once, and use them in every command:

| Word | What | How to find it |
|---|---|---|
| `<ret>` | Retribution checkout | the repo containing this skill |
| `<pydcs>` | pydcs checkout (has `dcs/terrain/` and `tools/airport_import.py`) | `terrain_status.py` prints the one it found: `--pydcs`, `$PYDCS_DIR`, a sibling `../pydcs`, or the checkout the venv imports `dcs` from. If there's none, clone `dcs-retribution/pydcs`, branch `retribution` |
| `<py>` | the Python of Retribution's virtualenv (has pyproj, lupa, Pillow, pytest, mypy) | `venv/` or `.venv/` in `<ret>` (`Scripts/python.exe` on Windows, `bin/python` elsewhere), or ask |
| `<dcs>` | DCS install | `terrain_status.py` prints it: `--dcs-dir`, `$DCS_DIR`, the registry, or common folders |
| `<up>` | the remote whose URL is `dcs-retribution/<repo>`, in each repo | `git remote -v`. It's `origin` if the maintainer cloned the real repo, often `upstream` if they cloned a fork |

PRs come from the maintainer's fork if they have one. If they don't and can't push to the
real repo, ask how they want to open PRs.

## Phase 0: Preflight and names

1. Both working trees clean, or at least nothing that would end up in these commits. Fetch
   `<up>` in both repos. pydcs work branches from `<up>/retribution`, Retribution work
   from `<up>/dev`.
2. Run the overview and find the terrain:
   ```
   <py> .claude/skills/new-terrain/scripts/terrain_status.py
   ```
   A terrain installed in DCS with `-` in the other columns is unsupported. Then run it
   with the terrain's name for the checklist.
3. **Find out what exists already.** The checklist prints "already on
   `<up>`/retribution" when pydcs has the package. Also search open PRs in both repos for
   the map name.
   - **New terrain** (no pydcs package): do every phase.
   - **pydcs has it** (merged, maybe not yet in Retribution's pin): don't skip ahead.
     The map may have changed in DCS since the export (new or moved airfields, parking).
     Phase 1 is a check (nothing to scaffold). Phase 2 is airports only, because coords
     don't change once the projection is right. Phase 3 imports and diffs `airports.py`.
     If nothing changed, there's no pydcs commit and no pydcs PR. If something did, see
     reference.md, "Re-exporting airports". Then do Phase 4.
4. Write down the **three names** (see reference.md, "Names"): the DCS folder, the theatre
   id from `entry.lua` (this becomes `Terrain.name`), and the pydcs package and class name.
   For a new terrain, confirm the package and class names with the human if they aren't
   obvious.
5. The terrain must be installed in this DCS to do Phase 2. If it isn't, stop and say so.
   A trial of the map works.

## Phase 1: Scaffold (or check) the pydcs terrain

```
cd <pydcs>
git switch -c terrain-<pkg> <up>/retribution
```

**pydcs already has the package:** check that the checklist's pydcs section is all OK
and that the class imports (the command at the end of this phase). Read `<pkg>.py`
against the template: a sourced temperature table and a sensible `map_view_default`.
Then go to Phase 2.

**New terrain:** create the package from the templates in reference.md:

- `dcs/terrain/<pkg>/__init__.py`, `<pkg>.py` (the `Terrain` subclass),
  `airports.py` (placeholder: empty `ALL_AIRPORTS`), `projection.py` (placeholder: your
  best-guess central meridian with false easting/northing 0).
- In `<pkg>.py`: `name` is the theatre id. Take `bounds` from the checklist's
  "nodesMapBorders -> pydcs bounds" line. Pick `map_view_default` where campaigns will be
  fought, not open sea (see the template comment). For `temperature`, use 12 monthly
  (low, high) °C pairs from a real-world station on the map, with the source in a comment.
- Register it in `dcs/terrain/__init__.py`, `dcs/mission.py` (theatre branch), `setup.py`
  (packages) and `tools/export_map_projection.py` (import, `ARG_TO_TERRAIN_MAP`,
  `CENTRAL_MERIDIANS`).

Check that it imports with the **local** pydcs. Otherwise a pydcs installed in the venv
could shadow it:
```
cd <pydcs>
PYTHONPATH=. <py> -c "import dcs; print(dcs.terrain.<Class>().name)"
```
Rerun the checklist. For a new terrain, everything in the pydcs section should be OK
except the two placeholders.

## Phase 2: The DCS session (human checkpoint)

One DCS launch produces both exports. The Mission Editor dumps the airports
(`standlist.lua`) when an aircraft is placed. The export mission writes `coords.json`
when it runs. A terrain pydcs already has needs only the airports
(`--only airports`).

1. Give the human the two options, and wait for their answer:
   - **They run it:** give them the commands below.
   - **They ask you to:** run `setup` yourself (hard rule 1), then give them the DCS
     steps it prints.
   ```
   <py> .claude/skills/new-terrain/scripts/dcs_session.py setup <key> [--only airports]
   <py> .claude/skills/new-terrain/scripts/dcs_session.py restore      # after DCS has exited
   ```
   `<key>` is the terrain's key in `export_map_projection.py`. `setup` backs up what it
   changes and prints the paths and the DCS steps. If they want to do it all by hand,
   use reference.md, "Manual DCS session".
2. **Stop and wait** until the human says DCS is closed. Then run `restore` (or ask them
   to). It refuses while `DCS.exe` is still running. Shutdown can take a minute, so
   check again. It verifies the restored files byte for byte and reports whether
   `standlist.lua` and `coords.json` were written during this session. A STALE or
   MISSING export means a step in DCS didn't work: find out which before going on.
3. Run the checklist. Its "DCS install hooks" section must show no WARN.

## Phase 3: Import, fit, check

From `<pydcs>`:

1. **Airports:**
   ```
   PYTHONPATH=. PYTHONUTF8=1 <py> tools/airport_import.py -t <pkg> "<standlist.lua>"
   ```
   For a terrain pydcs already has, compare with the merged file. Line endings don't
   count: `git status` is enough when `core.autocrlf` is on. Otherwise compare without
   CRs. A renamed or removed airport class needs a save migration (reference.md,
   "Re-exporting airports").
2. **Projection** (new terrain only):
   ```
   <py> <ret>/.claude/skills/new-terrain/scripts/fit_projection.py --write dcs/terrain/<pkg>/projection.py
   ```
   It must print `RESULT: OK`. Set `CENTRAL_MERIDIANS["<key>"]` in
   `tools/export_map_projection.py` to the fitted meridian. If
   `dcs/terrain/projections/<key>.py` exists (written by the pydcs tool), delete it.
3. **Check:** from `<ret>`,
   `<py> .claude/skills/new-terrain/scripts/terrain_status.py <name> [--coords "<coords.json>"]`.
   The pydcs section must have no TODO. Duplicate airport names or a projection miss are
   real bugs; see reference.md, "Tool bugs".
4. **Round trip:** save a mission on the terrain and load it back. This exercises
   `mission.py`:
   ```
   PYTHONPATH=. <py> -c "import dcs, tempfile, os; p = os.path.join(tempfile.mkdtemp(), 't.miz'); dcs.Mission(dcs.terrain.<Class>()).save(p); m = dcs.Mission(); m.load_file(p); print(m.terrain.name, len(m.terrain.airports))"
   ```
5. **pydcs CI checks**, from `<pydcs>` with `<py>`: `mypy dcs`, `pytest`, and both flake8
   commands from `.github/workflows/pythonpackage.yml`. Install flake8 into the venv if
   it's missing. If the checkout has a `build/` directory (left by a pip install), add
   `--exclude .git,__pycache__,build`. Don't use `--extend-exclude` on the command line:
   it replaces the list in `setup.cfg` and lints thousands of excluded lines.
6. Commit: `Add <Class> terrain`, or `Re-export <Class> airfields`. If nothing changed,
   there is nothing to commit. Say so and go to Phase 4.
7. **CHECKPOINT** (only if there's a commit): show the diff stat, airport count and check
   results. Ask whether to push to the human's fork and open a PR against
   `dcs-retribution/pydcs` `retribution`. The PR says how the projection was checked
   (fit error, airport positions) and how the airports were exported. Do not bump the
   Retribution pin until this PR is merged. You can do Phase 4 against the local pydcs
   meanwhile.

## Phase 4: Retribution

```
cd <ret>
git switch -c terrain-<pkg> <up>/dev
<py> -c "import dcs; print(dcs.__file__)"
```
That should point into `<pydcs>`, which means the venv has an editable install of the
checkout. If not, install it:
`<py> -m pip install -e <pydcs> --config-settings editable_mode=compat` (with uv:
`uv pip install -e <pydcs> --config-settings editable_mode=compat`). Compat mode keeps
pydcs visible to mypy. A plain (non-editable) install also works, but then you'd
reinstall after every pydcs change.

1. **Loader:** import the class and add `<Class>()` to `ALL_TERRAINS` in
   `game/theater/theaterloader.py`.
2. **Beacons:** run the import into a scratch directory, never straight into the repo:
   ```
   PYTHONPATH=. <py> resources/tools/import_beacons.py --export-to <scratch> "<dcs>"
   ```
   Copy only `<dcs folder, lowercased>.json` to `resources/dcs/beacons/`. If that name
   isn't `Terrain.name.lower()`, add the pair to `beacons_filename_mapper` in
   `game/dcs/beacons.py`. The checklist prints the exact entry. A map with no beacons gives
   `{}`. That's valid, and the file must still exist.
3. **Theater:** create `resources/theaters/<pkg>/info.yaml` (template and field guide in
   reference.md). `name:` is the theatre id, or a display name with `pydcs_name:` set to
   the theatre id. The directory name is what campaign yaml uses as `theater:`.
4. **Landmap:** if the terrain is a variant on a supported terrain's grid (hard rule 7),
   copy that terrain's `landmap.p` into the theater directory. Otherwise, skip it.
5. **Icon:** make `resources/theaters/<pkg>/icon.gif`, 24×24, from the DCS
   `Theme/icon.png`, with the snippet in reference.md. Show it to the human to approve.
6. **Changelog:** under the top version's `## Features/Improvements`:
   `* **[Campaign Design]** Added support for <display name> terrain`.
7. **Checks:**
   ```
   <py> .claude/skills/new-terrain/scripts/terrain_status.py <name> --load
   <py> -m pytest tests
   <py> -m mypy game
   <py> -m mypy tests
   <py> -m black --check .
   ```
   Expected remaining items: the pin TODO until pydcs is merged, the landmap WARN for a
   map with no sibling, and the thumbnail WARN when the DCS folder differs from the
   theatre id. With a reused landmap, `--load` lists airfields outside its land zones.
   Report them, don't edit the landmap. Commit `Add <display name> terrain`.
8. **The pin**, once the pydcs package is merged (and any pydcs PR from Phase 3):
   - List what else the new pin brings in:
     `git -C <pydcs> log --oneline <old pin>..<new pin>`. Name other work in the PR (a
     DCS export, API changes). If the range contains an `update dcs to` commit, also run
     update-pydcs's Phase 4 checks. If it contains a later revert, pin after the revert.
   - For every terrain whose `airports.py` the range changes: compare class names between
     the two commits, because a removed or renamed class needs a save migration. Then run
     the overview. A terrain whose beacons column says `N miss` gets its beacons
     re-imported in this PR, and only its file is committed (hard rule 5). Re-importing
     needs that terrain installed in DCS: ask the human to install or trial it. If a
     fresh import doesn't have the ids either, DCS doesn't define them. Note that in the
     PR.
   - Set the pin, then run `<py> -m pip install -r requirements.txt`. This replaces an
     editable pydcs with the pinned copy, which is what CI tests. Run the step 7 checks
     against it, then reinstall the editable checkout if you use one. Commit
     `Bump pydcs for <display name>`.
9. **AGENTS.md "Before you commit"**: fresh-context review with REVIEW.md. Save
   compatibility isn't affected by a new terrain, but it is by a pin bump that renames
   airports (see reference.md).
10. **CHECKPOINT:** ask before pushing and opening the PR against `dev`. The PR description
    covers: the pydcs PR link, where the info.yaml data came from, the landmap (reused
    from X, with the airfields `--load` flagged, or none yet and what that means), what
    the pin bump brings in, whether a campaign exists (without one, players can't pick the
    map), and how it was tested in DCS. If it wasn't tested in DCS, say so.

## Phase 5: Final report

```
## Terrain: <display name> (<theatre id>)
- Names: DCS folder <folder>, theatre id <id>, pydcs dcs.terrain.<pkg>.<Class>, Retribution resources/theaters/<pkg>
- pydcs: <new | re-exported: changed/unchanged>, branch <name>, commit <sha or "none">, <n> airports, projection cm <cm> (fit <err> m), checks: mypy ✓/✗ flake8 ✓/✗ pytest ✓/✗, PR: <link, "awaiting approval" or "not needed">
- Retribution: branch <name>, pin: <hash or "pending pydcs merge">, beacons: <n>, landmap: <reused from X / none>, checks: ...
- Pin bump brings in: <other PRs>; other terrains' beacons re-imported: <list or none>
- Data sources: temperatures <source>, info.yaml <source / copied from X>
- terrain_status.py: <n> TODO, WARNs: <list>
- Follow-up: landmap (if none), campaign, <thumbnail if WARN>
- Needs a human: <anything ambiguous>
```

Never report a check as passing unless you ran it and saw it pass.
