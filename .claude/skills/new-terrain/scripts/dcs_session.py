"""Prepare DCS for the new-terrain exports, and put it back afterwards.

The exports need up to two temporary changes to the DCS install:
  airports  MissionEditor/modules/me_map_window.lua gets a function that dumps every
            airfield's stand list to standlist.lua when an aircraft is placed, but only
            while the terrain being exported is loaded.
  coords    Scripts/MissionScripting.lua must let missions use io/lfs, so the export
            mission (pydcs tools/coord_export.lua) can write coords.json. Retribution
            players usually have it desanitized already; then it's left alone.
            Otherwise it is swapped for pydcs's desanitized copy.

    <py> dcs_session.py setup <key> [--only airports|coords] [--standlist FILE]
    <py> dcs_session.py status
    <py> dcs_session.py restore

setup     checks everything first, then backs up the files it changes, applies the
          changes, and for coords creates Missions/export_<theatre id>.miz in Saved
          Games (pydcs's create_mission()). <key> is the terrain's key in pydcs
          tools/export_map_projection.py. It refuses if DCS is running or an earlier
          session is open, and undoes its changes if it fails halfway.
restore   puts the backups back and checks them byte for byte, then deletes them and
          says whether standlist.lua and coords.json were written during the session.
          A file that still carries setup's change is restored even if it was edited.
          One that doesn't (DCS updated or repaired it during the session) is left as
          it is, and its backup is kept as <name>.kept-<time>. Safe to run again after
          a failure.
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
from types import ModuleType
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

# terrainDATA.getTerrainDATA('id') is Terrain.GetTerrainConfig('id'), the theatre id.
DUMP_FUNCTION = """function dumpairportdata()
    if terrainDATA.getTerrainDATA('id') ~= "@THEATRE@" then
        return
    end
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
CREATE_AIRCRAFT = re.compile(r"^function createAircraft\(.*$", re.M)
SANITIZE_CALL = re.compile(r"^[ \t]*sanitizeModule\(\s*['\"](\w+)['\"]\s*\)", re.M)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def norm_sha256(data: bytes) -> str:
    """Hash ignoring line endings."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def mtime(path: Path) -> Optional[float]:
    return path.stat().st_mtime if path.is_file() else None


def lua_string(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def dcs_running() -> bool:
    if sys.platform != "win32":
        return False
    r = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq DCS.exe", "/NH"],
        capture_output=True,
        text=True,
    )
    return "DCS.exe" in r.stdout


def sanitized_modules(scripting: Path) -> set[str]:
    """Modules MissionScripting.lua still sanitizes (uncommented sanitizeModule calls)."""
    text = scripting.read_text(encoding="utf-8", errors="replace")
    return set(SANITIZE_CALL.findall(text))


def check_map_window(path: Path) -> str:
    """Return the file's text if it can be patched; exit with the reason if not."""
    raw = path.read_bytes().decode("utf-8")
    if "dumpairportdata" in raw:
        sys.exit(
            f"{path} already has dumpairportdata, left from an earlier export. Remove "
            "it (restore that export's backup, or repair DCS), then run setup again."
        )
    found = len(CREATE_AIRCRAFT.findall(raw))
    if found != 1:
        sys.exit(
            f"expected one `function createAircraft(` in {path}, found {found}: DCS "
            "changed the file; patch it by hand (reference.md, Manual DCS session)"
        )
    return raw


def patched_map_window(raw: str, standlist: Path, theatre: str) -> str:
    eol = "\r\n" if "\r\n" in raw else "\n"
    func = (
        DUMP_FUNCTION.replace("@THEATRE@", lua_string(theatre))
        .replace("@STANDLIST@", lua_string(str(standlist)))
        .replace("\n", eol)
    )
    m = CREATE_AIRCRAFT.search(raw)
    assert m is not None
    line_end = raw.index("\n", m.end()) + 1
    return (
        raw[: m.start()]
        + func
        + raw[m.start() : line_end]
        + "    dumpairportdata()"
        + eol
        + raw[line_end:]
    )


def load_export_tool(pydcs: Path, key: str) -> ModuleType:
    """Import pydcs's export_map_projection from the checkout, and check the key."""
    sys.path.insert(0, str(pydcs))  # the local pydcs, not the venv's
    sys.path.insert(0, str(pydcs / "tools"))
    try:
        import export_map_projection as emp  # type: ignore[import-not-found,unused-ignore]
    except ImportError as e:
        sys.exit(f"can't import {pydcs}/tools/export_map_projection.py: {e}")
    if key not in emp.ARG_TO_TERRAIN_MAP:
        sys.exit(
            f"{key!r} is not in export_map_projection.py's ARG_TO_TERRAIN_MAP "
            f"({', '.join(emp.ARG_TO_TERRAIN_MAP)}): register the terrain (Phase 1)"
        )
    return emp


def write_session(backup_dir: Path, session: dict[str, Any]) -> None:
    (backup_dir / SESSION).write_text(json.dumps(session, indent=2), encoding="utf-8")


def setup(args: argparse.Namespace, backup_dir: Path) -> int:
    # Check everything before changing anything.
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
    emp = load_export_tool(pydcs, args.key)
    terrain = emp.ARG_TO_TERRAIN_MAP[args.key]
    halves = [args.only] if args.only else ["airports", "coords"]
    standlist = Path(args.standlist or Path.home() / "standlist.lua").resolve()
    coords = saved_games / "coords.json"

    map_window = dcs_dir / "MissionEditor" / "modules" / "me_map_window.lua"
    scripting = dcs_dir / "Scripts" / "MissionScripting.lua"
    pydcs_scripting = pydcs / "tools" / "MissionScripting.lua"
    changes: list[tuple[Path, bytes]] = []  # (file, new content)
    if "airports" in halves:
        raw = check_map_window(map_window)
        new = patched_map_window(raw, standlist, terrain.name)
        changes.append((map_window, new.encode("utf-8")))
    swap_scripting = False
    if "coords" in halves:
        if not scripting.read_text(encoding="utf-8", errors="replace").strip():
            sys.exit(
                f"{scripting} is empty (left by an interrupted export_map_projection.py"
                "?): restore it from a backup, or repair DCS"
            )
        if sanitized_modules(scripting) & {"io", "lfs"}:
            swap_scripting = True
            changes.append((scripting, pydcs_scripting.read_bytes()))

    backup_dir.mkdir(parents=True, exist_ok=True)
    session: dict[str, Any] = {
        "created": datetime.datetime.now().timestamp(),
        "dcs_dir": str(dcs_dir),
        "terrain": terrain.name,
        "halves": halves,
        "files": [],
        "outputs": {},
    }
    for f, _ in changes:
        if (backup_dir / f.name).exists():
            sys.exit(
                f"{backup_dir / f.name} exists, left by an earlier session. Check "
                "whether it's a copy you still need, move it away, then run setup again."
            )
    made: list[Path] = []
    try:
        for f, new_bytes in changes:
            backup = backup_dir / f.name
            made.append(backup)
            shutil.copy2(f, backup)
            session["files"].append(
                {
                    "path": str(f),
                    "backup": str(backup),
                    "sha256": sha256(f),
                    "patched_sha256": hashlib.sha256(new_bytes).hexdigest(),
                    "patched_norm_sha256": norm_sha256(new_bytes),
                }
            )
    except BaseException:
        # Nothing in DCS has changed yet: drop this run's backups, so they don't
        # block the next setup.
        for b in made:
            b.unlink(missing_ok=True)
        raise
    if "airports" in halves:
        session["outputs"]["standlist"] = {
            "path": str(standlist),
            "mtime_before": mtime(standlist),
        }
    if "coords" in halves:
        session["outputs"]["coords"] = {
            "path": str(coords),
            "mtime_before": mtime(coords),
        }
    # Recorded before any change, so restore can undo a setup that dies halfway.
    write_session(backup_dir, session)

    try:
        for f, new_bytes in changes:
            f.write_bytes(new_bytes)
            print(f"changed {f}")
        if "coords" in halves:
            if not swap_scripting:
                print(f"{scripting} already allows io/lfs: left as it is")
            (saved_games / "Missions").mkdir(parents=True, exist_ok=True)
            setattr(emp, "DCS_SAVED_GAMES", saved_games)  # where it saves the .miz
            session["mission"] = str(emp.create_mission(terrain))
            write_session(backup_dir, session)
            print(f"created {session['mission']}")
    except BaseException:
        print("setup failed; undoing its changes", file=sys.stderr)
        restore_files(backup_dir, session, rollback=True)
        raise
    print(f"backups and session: {backup_dir}")

    print(f"\nNow, in DCS (terrain {terrain.name}):")
    step = 1
    if "coords" in halves:
        print(
            f"  {step}. Open the Mission Editor, then "
            f"{Path(session['mission']).name}."
        )
    else:
        print(f"  {step}. Open the Mission Editor, with any mission on {terrain.name}.")
    if "airports" in halves:
        step += 1
        print(
            f"  {step}. Place any aircraft on the map. {standlist} should appear. "
            "If clicking the map does nothing, the Lua failed: see "
            f"{saved_games / 'Logs' / 'dcs.log'}. Other terrains write nothing."
        )
    if "coords" in halves:
        step += 1
        print(
            f"  {step}. Fly the mission (if asked to save, save). Once it runs, "
            f"{coords} should exist."
        )
    print(f"  {step + 1}. Quit DCS, then: dcs_session.py restore")
    if swap_scripting:
        print(
            "Until then MissionScripting.lua is desanitized: don't join servers or "
            "run untrusted missions."
        )
    return 0


def still_ours(target: Path, entry: dict[str, Any]) -> bool:
    """Does the file still carry setup's change, whatever else was edited?"""
    if not target.is_file():
        return True
    if target.name == "me_map_window.lua":
        return "dumpairportdata" in target.read_text(encoding="utf-8", errors="replace")
    # MissionScripting.lua: setup wrote pydcs's copy. Compare content, not just
    # io/lfs: after a DCS update during the session, a player may desanitize the new
    # file by hand, and that file must not be replaced by the pre-update backup.
    if "patched_norm_sha256" in entry:
        return norm_sha256(target.read_bytes()) == entry["patched_norm_sha256"]
    return not sanitized_modules(target) & {"io", "lfs"}  # sessions before this field


def restore_files(
    backup_dir: Path, session: dict[str, Any], rollback: bool = False
) -> bool:
    """Put every file back. Deletes nothing unless all of them are done.

    rollback: called by a failed setup, so any difference is setup's doing.
    """
    done = True
    kept: list[Path] = []
    for f in session["files"]:
        target, backup = Path(f["path"]), Path(f["backup"])
        current = sha256(target) if target.is_file() else None
        if current == f["sha256"]:
            print(f"unchanged or already restored: {target}")
            continue
        changed_by_dcs = (
            not rollback
            and current != f.get("patched_sha256")
            and not still_ours(target, f)
        )
        if changed_by_dcs:
            # Neither the original nor our change: DCS updated or repaired it.
            if backup.is_file():
                stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
                keep = backup.with_name(f"{backup.name}.kept-{stamp}")
                try:
                    backup.rename(keep)
                except OSError as e:
                    print(f"ERROR: couldn't rename {backup}: {e}")
                    done = False
                    continue
            else:  # renamed by an earlier restore run that then failed
                earlier = sorted(backup.parent.glob(f"{backup.name}.kept-*"))
                keep = earlier[-1] if earlier else backup
            print(
                f"WARNING: {target} changed since setup (DCS update or repair?); left "
                f"as it is. The pre-session copy is kept at {keep}."
            )
            kept.append(keep)
            continue
        if not backup.is_file():
            print(f"ERROR: backup {backup} is missing; {target} not restored")
            done = False
            continue
        try:
            shutil.copy2(backup, target)
        except OSError as e:
            print(f"ERROR: couldn't restore {target}: {e}")
            done = False
            continue
        if sha256(target) == f["sha256"]:
            print(f"restored {target}")
        else:
            print(f"ERROR: {target} doesn't match its backup after copying")
            done = False
    if not done:
        print(
            f"Backups and {SESSION} kept in {backup_dir}: fix the error, rerun restore"
        )
        return False
    for f in session["files"]:
        backup = Path(f["backup"])
        if backup not in kept and backup.is_file():
            backup.unlink()
    (backup_dir / SESSION).unlink(missing_ok=True)
    if not kept:
        try:
            backup_dir.rmdir()
        except OSError:
            pass
    return True


def report_outputs(session: dict[str, Any]) -> bool:
    ok = True
    for name, o in session["outputs"].items():
        p = Path(o["path"])
        now = mtime(p)
        if now is not None and now > session["created"]:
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
    if not restore_files(backup_dir, session):
        return 1
    print(f"exports (terrain {session.get('terrain', '?')}):")
    return 0 if report_outputs(session) else 1


def status(backup_dir: Path) -> int:
    path = backup_dir / SESSION
    if not path.exists():
        print(f"no open session in {backup_dir}")
        return 0
    session = json.loads(path.read_text(encoding="utf-8"))
    when = datetime.datetime.fromtimestamp(session["created"])
    print(
        f"open session from {when:%Y-%m-%d %H:%M} for {session.get('terrain', '?')} "
        f"({', '.join(session['halves'])})"
    )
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
