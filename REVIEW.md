# Reviewing changes to DCS Retribution

This is the checklist for reviewing a diff before it is committed or opened as a PR, whether
the reviewer is an AI agent or a person. It comes from roughly 200 past PRs: what maintainers
asked for in review, and what broke after merge and needed a follow-up fix. The PR numbers
are there so you can look up the original discussion.

## How to review

1. **Use a fresh context.** The agent that wrote the change should not be the one grading it.
   Use a subagent, a separate session, or `/code-review`, and give it the diff plus this file.
2. **Try to break it, don't summarize it.** For every finding, name the concrete state or
   input that fails, for example "a save from 1.5 with a squadron mid-transfer",
   "a neutral control point", "an OPFOR carrier", "the mod not installed".
3. **Report only what you verified.** Read the surrounding code before claiming a bug. Mark
   anything you could not confirm as a question.
4. **Fix and re-review** until no real findings remain. Then state in the PR what was
   reviewed and what was tested in DCS (see the end of this file).

## 1. Save compatibility (the most common post-merge fix)

Saves are pickles of the whole `Game`. Players carry campaigns across releases, so any
change to a pickled class or a name stored in a save can make old campaigns fail to load.
About a dozen commits since mid-2025 exist only to repair this (#759, #755, #700,
#648, #553, "fix save compat" ×3, renamed airports in AFG and Sinai).

- **New attribute on a pickled class** (`Game`, `Coalition`, `ControlPoint`, `Flight`,
  `Package`, `Squadron`, TGOs, settings): old saves won't have it. Default it in
  `game/migrator.py` (`try_set_attr`) or in `__setstate__`. Don't rely on `__init__`.
- **Renamed or removed class, module or enum member**: map the old path in
  `MigrationUnpickler.find_class` in `game/persistency.py`.
- **Renamed or removed unit variant** (unit yaml `variants:` key, or a mod unit id): add the
  old→new mapping to `_migrator()` in `game/dcs/groundunittype.py`, `aircrafttype.py` or
  `shipunittype.py`. Never just delete a variant (#693, #464, #938). A mod unit that moved
  into base DCS (the `CHAP_*` units) migrates in `groundunittype.py`, while a rename inside
  the mod is handled in `persistency.py` (#856).
- **Renamed or removed airport or terrain** after a pydcs bump: add it to
  `_handle_airport_migrations`.
- **Settings**: renaming a settings field or changing its type needs a migration (#755). A
  new setting needs a sensible default for saves that predate it.
- **Campaign templates**: a generated campaign is deliberately detached from its template.
  Don't "refresh" a save from the campaign yaml on load (#859). If the change needs new
  campaign data, bump `CAMPAIGN_FORMAT_VERSION` in `game/version.py`.
- **Test it**: create a campaign on `dev`, save, switch to the branch, load it and press
  Take Off. Maintainers ask for this on every migration-heavy PR (#856).

## 2. Correctness the reviewers keep catching

- **Every side and kind of control point.** Code written for blue often breaks for red,
  neutral, off-map, carrier/LHA, FOB/FARP or captured bases. The neutral-base work needed
  several follow-up fixes (kneeboard, Pretense, UI `is_ownfor`, divert airfields). Check
  `player`/`neutral` ordering, ownership changes during the turn (#741: a transfer
  destination captured mid-turn), and OPFOR (#410, #558).
- **Parallel code paths that must change together.** Mission generation has twins: the
  normal generators and `game/pretense/` (#854 fixed one and left Pretense flights on the
  old country; #464, #435). Carrier and LINK4 lists are repeated in `controlpoint.py`,
  `tgogenerator.py` and the Pretense generators (#435). AI and player flights take
  different branches (#491, #820). When the diff edits one twin, grep for the other.
- **Data the loader never reads.** New yaml keys or flags must be wired through the loader
  dataclass, or they silently do nothing (#892: `hide_on_mfd` in group yaml was a no-op).
  Follow each new field from file to use site.
- **End-of-list and empty cases.** Final waypoint, empty geometry, no aircraft, exhausted
  channels or callsigns (#788, #776, #657, #699). Unbounded retry loops (#699).
- **Ordering dependencies at generation time.** Group IDs and units exist only after spawn.
  Code that reads them earlier fails silently (#668 escort leash).
- **Units and conversions.** Seconds vs minutes (#69), percent vs fraction (#637, #880),
  integer settings that can't go below 1, metres vs feet vs NM.
- **Exceptions.** Catch the specific error (#699). Don't swallow errors in loaders, and
  don't crash the whole air wing or layout set over one bad entry either; log and skip
  (#437, #652). An empty `aircraft:` key is an authoring error and should still raise (#890).
- **Performance.** `each_valid_method` and planner code run per turn, so avoid heavy
  filtering in generators (#678). pydcs parking calculation is expensive and should run only
  at mission generation (#740). Spawned ground units cost CPU in DCS, so cap counts (#859).
  Stagger simultaneous missile launches (#872).

## 3. DCS and AI behaviour

Behaviour that type-checks can still be wrong in DCS. Reviewers in this repo play the game
and catch most of these from domain knowledge.

- **Task and option side effects.** `Expend.All` plus group attack sends every HARM at one
  radar (#562, #731). Changing RTB or weapon options breaks other loadouts such as Mk82s
  (#746). An aircraft given a task it can't do in DCS raises at generation (#346, #435, #125).
- **AI loadouts aim at effectiveness, not history.** Defaults use the best available
  standoff/PGM, and era limits come from the restrict-by-date feature (#847, #815). Don't
  "historicise" default payloads.
- **Lua and the DCS scripting API.** Verify every API call exists (#850: there is no
  `Group.getByID`). Close file handles on every path, never truncate `state.json` while
  probing, don't spam `messageAll` in retry loops (#698). Restore ROE when a tracked group
  dies (#668).
- **Plugins**: `plugin.json` mnemonic is alphanumeric/underscore only (#558, #559, #560),
  matches `plugins.json` (#349), and optional scripts default to off (#575). Don't
  accidentally drop existing entries from `plugins.json` (#592), and watch for conflicts
  with existing features such as CTLD autolase (#565).
- **Mods**: follow `.claude/skills/mod-support/SKILL.md`. Common misses: hand-written
  weapons instead of a pydcs export (#194, #663, #484), mod weapons referenced through
  `Weapons` instead of the mod's class (#277, #496, #120), unit yaml filename not matching
  the DCS id (#645), radios declared for an aircraft without a radio panel (#658, #360),
  missing `@vehicle_mod` (#693), mod version not updated in `QGeneratorSettings.py` (#856),
  two incompatible packs enabled at once (#851, #940).
- **Payloads**: names use `Retribution <FlightType value>` (#435). CLSIDs must exist (#918,
  #826) and `unitType` must match the aircraft (#889).

## 4. Scope and design

- **One task per PR.** Unrelated commits, stale branches and mixed features are the most
  common non-code review comment (#967, #975, #914, #779, #776, #757, #843). Look for
  changes outside the stated purpose, including stray files such as `package-lock.json`
  (#663), `.gitignore` entries for personal campaigns (#645, #435), or deleted files (#440).
- **Smallest change that works.** Maintainers regularly ask "can this be an `or` / a swapped
  `<`?" instead of new methods (#926, #789). A 4k-line PR is very hard to review, so split
  it into a stack (#926).
- **Right place.** Planner filters belong in `ObjectiveFinder`, `BattlePositions` or
  `TheaterState`, not inline in tasks (#678, #677). Lua belongs in the base script, not
  string-built in Python (#668). Migrations go in the migrator (#643, #700). Avoid module
  globals (#843). Import types only under `TYPE_CHECKING` when used only for hints (#843).
- **No dead or duplicated code.** Duplicate assignments, double FAC tasks, unused variables
  and leftover commented-out code (#699, #634, #674, #656). Repeated aircraft lists should
  become data (#491).
- **Configurable, not forced.** Behaviour changes that some groups won't want go behind a
  setting with the current behaviour as default (#794, #656, #593, #843).
- **Comments.** Keep them short. Long AI-written comment blocks get pushback (#857). A
  comment or docstring must match what the code actually does (#685, #657, #854).

## 5. Tests and checks

- CI runs `black --check .`, `mypy game`, `mypy tests` and `pytest tests`. Run them locally
  first (#860, #496, #435).
- Bug fixes get a regression test where it's practical. Tests should fail without the fix,
  and should not use allowlists that pass silently when new data is added (#893). Reset
  every cache a test depends on (#889).
- JSON and yaml must parse (#24), and indentation must not switch spaces to tabs (#484,
  #410).

## 6. What the PR must say

- **How it was tested in DCS**: version, campaign, what was flown or generated, and the
  result. For refactors or performance changes, say how you showed the output was unchanged
  (#876). Before/after load times for anything on the turn path (#740).
- **Save compat**: whether old saves were loaded.
- **Changelog**: user-facing changes get a line in `changelog.md` under the upcoming version,
  in the right section (features vs bug fixes, #921). No entry is needed for refactors or
  for bugs that never shipped. This is the single most frequent review request.
- **AI review**: what review was run and what it found, so the maintainer doesn't repeat it.
