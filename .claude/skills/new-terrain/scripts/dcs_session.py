"""Prepare DCS for the new-terrain exports, and put it back afterwards.

The exports need two temporary changes to the DCS install:
  airports  MissionEditor/modules/me_map_window.lua gets a function that dumps every
            airfield's stand list to standlist.lua when an aircraft is placed.
  coords    Scripts/MissionScripting.lua is swapped for pydcs's desanitized copy, so the
            export mission (pydcs tools/coord_export.lua) can write coords.json.

    <py> dcs_session.py setup <key> [--only airports|coords] [--standlist FILE]
    <py> dcs_session.py status
    <py> dcs_session.py restore

setup     backs up the files it changes, applies the changes, and for coords creates
          Missions/export_<theatre id>.miz in Saved Games (pydcs's create_mission()).
          <key> is the terrain's key in pydcs tools/export_map_projection.py.
          It refuses if DCS is running or an earlier session wasn't restored.
restore   copies the backups back, checks them byte for byte, deletes them, and says
          whether standlist.lua and coords.json were written during the session.
status    shows the open session, if any.

This replaces running export_map_projection.py by hand, which waits on Enter in a
terminal for the whole DCS session. Only run setup when the human asked for it.
Common options: --dcs-dir, --saved-games, --pydcs, --backup-dir (see dcs_paths.py).
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

from dcs_paths import (
    DEFAULT_BACKUP_DIR,
    find_dcs_dir,
    find_pydcs,
    is_dcs_dir,
    is_pydcs_checkout,
    saved_games_dir,
)

RETRIBUTION = Path(__file__).resolve().parents[4]
SESSION = "session.json"

DUMP_FUNCTION = """function dumpairportdata()
    local S = require('Serializer')
    local airdromedump = {}
    for k, v in base.pairs(terrainDATA.getTerrainDATA('Airdromes')) do
        local sList = Terrain.getStandList(v.roadnet, {"SHELTER","FOR_HELICOPTERS","FOR_AIRPLANES","WIDTH","LENGTH","HEIGHT"})
        local info = {}
        info["airport"] = v
        info["standlist"] = sList
        info["frequencies"] = AirdromeData.getAirdrome(AirdromeData.getAirdromeId(k))
        airdromedump[k] = info
    end
    local f = base.io.open("@STANDLIST@", 'w')
    if f then
        local s = S.new(f)
        s:serialize_simple2('airports', airdromedump)
        f:close()
    end
end

"""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mtime(path: Path) -> Optional[float]:
    return path.stat().st_mtime if path.is_file() else None


def dcs_running() -> bool:
    if sys.platform != "win32":
        return False
    r = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq DCS.exe", "/NH"],
        capture_output=True,
        text=True,
    )
    return "DCS.exe" in r.stdout


def patch_map_window(path: Path, standlist: Path) -> None:
    raw = path.read_bytes().decode("utf-8")
    if "dumpairportdata" in raw:
        sys.exit(f"{path} already has dumpairportdata: restore it first")
    eol = "\r\n" if "\r\n" in raw else "\n"
    sig = re.compile(r"^function createAircraft\(.*$", re.M)
    found = list(sig.finditer(raw))
    if len(found) != 1:
        sys.exit(
            f"expected one `function createAircraft(` in {path}, found {len(found)}: "
            "DCS changed the file; patch it by hand (reference.md)"
        )
    lua_path = str(standlist).replace("\\", "\\\\").replace('"', '\\"')
    func = DUMP_FUNCTION.replace("@STANDLIST@", lua_path).replace("\n", eol)
    m = found[0]
    line_end = raw.index("\n", m.end()) + 1
    patched = (
        raw[: m.start()]
        + func
        + raw[m.start() : line_end]
        + "    dumpairportdata()"
        + eol
        + raw[line_end:]
    )
    path.write_bytes(patched.encode("utf-8"))


def create_mission(pydcs: Path, key: str, saved_games: Path) -> Path:
    sys.path.insert(0, str(pydcs))  # the local pydcs, not the venv's
    sys.path.insert(0, str(pydcs / "tools"))
    import export_map_projection as emp  # type: ignore[import-not-found,unused-ignore]

    if key not in emp.ARG_TO_TERRAIN_MAP:
        sys.exit(
            f"{key!r} is not in export_map_projection.py's ARG_TO_TERRAIN_MAP "
            f"({', '.join(emp.ARG_TO_TERRAIN_MAP)}): register the terrain (Phase 1)"
        )
    (saved_games / "Missions").mkdir(parents=True, exist_ok=True)
    emp.DCS_SAVED_GAMES = saved_games
    return Path(emp.create_mission(emp.ARG_TO_TERRAIN_MAP[key]))


def setup(args: argparse.Namespace, backup_dir: Path) -> int:
    if (backup_dir / SESSION).exists():
        sys.exit(f"an earlier session is open ({backup_dir / SESSION}): restore first")
    if dcs_running() and not args.force:
        sys.exit("DCS is running: close it first (or pass --force)")
    dcs_dir = find_dcs_dir(args.dcs_dir)
    if dcs_dir is None or not is_dcs_dir(dcs_dir):
        sys.exit(f"no DCS install found ({dcs_dir}): pass --dcs-dir")
    saved_games = saved_games_dir(dcs_dir, args.saved_games)
    pydcs = find_pydcs(RETRIBUTION, args.pydcs)
    if pydcs is None or not is_pydcs_checkout(pydcs):
        sys.exit("no pydcs checkout found: pass --pydcs")
    halves = [args.only] if args.only else ["airports", "coords"]
    standlist = Path(args.standlist or Path.home() / "standlist.lua").resolve()
    coords = saved_games / "coords.json"

    map_window = dcs_dir / "MissionEditor" / "modules" / "me_map_window.lua"
    scripting = dcs_dir / "Scripts" / "MissionScripting.lua"
    pydcs_scripting = pydcs / "tools" / "MissionScripting.lua"
    targets = []
    if "airports" in halves:
        targets.append(map_window)
    if "coords" in halves:
        if scripting.read_bytes() == pydcs_scripting.read_bytes():
            sys.exit(
                f"{scripting} is already pydcs's copy, so the original is lost: "
                "repair DCS first"
            )
        targets.append(scripting)

    backup_dir.mkdir(parents=True, exist_ok=True)
    session: dict[str, Any] = {
        "created": datetime.datetime.now().timestamp(),
        "dcs_dir": str(dcs_dir),
        "halves": halves,
        "files": [],
        "outputs": {},
    }
    for f in targets:
        backup = backup_dir / f.name
        shutil.copy2(f, backup)
        session["files"].append(
            {"path": str(f), "backup": str(backup), "sha256": sha256(f)}
        )
    # Write the session before changing anything, so restore works after a crash.
    (backup_dir / SESSION).write_text(json.dumps(session, indent=2), encoding="utf-8")

    if "airports" in halves:
        session["outputs"]["standlist"] = {
            "path": str(standlist),
            "mtime_before": mtime(standlist),
        }
        patch_map_window(map_window, standlist)
        print(f"patched {map_window}")
    if "coords" in halves:
        session["outputs"]["coords"] = {
            "path": str(coords),
            "mtime_before": mtime(coords),
        }
        shutil.copyfile(pydcs_scripting, scripting)
        print(f"replaced {scripting} with pydcs's desanitized copy")
        session["mission"] = str(create_mission(pydcs, args.key, saved_games))
        print(f"created {session['mission']}")
    (backup_dir / SESSION).write_text(json.dumps(session, indent=2), encoding="utf-8")
    print(f"backups and session: {backup_dir}")

    print("\nNow, in DCS:")
    step = 1
    print(f"  {step}. Open the Mission Editor.", end="")
    if "coords" in halves:
        print(f" Open {Path(session['mission']).name}.")
    else:
        print(" Open or create any mission on the terrain.")
    if "airports" in halves:
        step += 1
        print(
            f"  {step}. Place any aircraft on the map. {standlist} should appear. "
            "If clicking the map does nothing, the Lua failed: see "
            f"{saved_games / 'Logs' / 'dcs.log'}."
        )
    if "coords" in halves:
        step += 1
        print(
            f"  {step}. Fly the mission (if asked to save, save). Once it runs, "
            f"{coords} should exist."
        )
    print(f"  {step + 1}. Quit DCS, then: dcs_session.py restore")
    if "coords" in halves:
        print(
            "Until then MissionScripting.lua is desanitized: don't join servers or "
            "run untrusted missions."
        )
    return 0


def report_outputs(session: dict[str, Any]) -> bool:
    ok = True
    for name, o in session["outputs"].items():
        p = Path(o["path"])
        now = mtime(p)
        fresh = now is not None and now > session["created"]
        if fresh:
            print(f"  {name}: {p} (written during the session)")
        elif now is None:
            print(f"  {name}: {p} MISSING")
            ok = False
        else:
            print(f"  {name}: {p} STALE (older than the session)")
            ok = False
    return ok


def restore(args: argparse.Namespace, backup_dir: Path) -> int:
    path = backup_dir / SESSION
    if not path.exists():
        print(f"no open session in {backup_dir}")
        return 0
    if dcs_running() and not args.force:
        sys.exit("DCS is still running: wait for it to exit (or pass --force)")
    session = json.loads(path.read_text(encoding="utf-8"))
    failed = False
    for f in session["files"]:
        target, backup = Path(f["path"]), Path(f["backup"])
        shutil.copy2(backup, target)
        if sha256(target) == f["sha256"]:
            print(f"restored {target}")
            backup.unlink()
        else:
            print(f"ERROR: {target} doesn't match its backup; backup kept at {backup}")
            failed = True
    if failed:
        return 1
    path.unlink()
    try:
        backup_dir.rmdir()
    except OSError:
        pass
    print("exports:")
    return 0 if report_outputs(session) else 1


def status(backup_dir: Path) -> int:
    path = backup_dir / SESSION
    if not path.exists():
        print(f"no open session in {backup_dir}")
        return 0
    session = json.loads(path.read_text(encoding="utf-8"))
    when = datetime.datetime.fromtimestamp(session["created"])
    print(f"open session from {when:%Y-%m-%d %H:%M} ({', '.join(session['halves'])})")
    for f in session["files"]:
        print(f"  changed: {f['path']}")
    print("exports:")
    report_outputs(session)
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUP_DIR)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup")
    s.add_argument("key", help="terrain key in export_map_projection.py")
    s.add_argument("--only", choices=["airports", "coords"])
    s.add_argument("--standlist", help="where DCS writes the airports dump")
    s.add_argument("--dcs-dir")
    s.add_argument("--saved-games")
    s.add_argument("--pydcs", type=Path)
    s.add_argument("--force", action="store_true", help="skip the DCS-running check")
    r = sub.add_parser("restore")
    r.add_argument("--force", action="store_true")
    sub.add_parser("status")
    args = parser.parse_args()
    if args.cmd == "setup":
        return setup(args, args.backup_dir)
    if args.cmd == "restore":
        return restore(args, args.backup_dir)
    return status(args.backup_dir)


if __name__ == "__main__":
    sys.exit(main())
