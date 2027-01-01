"""Show how far a DCS terrain is supported across DCS, pydcs and Retribution.

With no TERRAIN, prints one line per terrain found in the DCS install, pydcs or
Retribution, so you can see which installed terrains are unsupported.

With a TERRAIN (DCS folder, theatre id, pydcs package/class or Retribution theater
dir, any case), prints a checklist for that terrain. Each line is one of:
  OK    done
  TODO  missing or wrong; the workflow isn't finished
  WARN  check by hand (may be fine)
  INFO  context
It also checks the DCS install for export hooks that were left in place.

Use it as the work list at the start and as the verification at the end.

Usage (from the Retribution repo root, with the Python of Retribution's virtualenv):
    <py> .claude/skills/new-terrain/scripts/terrain_status.py \
        [--dcs-dir DIR] [--pydcs DIR] [--coords FILE] [--load] [TERRAIN]

--dcs-dir and --pydcs are found automatically when omitted; see dcs_paths.py.
--coords  coords.json from tools/coord_export.lua: checks projection.py against it.
--load    also load the theater, its beacons and landmap through Retribution's own
          code. That uses the pydcs this Python imports, so install the local pydcs
          checkout into it first (an editable install does that once).

Exit codes: 0 = no TODO, 1 = TODO items remain (or the terrain wasn't found).
Reads files only; never writes. Needs no packages beyond the Retribution venv.
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from dcs_paths import DEFAULT_BACKUP_DIR, find_dcs_dir, find_pydcs, is_pydcs_checkout

SKIP_PYDCS_DIRS = {"projections", "__pycache__"}


# --------------------------------------------------------------------------- report


@dataclass
class Report:
    todo: int = 0
    warn: int = 0

    def section(self, title: str) -> None:
        print(f"\n== {title}")

    def ok(self, msg: str) -> None:
        print(f"  OK    {msg}")

    def todo_(self, msg: str) -> None:
        self.todo += 1
        print(f"  TODO  {msg}")

    def warn_(self, msg: str) -> None:
        self.warn += 1
        print(f"  WARN  {msg}")

    def info(self, msg: str) -> None:
        print(f"  INFO  {msg}")

    def check(self, cond: bool, ok: str, todo: str) -> bool:
        (self.ok if cond else self.todo_)(ok if cond else todo)
        return cond


# --------------------------------------------------------------------------- DCS


@dataclass
class DcsTerrain:
    folder: str
    path: Path
    theatre_id: Optional[str]
    localized: Optional[str]
    borders: Optional[tuple[float, float, float, float]]  # minX, minZ, maxX, maxZ
    beacons_lua: Optional[Path]


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def dcs_terrains(dcs_dir: Optional[Path]) -> dict[str, DcsTerrain]:
    out: dict[str, DcsTerrain] = {}
    if not dcs_dir or not (dcs_dir / "Mods" / "terrains").is_dir():
        return out
    for d in sorted((dcs_dir / "Mods" / "terrains").iterdir()):
        entry = d / "entry.lua"
        if not entry.is_file():
            continue
        text = read_text(entry)
        tid = re.search(r"\[\s*'id'\s*\]\s*=\s*\"([^\"]+)\"", text)
        loc = re.search(r"\[\s*'localizedName'\s*\]\s*=\s*\"([^\"]+)\"", text)
        borders = None
        nodes = d / "MissionGenerator" / "nodesMap.lua"
        if nodes.is_file():
            m = re.search(r"nodesMapBorders\s*=\s*\{([^}]*)\}", read_text(nodes))
            if m:
                nums = [float(v) for v in m.group(1).split(",") if v.strip()]
                if len(nums) == 4:
                    borders = (nums[0], nums[1], nums[2], nums[3])
        beacons = next(
            (f for f in d.iterdir() if f.name.lower() == "beacons.lua"), None
        )
        out[d.name] = DcsTerrain(
            folder=d.name,
            path=d,
            theatre_id=tid.group(1) if tid else None,
            localized=loc.group(1) if loc else None,
            borders=borders,
            beacons_lua=beacons,
        )
    return out


# --------------------------------------------------------------------------- pydcs


@dataclass
class Airport:
    cls: str
    id: Any
    name: Any


@dataclass
class PydcsTerrain:
    pkg: str
    path: Path
    cls: Optional[str] = None
    name: Optional[str] = None
    bounds: Optional[list[float]] = None
    airports: list[Airport] = field(default_factory=list)
    all_airports_len: Optional[int] = None
    projection: Optional[dict[str, float]] = None
    beacon_ids: set[str] = field(default_factory=set)  # Runway/AirportBeacon ids


def _num(node: ast.AST) -> Optional[float]:
    try:
        v = ast.literal_eval(node)
    except ValueError:
        return None
    return float(v) if isinstance(v, (int, float)) else None


def parse_terrain_class(t: PydcsTerrain) -> None:
    for py in sorted(t.path.glob("*.py")):
        if py.name in ("__init__.py", "airports.py", "projection.py"):
            continue
        tree = ast.parse(read_text(py))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            bases = {getattr(b, "id", getattr(b, "attr", None)) for b in node.bases}
            if "Terrain" not in bases:
                continue
            t.cls = node.name
            for sub in ast.walk(node):
                if not isinstance(sub, ast.Call):
                    continue
                f = sub.func
                if (
                    isinstance(f, ast.Attribute)
                    and f.attr == "__init__"
                    and isinstance(f.value, ast.Call)
                    and getattr(f.value.func, "id", None) == "super"
                    and sub.args
                    and isinstance(sub.args[0], ast.Constant)
                ):
                    t.name = str(sub.args[0].value)
                if getattr(f, "attr", getattr(f, "id", None)) == "Rectangle":
                    nums = [_num(a) for a in sub.args[:4]]
                    if all(n is not None for n in nums):
                        t.bounds = nums  # type: ignore[assignment]
            return


def parse_airports(t: PydcsTerrain) -> None:
    path = t.path / "airports.py"
    if not path.is_file():
        return
    text = read_text(path)
    t.beacon_ids = set(
        re.findall(r"(?:Runway|Airport)Beacon\(id=['\"]([^'\"]+)['\"]", text)
    )
    tree = ast.parse(text)
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            attrs: dict[str, Any] = {}
            for stmt in node.body:
                target = None
                if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                    target = stmt.targets[0]
                elif isinstance(stmt, ast.AnnAssign):
                    target = stmt.target
                if isinstance(target, ast.Name) and target.id in ("id", "name"):
                    try:
                        attrs[target.id] = ast.literal_eval(getattr(stmt, "value"))
                    except ValueError:
                        pass
            if "id" in attrs:
                t.airports.append(
                    Airport(node.name, attrs.get("id"), attrs.get("name"))
                )
        target = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
        elif isinstance(node, ast.AnnAssign):
            target = node.target
        if isinstance(target, ast.Name) and target.id == "ALL_AIRPORTS":
            value = getattr(node, "value", None)
            if isinstance(value, ast.List):
                t.all_airports_len = len(value.elts)


def parse_projection(t: PydcsTerrain) -> None:
    path = t.path / "projection.py"
    if not path.is_file():
        return
    for node in ast.walk(ast.parse(read_text(path))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == (
            "TransverseMercator"
        ):
            t.projection = {
                k.arg: v
                for k in node.keywords
                if k.arg and (v := _num(k.value)) is not None
            }


def pydcs_terrains(pydcs: Path) -> dict[str, PydcsTerrain]:
    out: dict[str, PydcsTerrain] = {}
    root = pydcs / "dcs" / "terrain"
    if not root.is_dir():
        return out
    for d in sorted(root.iterdir()):
        if not d.is_dir() or d.name in SKIP_PYDCS_DIRS:
            continue
        t = PydcsTerrain(pkg=d.name, path=d)
        parse_terrain_class(t)
        parse_airports(t)
        parse_projection(t)
        out[d.name] = t
    return out


def git(repo: Path, *args: str) -> Optional[str]:
    try:
        r = subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def upstream_remote(repo: Path, slug: str) -> Optional[str]:
    out = git(repo, "remote", "-v") or ""
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2 and slug in parts[1]:
            return parts[0]
    return None


def has_path(repo: Path, rev: str, path: str) -> Optional[bool]:
    """True/False if rev is known, None if the commit isn't in this clone."""
    if git(repo, "cat-file", "-e", f"{rev}^{{commit}}") is None:
        return None
    return git(repo, "cat-file", "-e", f"{rev}:{path}") is not None


# --------------------------------------------------------------------------- Retribution


@dataclass
class RetTheater:
    dir: str
    path: Path
    key: Optional[str]  # pydcs_name or name: must equal the pydcs Terrain.name
    display: Optional[str] = None  # info.yaml name, may contain spaces


def ret_theaters(ret: Path) -> dict[str, RetTheater]:
    out: dict[str, RetTheater] = {}
    root = ret / "resources" / "theaters"
    for d in sorted(root.iterdir()) if root.is_dir() else []:
        info = d / "info.yaml"
        if not info.is_file():
            continue
        text = read_text(info)
        pyname = re.search(r"^pydcs_name:\s*([^#\s]+)", text, re.M)
        name = re.search(r"^name:\s*([^#\s]+)", text, re.M)
        found = pyname or name
        key = found.group(1).strip("'\"") if found else None
        full = re.search(r"^name:\s*([^#\n]+)", text, re.M)
        display = full.group(1).strip().strip("'\"") if full else None
        out[d.name] = RetTheater(d.name, d, key, display)
    return out


def beacons_mapper(ret: Path) -> dict[str, str]:
    path = ret / "game" / "dcs" / "beacons.py"
    if not path.is_file():
        return {}
    for node in ast.walk(ast.parse(read_text(path))):
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and getattr(node.targets[0], "id", None) == "beacons_filename_mapper"
        ):
            try:
                return dict(ast.literal_eval(node.value))
            except ValueError:
                return {}
    return {}


def beacon_file(ret: Path, terrain_name: str) -> Path:
    lower = terrain_name.lower()
    filename = beacons_mapper(ret).get(lower, lower)
    return ret / "resources" / "dcs" / "beacons" / f"{filename}.json"


def missing_beacons(ret: Path, p: Optional[PydcsTerrain], name: str) -> list[str]:
    """Beacon ids the pydcs airports reference that the beacon json lacks."""
    bf = beacon_file(ret, name)
    if p is None or not bf.is_file():
        return []
    try:
        have = set(json.loads(read_text(bf)))
    except json.JSONDecodeError:
        return []
    return sorted(p.beacon_ids - have)


def gif_size(path: Path) -> Optional[tuple[int, int]]:
    head = path.read_bytes()[:10]
    if not head.startswith((b"GIF87a", b"GIF89a")):
        return None
    return int.from_bytes(head[6:8], "little"), int.from_bytes(head[8:10], "little")


def registered_in_loader(ret: Path, cls: str) -> bool:
    path = ret / "game" / "theater" / "theaterloader.py"
    text = read_text(path) if path.is_file() else ""
    block = re.search(r"ALL_TERRAINS\s*=\s*\[(.*?)\]", text, re.S)
    imported = re.search(
        r"from dcs\.terrain[\w.]* import \(?[^)]*\b" + cls + r"\b", text
    )
    return bool(block and re.search(rf"\b{cls}\(\)", block.group(1)) and imported)


def squash(text: str) -> str:
    """Lowercase, letters and digits only: 'Marianas WWII' matches 'MarianasWWII'."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def top_changelog_section(ret: Path) -> str:
    path = ret / "changelog.md"
    if not path.is_file():
        return ""
    text = read_text(path)
    parts = re.split(r"^# ", text, flags=re.M)
    return parts[1] if len(parts) > 1 else text


# --------------------------------------------------------------------------- matching


@dataclass
class Row:
    tid: str
    dcs: Optional[DcsTerrain] = None
    py: Optional[PydcsTerrain] = None
    ret: Optional[RetTheater] = None


def build_rows(
    dcs: dict[str, DcsTerrain],
    py: dict[str, PydcsTerrain],
    ret: dict[str, RetTheater],
) -> list[Row]:
    rows: dict[str, Row] = {}

    def row(tid: str) -> Row:
        return rows.setdefault(tid.lower(), Row(tid))

    for d in dcs.values():
        row(d.theatre_id or d.folder).dcs = d
    for p in py.values():
        row(p.name or p.pkg).py = p
    for r in ret.values():
        row(r.key or r.dir).ret = r
    return sorted(rows.values(), key=lambda r: r.tid.lower())


def select(rows: list[Row], query: str) -> Optional[Row]:
    q = query.lower()
    for r in rows:
        names = [r.tid]
        if r.dcs:
            names += [r.dcs.folder, r.dcs.localized or ""]
        if r.py:
            names += [r.py.pkg, r.py.cls or ""]
        if r.ret:
            names += [r.ret.dir]
        if q in (n.lower() for n in names if n):
            return r
    return None


# --------------------------------------------------------------------------- overview


def overview(rows: list[Row], ret: Path, pin: Optional[str], pydcs: Path) -> None:
    print(
        f"{'theatre id':22} {'DCS folder':16} {'pydcs pkg':20} {'in pin':7} "
        f"{'Retribution':18} {'beacons':8}"
    )
    for r in rows:
        folder = r.dcs.folder if r.dcs else "-"
        pkg = r.py.pkg if r.py else "-"
        in_pin = "-"
        if r.py and pin:
            v = has_path(pydcs, pin, f"dcs/terrain/{r.py.pkg}/__init__.py")
            in_pin = {True: "yes", False: "NO", None: "?"}[v]
        theater = r.ret.dir if r.ret else "-"
        beacons = "-"
        if beacon_file(ret, r.tid).is_file():
            miss = missing_beacons(ret, r.py, r.tid)
            beacons = f"{len(miss)} miss" if miss else "yes"
        print(f"{r.tid:22} {folder:16} {pkg:20} {in_pin:7} {theater:18} {beacons:8}")
    print(
        "\n'N miss': the pydcs airports reference N beacon ids the beacon json lacks "
        "(see the terrain's checklist).\n"
        "Pass a terrain (any of the names above) for its checklist."
    )


# --------------------------------------------------------------------------- detail


def check_dcs_hooks(rep: Report, dcs_dir: Path, pydcs: Path) -> None:
    rep.section(f"DCS install hooks ({dcs_dir})")
    ms = dcs_dir / "Scripts" / "MissionScripting.lua"
    if ms.is_file():
        text = read_text(ms)
        if not text.strip():
            rep.warn_(
                f"{ms} is empty (export_map_projection.py's restore does that when "
                "it had no backup): restore it from a backup, or repair DCS"
            )
        else:
            # Retribution players desanitize io/lfs themselves, so this isn't a
            # leftover on its own. Leftovers show as an open dcs_session below.
            sanitized = set(
                re.findall(
                    r"^[ \t]*sanitizeModule\(\s*['\"](\w+)['\"]\s*\)", text, re.M
                )
            )
            state = (
                f"sanitizes {', '.join(sorted(sanitized))}"
                if sanitized
                else "sanitizes nothing"
            )
            rep.info(
                f"Scripts/MissionScripting.lua {state} (Retribution players "
                "usually unsanitize io and lfs)"
            )
    mm = dcs_dir / "MissionEditor" / "modules" / "me_map_window.lua"
    if mm.is_file():
        if "dumpairportdata" in read_text(mm):
            rep.warn_(
                f"{mm} still has the airport-dump hook: run dcs_session.py restore"
            )
        else:
            rep.ok("me_map_window.lua has no airport-dump hook")
    if (DEFAULT_BACKUP_DIR / "session.json").is_file():
        rep.warn_(
            f"dcs_session.py has an open session ({DEFAULT_BACKUP_DIR}): once DCS "
            "is closed, run dcs_session.py restore"
        )
    elif any(
        (DEFAULT_BACKUP_DIR / n).is_file()
        for n in ("me_map_window.lua", "MissionScripting.lua")
    ):
        rep.warn_(
            f"{DEFAULT_BACKUP_DIR} has DCS file backups but no session: check whether "
            "you need them, then move them away (dcs_session.py setup refuses "
            "while they're there)"
        )
    kept = sorted(DEFAULT_BACKUP_DIR.glob("*.kept-*"))
    if kept:
        rep.warn_(
            f"pre-session copies kept by dcs_session.py restore (DCS changed the file "
            f"during the session): {', '.join(k.name for k in kept)} in "
            f"{DEFAULT_BACKUP_DIR}. Check whether you need them, then delete them."
        )
    me = dcs_dir / "MissionEditor" / "modules" / "me_mission.lua"
    if me.is_file():
        if "pydcs_export" in read_text(me):
            rep.warn_(f"{me} still has the pydcs_export.lua hook (update-pydcs)")


def check_dcs(rep: Report, r: Row) -> None:
    rep.section("DCS terrain")
    d = r.dcs
    if d is None:
        rep.warn_("not installed in this DCS install: exports can't be done here")
        return
    rep.ok(
        f"folder Mods/terrains/{d.folder}, theatre id {d.theatre_id!r}, "
        f"localizedName {d.localized!r}"
    )
    if d.borders:
        min_x, min_z, max_x, max_z = d.borders
        rep.info(
            "nodesMapBorders -> pydcs bounds: "
            f"mapping.Rectangle({max_x}, {min_z}, {min_x}, {max_z}, self)"
        )
    else:
        rep.warn_("no nodesMapBorders in MissionGenerator/nodesMap.lua: bounds by hand")
    if d.beacons_lua:
        rep.ok(f"{d.beacons_lua.name} present")
    else:
        rep.warn_("no beacons.lua: import_beacons.py will fail; ship an empty {} json")
    icon = d.path / "Theme" / "icon.png"
    if icon.is_file():
        rep.ok("Theme/icon.png present (source for Retribution's icon.gif)")
    else:
        rep.warn_("no Theme/icon.png: pick another Theme icon for icon.gif")


def check_pydcs(rep: Report, r: Row, pydcs: Path, coords: Optional[Path]) -> None:
    head = git(pydcs, "rev-parse", "--short", "HEAD") or "?"
    branch = git(pydcs, "rev-parse", "--abbrev-ref", "HEAD") or "?"
    rep.section(f"pydcs ({pydcs}, {branch} @ {head})")
    p = r.py
    if p is None:
        rep.todo_(f"no package in dcs/terrain/ with Terrain.name {r.tid!r}")
        return
    for f in ("__init__.py", f"{p.pkg}.py", "airports.py", "projection.py"):
        rep.check(
            (p.path / f).is_file(),
            f"dcs/terrain/{p.pkg}/{f}",
            f"missing dcs/terrain/{p.pkg}/{f}",
        )
    cls = p.cls or "?"
    if r.dcs and r.dcs.theatre_id:
        rep.check(
            p.name == r.dcs.theatre_id,
            f"class {cls} has name {p.name!r} (= DCS theatre id)",
            f"class {cls} has name {p.name!r}; must be the DCS theatre id "
            f"{r.dcs.theatre_id!r}",
        )
    else:
        rep.info(f"class {cls}, name {p.name!r}")

    init = read_text(pydcs / "dcs" / "terrain" / "__init__.py")
    rep.check(
        re.search(rf"from dcs\.terrain\.{p.pkg}\b.*\b{cls}\b", init) is not None,
        "exported from dcs/terrain/__init__.py",
        f"add `from dcs.terrain.{p.pkg} import {cls}` to dcs/terrain/__init__.py",
    )
    mission = read_text(pydcs / "dcs" / "mission.py")
    rep.check(
        (f'"{p.name}"' in mission or f"'{p.name}'" in mission)
        and f"terrain_.{cls}()" in mission,
        "dcs/mission.py loads its theatre",
        f'dcs/mission.py: add `elif imp_mission["theatre"] == "{p.name}": '
        f"self.terrain = terrain_.{cls}()`",
    )
    setup = read_text(pydcs / "setup.py")
    rep.check(
        f"dcs/terrain/{p.pkg}'" in setup or f'dcs/terrain/{p.pkg}"' in setup,
        "listed in setup.py packages",
        f"add 'dcs/terrain/{p.pkg}' to setup.py packages (else pip installs "
        "pydcs without it)",
    )
    emp = read_text(pydcs / "tools" / "export_map_projection.py")
    key = re.search(rf"[\"'](\w+)[\"']\s*:\s*{cls}\(\)", emp)
    if rep.check(
        key is not None,
        f"tools/export_map_projection.py key {key.group(1)!r}" if key else "",
        f"tools/export_map_projection.py: import {cls}, add it "
        "to ARG_TO_TERRAIN_MAP and CENTRAL_MERIDIANS",
    ):
        cm = re.search(rf"[\"']{key.group(1)}[\"']\s*:\s*(-?\d+)", emp)  # type: ignore[union-attr]
        proj_cm = (p.projection or {}).get("central_meridian")
        if not cm:
            rep.todo_(f"CENTRAL_MERIDIANS has no {key.group(1)!r}")  # type: ignore[union-attr]
        elif proj_cm is not None and float(cm.group(1)) != proj_cm:
            rep.warn_(
                f"CENTRAL_MERIDIANS says {cm.group(1)}, projection.py uses "
                f"{proj_cm:g}: make them match"
            )

    if r.dcs and r.dcs.borders and p.bounds:
        min_x, min_z, max_x, max_z = r.dcs.borders
        want = [max_x, min_z, min_x, max_z]
        if all(math.isclose(a, b, abs_tol=1) for a, b in zip(p.bounds, want)):
            rep.ok("bounds match nodesMapBorders")
        else:
            rep.warn_(
                f"bounds {p.bounds} differ from nodesMapBorders {want} "
                "(older terrains used hand-picked bounds)"
            )

    n = len(p.airports)
    if n == 0:
        rep.todo_(
            "airports.py has no airports (placeholder): run tools/airport_import.py"
        )
    else:
        rep.ok(
            f"airports.py: {n} airports, ids {min(a.id for a in p.airports)}-"
            f"{max(a.id for a in p.airports)}"
        )
        for label, values in (
            ("class", [a.cls for a in p.airports]),
            ("name", [a.name for a in p.airports]),
            ("id", [a.id for a in p.airports]),
        ):
            dups = sorted({str(v) for v in values if values.count(v) > 1})
            if dups:
                rep.todo_(
                    f"duplicate airport {label}s (one silently replaces the "
                    f"other): {', '.join(dups)}"
                )
        if p.all_airports_len is not None and p.all_airports_len != n:
            rep.todo_(f"ALL_AIRPORTS has {p.all_airports_len} entries, {n} classes")

    proj = p.projection
    if not proj:
        rep.todo_("projection.py has no TransverseMercator PARAMETERS")
    elif not proj.get("false_easting") and not proj.get("false_northing"):
        rep.todo_(
            "projection.py is a placeholder (false easting/northing 0): run "
            "fit_projection.py on coords.json"
        )
    else:
        rep.ok(f"projection: central_meridian {proj.get('central_meridian', 0):g}")
        if coords:
            check_projection(rep, p, coords)

    stray = [
        f.name
        for f in (pydcs / "dcs" / "terrain" / "projections").glob("*.py")
        if f.name not in ("__init__.py", "transversemercator.py")
    ]
    if stray:
        rep.warn_(
            f"dcs/terrain/projections/ has {stray}: export_map_projection.py "
            "output; the real file is <pkg>/projection.py. Delete it."
        )

    remote = upstream_remote(pydcs, "dcs-retribution/pydcs")
    if remote:
        on = has_path(
            pydcs, f"{remote}/retribution", f"dcs/terrain/{p.pkg}/airports.py"
        )
        if on:
            rep.ok(f"already on {remote}/retribution (fetched copy)")
        else:
            rep.info(f"not on {remote}/retribution yet (as of the last fetch)")


def check_projection(rep: Report, p: PydcsTerrain, coords: Path) -> None:
    if not coords.is_file():
        rep.warn_(f"{coords} not found; projection not checked")
        return
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        from fit_projection import WGS84, tmerc
        from pyproj import Transformer
    except (ImportError, SystemExit):
        rep.warn_("pyproj missing (use the Retribution venv); projection not checked")
        return
    data = json.loads(read_text(coords))
    proj = p.projection or {}
    crs = tmerc(
        int(proj["central_meridian"]), proj["false_easting"], proj["false_northing"]
    )
    to_xz = Transformer.from_crs(WGS84, crs)
    worst, worst_name = 0.0, ""
    for name, e in data.items():
        if name == "zero":
            continue
        x, z = to_xz.transform(e["LL"]["lat"], e["LL"]["lon"])
        err = math.hypot(x - e["point"]["x"], z - e["point"]["z"])
        if err > worst:
            worst, worst_name = err, name
    names = {a.name for a in p.airports}
    shared = names & set(data)
    if names and not shared:
        rep.warn_(
            f"no airbase in {coords.name} matches an airports.py name: is it "
            "from another map?"
        )
    rep.check(
        worst < 1.0,
        f"projection matches {coords.name}: worst {worst:.3f} m ({worst_name})",
        f"projection misses {coords.name} by {worst:.1f} m at {worst_name}: "
        "rerun fit_projection.py",
    )


def check_retribution(
    rep: Report, r: Row, ret: Path, dcs_dir: Optional[Path], pydcs: Path, load: bool
) -> None:
    rep.section(f"Retribution ({ret})")
    p = r.py
    cls = p.cls if p else None

    req = read_text(ret / "requirements.txt")
    pin_m = re.search(r"pydcs@([0-9a-f]{7,40})", req)
    pin = pin_m.group(1) if pin_m else None
    if p and pin:
        v = has_path(pydcs, pin, f"dcs/terrain/{p.pkg}/__init__.py")
        if v is None:
            rep.warn_(
                f"pin {pin[:10]} not in the local pydcs clone: fetch the remote that "
                "points at dcs-retribution/pydcs"
            )
        else:
            rep.check(
                v,
                f"requirements.txt pin {pin[:10]} includes the terrain",
                f"requirements.txt pin {pin[:10]} predates the terrain: bump it "
                "to the pydcs merge commit",
            )

    if cls:
        rep.check(
            registered_in_loader(ret, cls),
            "imported and in ALL_TERRAINS (game/theater/theaterloader.py)",
            f"game/theater/theaterloader.py: import {cls} and add {cls}() to "
            "ALL_TERRAINS",
        )

    t = r.ret
    if t is None:
        rep.todo_(
            f"no resources/theaters/<dir>/info.yaml with name/pydcs_name {r.tid!r}"
        )
    else:
        rep.ok(f"resources/theaters/{t.dir}/info.yaml (campaigns use theater: {t.dir})")
        icon = t.path / "icon.gif"
        if icon.is_file():
            size = gif_size(icon)
            if size is None:
                rep.todo_(f"{t.dir}/icon.gif is not a GIF")
            else:
                rep.ok(f"{t.dir}/icon.gif {size[0]}x{size[1]}")
        else:
            rep.todo_(f"missing resources/theaters/{t.dir}/icon.gif (fallback icon)")
        if (t.path / "landmap.p").is_file():
            rep.ok("landmap.p present")
        else:
            rep.warn_(
                "no landmap.p: theater loads but every point counts as land. A "
                "variant on a supported terrain's grid reuses that landmap; "
                "otherwise it's follow-up work (see reference.md, Landmap)"
            )
        if dcs_dir:
            thumb = dcs_dir / "Mods" / "terrains" / (t.key or "") / "Theme" / "icon.png"
            if thumb.is_file():
                rep.ok("DCS menu thumbnail resolves")
            else:
                rep.warn_(
                    f"menu thumbnail looks for Mods/terrains/{t.key}/Theme/icon.png"
                    ", which doesn't exist (DCS folder differs from theatre id), "
                    "so icon.gif is always used. Known for Sinai too."
                )

    bf = beacon_file(ret, r.tid)
    if bf.is_file():
        try:
            n = len(json.loads(read_text(bf)))
            rep.ok(f"beacons: resources/dcs/beacons/{bf.name} ({n} beacons)")
        except json.JSONDecodeError as e:
            rep.todo_(f"{bf.name} is not valid JSON: {e}")
        miss = missing_beacons(ret, p, r.tid)
        if miss:
            sample = ", ".join(miss[:6]) + (", ..." if len(miss) > 6 else "")
            rep.warn_(
                f"{len(miss)} beacon ids in pydcs airports.py aren't in {bf.name} "
                f"({sample}): those runways get no TACAN/ILS and their channels "
                "aren't reserved. Re-import the beacons (Phase 4). If a fresh "
                "import lacks them too, DCS doesn't define them: note it, don't "
                "add them by hand."
            )
    else:
        lower = r.tid.lower()
        hint = ""
        if r.dcs and r.dcs.folder.lower() != lower:
            hint = (
                f"; import_beacons.py writes {r.dcs.folder.lower()}.json, so add "
                f'"{lower}": "{r.dcs.folder.lower()}" to beacons_filename_mapper '
                "in game/dcs/beacons.py"
            )
        rep.todo_(f"missing resources/dcs/beacons/{bf.name}{hint}")

    names = [r.tid] + ([r.dcs.folder, r.dcs.localized or ""] if r.dcs else [])
    if t is not None and t.display:
        names.append(t.display)  # e.g. "Marianas WWII" vs localizedName "MarianasWWII"
    section = top_changelog_section(ret)
    remote = upstream_remote(ret, "dcs-retribution/dcs-retribution")
    shipped = (
        remote
        and cls
        and f"{cls}()"
        in (git(ret, "show", f"{remote}/dev:game/theater/theaterloader.py") or "")
    )
    if shipped:
        rep.info(f"already in {remote}/dev: no changelog entry needed")
    else:
        rep.check(
            any(n and squash(n) in squash(section) for n in names),
            "changelog.md top version mentions the terrain",
            "changelog.md: add `* **[Campaign Design]** Added support for <name> "
            "terrain` under the top version",
        )

    if load and t is not None:
        load_check(rep, ret, t.dir)


LOAD_CODE = """
import json, sys
import dcs
from game.theater.theaterloader import TheaterLoader
from game.dcs.beacons import Beacons
t = TheaterLoader(sys.argv[1]).load()
airports = list(t.terrain.airports.values())
print(json.dumps({
    "pydcs": dcs.__file__,
    "terrain": t.terrain.name,
    "airports": len(airports),
    "landmap": t.landmap is not None,
    "beacons": len(list(Beacons.iter_theater(t))),
    "off_land": [a.name for a in airports if t.landmap and not t.is_on_land(a.position)],
    "in_sea": [a.name for a in airports if t.is_in_sea(a.position)],
}))
"""


def load_check(rep: Report, ret: Path, theater_dir: str) -> None:
    r = subprocess.run(
        [sys.executable, "-c", LOAD_CODE, theater_dir],
        cwd=ret,
        capture_output=True,
        text=True,
        timeout=300,
    )
    last = r.stdout.strip().splitlines()[-1:] if r.stdout.strip() else []
    if r.returncode != 0 or not last:
        err = (r.stderr.strip().splitlines() or ["?"])[-1]
        rep.todo_(
            f"Retribution can't load the theater: {err} (does the pydcs this Python "
            "imports lack the terrain? Install the local checkout into the venv)"
        )
        return
    d = json.loads(last[0])
    rep.ok(
        f"loads via TheaterLoader: {d['terrain']}, {d['airports']} airports, "
        f"{d['beacons']} beacons, landmap {'yes' if d['landmap'] else 'no'} "
        f"(pydcs from {Path(d['pydcs']).parent})"
    )
    if d["off_land"]:
        rep.warn_(
            f"airfields outside the landmap's land zones: {', '.join(d['off_land'])}"
            " (fine for a beach strip a few metres off; otherwise fix the landmap)"
        )
    if d["in_sea"]:
        rep.warn_(
            f"airfields inside the landmap's sea zones: {', '.join(d['in_sea'])}: "
            "ground objects there can't be placed. Report it."
        )


# --------------------------------------------------------------------------- main


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("terrain", nargs="?")
    parser.add_argument("--dcs-dir")
    parser.add_argument("--pydcs", type=Path)
    parser.add_argument(
        "--retribution", type=Path, default=Path(__file__).resolve().parents[4]
    )
    parser.add_argument("--coords", type=Path)
    parser.add_argument("--load", action="store_true")
    args = parser.parse_args()

    ret: Path = args.retribution
    found = find_pydcs(ret, args.pydcs)
    if found is None or not is_pydcs_checkout(found):
        print(
            f"ERROR: no pydcs checkout found{f' at {found}' if found else ''}. Clone "
            "https://github.com/dcs-retribution/pydcs (branch retribution) and pass "
            "--pydcs DIR or set PYDCS_DIR."
        )
        return 1
    pydcs: Path = found
    print(f"pydcs: {pydcs}")
    dcs_dir = find_dcs_dir(args.dcs_dir)

    rows = build_rows(dcs_terrains(dcs_dir), pydcs_terrains(pydcs), ret_theaters(ret))
    print(f"DCS: {dcs_dir or 'not found (pass --dcs-dir)'}")
    if not args.terrain:
        req = read_text(ret / "requirements.txt")
        pin_m = re.search(r"pydcs@([0-9a-f]{7,40})", req)
        overview(rows, ret, pin_m.group(1) if pin_m else None, pydcs)
        return 0

    row = select(rows, args.terrain)
    if row is None:
        print(
            f"ERROR: no terrain matches {args.terrain!r}. Run without a name to list."
        )
        return 1

    rep = Report()
    print(f"Terrain: {row.tid}")
    check_dcs(rep, row)
    check_pydcs(rep, row, pydcs, args.coords)
    check_retribution(rep, row, ret, dcs_dir, pydcs, args.load)
    if dcs_dir:
        check_dcs_hooks(rep, dcs_dir, pydcs)
    print(f"\nRESULT: {rep.todo} TODO, {rep.warn} WARN")
    return 1 if rep.todo else 0


if __name__ == "__main__":
    sys.exit(main())
