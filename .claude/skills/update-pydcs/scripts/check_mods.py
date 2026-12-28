"""Preflight: verify no unit-adding DCS mods are installed before a vanilla pydcs export.

The pydcs export picks up every installed mod. Vanilla pydcs must never contain
modded units, so maintainers move unit mods out of the Saved Games Mods folder
before exporting. This script checks that they did.

Exit codes:
    0  clean (only known non-unit mods such as Tacview / SRS, or nothing)
    1  unit mods found -> must be moved out before exporting
    2  unsure -> a human must look at the listed mods

Usage:
    python check_mods.py [--mods-dir PATH ...]

Defaults to %USERPROFILE%/Saved Games/DCS/Mods and .../DCS.openbeta/Mods.
Override with --mods-dir or the PYDCS_SKILL_MODS_DIR env var (used by tests).
Stdlib only.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

# Mods known to add no units/weapons. Matched case-insensitively on folder name.
KNOWN_NON_UNIT_MODS = {
    "tacview",
    "dcs-srs",
    "dcs-simpleradiostandalone",
    "srs",
}

# Lua calls / folders that indicate a mod defines units or weapons.
UNIT_PATTERNS = re.compile(
    r"make_flyable|add_aircraft|add_surface_unit|declare_weapon|declare_loadout"
    r"|GT_t\b|add_launcher|AddPropAircraft|declare_sensor",
    re.IGNORECASE,
)
UNIT_DIR_NAMES = {"database", "units", "weapons", "vehicles", "ships"}


def default_mods_dirs() -> list[Path]:
    env = os.environ.get("PYDCS_SKILL_MODS_DIR")
    if env:
        return [Path(env)]
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    return [
        home / "Saved Games" / "DCS" / "Mods",
        home / "Saved Games" / "DCS.openbeta" / "Mods",
    ]


def classify(mod_dir: Path, category: str) -> tuple[str, str]:
    """Return (verdict, reason). verdict in {"ok", "unit", "unsure"}."""
    name = mod_dir.name.lower()
    if name in KNOWN_NON_UNIT_MODS:
        return "ok", "known non-unit mod"
    if category.lower() == "aircraft":
        return "unit", "lives in Mods/aircraft"

    for child in mod_dir.iterdir():
        if child.is_dir() and child.name.lower() in UNIT_DIR_NAMES:
            return "unit", f"has '{child.name}/' folder"

    lua_files = list(mod_dir.glob("*.lua"))
    for lua in lua_files:
        try:
            text = lua.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = UNIT_PATTERNS.search(text)
        if m:
            return "unit", f"{lua.name} calls {m.group(0)}"
    if not lua_files:
        return "unsure", "no entry.lua found"
    return "unsure", "no unit definitions found, but not a known utility mod"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mods-dir", action="append", type=Path)
    args = parser.parse_args()
    mods_dirs = args.mods_dir or default_mods_dirs()

    worst = 0
    found_any_dir = False
    for mods_dir in mods_dirs:
        if not mods_dir.is_dir():
            print(f"[skip] {mods_dir} does not exist")
            continue
        found_any_dir = True
        print(f"Scanning {mods_dir}")
        for category_dir in sorted(p for p in mods_dir.iterdir() if p.is_dir()):
            for mod in sorted(p for p in category_dir.iterdir() if p.is_dir()):
                verdict, reason = classify(mod, category_dir.name)
                rel = f"{category_dir.name}/{mod.name}"
                print(f"  [{verdict.upper():6}] {rel}: {reason}")
                # Severity: unit (exit 1) beats unsure (exit 2) beats ok (exit 0).
                if verdict == "unit":
                    worst = 1
                elif verdict == "unsure" and worst == 0:
                    worst = 2

    if not found_any_dir:
        print("No Mods directory found; treating as clean (no mods installed).")
    if worst == 0:
        print("RESULT: CLEAN - safe to run a vanilla export.")
    elif worst == 1:
        print(
            "RESULT: UNIT MODS INSTALLED - move the [UNIT] folders out of the "
            "Mods directory before exporting."
        )
    else:
        print("RESULT: UNSURE - a human must confirm the [UNSURE] mods add no units.")
    return worst


if __name__ == "__main__":
    sys.exit(main())
