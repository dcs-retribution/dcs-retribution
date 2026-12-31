"""Load every faction in resources/factions and fail on the first broken one.

FactionLoader only logs load errors, so a faction pointing at a removed or renamed
variant would go unnoticed until someone picks it in the UI. Run this after any change
to units, variants or factions.

Usage (from the dcs-retribution root, with the Retribution venv):
    venv/Scripts/python.exe .claude/skills/mod-support/scripts/check_factions.py
Exit codes: 0 all factions load, 1 at least one fails.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

import yaml  # noqa: E402

from game.factions.faction import Faction  # noqa: E402  (must come first: import cycle)
import pydcs_extensions  # noqa: E402,F401  (registers mod units)


def main() -> int:
    root = Path("resources/factions")
    if not root.is_dir():
        print("Run from the dcs-retribution root.")
        return 1
    # Unit loading reads user folders; point them at a throwaway dir, not Saved Games.
    from game import persistency

    persistency.setup(tempfile.mkdtemp(prefix="retribution_factions_"), False, 16880)
    failed = 0
    files = sorted(p for p in root.iterdir() if p.suffix in {".json", ".yaml", ".yml"})
    for f in files:
        try:
            with f.open(encoding="utf-8") as fh:
                data = json.load(fh) if f.suffix == ".json" else yaml.safe_load(fh)
            Faction.from_dict(data)
        except Exception as e:  # noqa: BLE001 - report every failure
            failed += 1
            print(f"FAIL {f.name}: {type(e).__name__}: {e}")
    print(f"{len(files) - failed}/{len(files)} factions load")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
