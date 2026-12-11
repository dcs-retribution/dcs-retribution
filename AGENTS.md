# Agent guide for DCS Retribution

Instructions for AI coding agents (Claude Code, Copilot, Cursor, Codex, ...) working in this repo.

## Maintainer workflows

Step-by-step workflows live in `.claude/skills/<name>/SKILL.md` (Agent Skills format). Any
agent can follow them: read the `SKILL.md`, then any files it links to. Helper scripts are
stdlib-only Python.

| Workflow | When | File |
|---|---|---|
| Update pydcs to a new DCS version | New DCS patch; "update/bump pydcs" | [.claude/skills/update-pydcs/SKILL.md](.claude/skills/update-pydcs/SKILL.md) |
| Add or update a mod | New mod, new mod version, mod units moved to base game | [.claude/skills/mod-support/SKILL.md](.claude/skills/mod-support/SKILL.md) |

Planned: terrain/beacon updates (wiki *New-terrain-module-checklist*).

## Repo basics

- Base branch: `dev`. Python venv in `venv/` (`venv/Scripts/python.exe` on Windows).
- pydcs comes from https://github.com/dcs-retribution/pydcs (branch `retribution`), pinned by
  commit in `requirements.txt`. Mod units live in `pydcs_extensions/`, never in pydcs.
- Checks CI runs: `black --check .`, `mypy game`, `mypy tests`, `pytest tests`.
- User-facing changes get a line in `changelog.md` under the top version.
- Wiki (maintainer docs): https://github.com/dcs-retribution/dcs-retribution/wiki
