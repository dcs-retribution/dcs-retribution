# Agent guide for DCS Retribution

Instructions for AI coding agents (Claude Code, Copilot, Cursor, Codex, ...) working in this repo.

## Maintainer workflows

Step-by-step workflows live in `.claude/skills/<name>/SKILL.md` (Agent Skills format). Any
agent can follow them: read the `SKILL.md`, then any files it links to. Helper scripts are
Python; run them with the repo venv.

| Workflow | When | File |
|---|---|---|
| Update pydcs to a new DCS version | New DCS patch; "update/bump pydcs" | [.claude/skills/update-pydcs/SKILL.md](.claude/skills/update-pydcs/SKILL.md) |
| Add or update a mod | New mod, new mod version, mod units moved to base game | [.claude/skills/mod-support/SKILL.md](.claude/skills/mod-support/SKILL.md) |
| Add or update a terrain (map) | New DCS map module; a map pydcs has but Retribution doesn't; re-export a terrain's airports | [.claude/skills/new-terrain/SKILL.md](.claude/skills/new-terrain/SKILL.md) |
| Nightly, beta and release builds | "cut a beta", "release", hotfix, build numbers | [docs/dev/releasing.md](docs/dev/releasing.md) |

Planned: landmap generation for new terrains (wiki *Creating shape files in QGIS for map data*).

## Before you commit or open a PR

Maintainer review time is the bottleneck in this repo: one maintainer does most reviews, and
PRs wait weeks. Before a commit or `gh pr create`, do the following.

1. **Run the CI checks** and fix any failures: `black .`, `mypy game`, `mypy tests`,
   `pytest tests`.
2. **Run an adversarial review in a fresh context.** Don't review your own work in the same
   context that wrote it. Start a subagent or separate session (in Claude Code:
   `/code-review high`), give it the diff and [REVIEW.md](REVIEW.md), and tell it to find
   the concrete inputs or save states that break the change. Fix the confirmed findings and
   review again until none remain. For a trivial data-only change (one faction, campaign or
   yaml entry), checking section 4 of REVIEW.md is enough.
3. **Check save compatibility** if the diff touches anything pickled (`game/` classes, unit
   variant names, enums, settings) or bumps pydcs. Add migrations as REVIEW.md section 1
   describes. This is the most common thing that breaks after merge.
4. **Keep the PR to one task.** Branch from an up-to-date `dev`, with no unrelated commits or
   files. Split anything much over ~1,000 changed lines into a stack of PRs.
5. **Write the PR description** with the sections REVIEW.md section 6 asks for: how it was
   tested in DCS, whether old saves load, the changelog entry, and what the AI review found
   and what you fixed. If you couldn't test in DCS, say so plainly. Don't imply testing that
   didn't happen.

When asked to review someone else's PR, use REVIEW.md as well and report findings with the
failing scenario, most severe first.

## Repo basics

- Base branch: `dev`. Python venv in `venv/` (`venv/Scripts/python.exe` on Windows).
- pydcs comes from https://github.com/dcs-retribution/pydcs (branch `retribution`), pinned by
  commit in `requirements.txt`. Mod units live in `pydcs_extensions/`, never in pydcs.
- Checks CI runs: `black --check .`, `mypy game`, `mypy tests`, `pytest tests`.
- User-facing changes get a line in `changelog.md` under the top version.
- Wiki (maintainer docs): https://github.com/dcs-retribution/dcs-retribution/wiki
