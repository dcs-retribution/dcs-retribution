"""Extract a mod from a pydcs export and report everything Retribution needs to change.

The vanilla baseline is the current pydcs checkout (pydcs/dcs/*.py), which update-pydcs
keeps in sync with the installed DCS version. Anything in the modded export that is not
in the baseline is mod content.

What it does:
  1. Sanity-checks that the baseline matches the export's vanilla content.
  2. Extracts mod units (planes, helicopters, vehicles, ships, statics) and mod weapons
     (by clsid), and writes a ready-to-adapt extension module (decorators added,
     classes dedented, mod weapon references rewritten to the mod Weapons class).
  3. With --extension: compares against the existing pydcs_extensions/<mod> module and
     reports added / removed / changed units, added / removed / renamed weapons.
  4. For removed units: looks for a base-game replacement (same id, or a CHAP_ unit with
     a matching name) and lists every reference in Retribution (by id, class name and
     yaml variant name) that a migration must handle.
  5. Builds a checklist for added units: unit yaml, faction.py remove_* calls,
     radar_db, aircraft icons/banners/payloads, and shows the mod's version label.

Usage (from the dcs-retribution root):
    python mod_report.py --pydcs ../pydcs --retribution . \
        [--extension pydcs_extensions/<mod>] [--export-dir DIR] [--out DIR]

--export-dir defaults to $PYDCS_SKILL_EXPORT_DIR or ~/pydcs_exports.
--out defaults to <system temp>/retribution_mod_report (outside the repo).
Exit codes: 0 report written, 1 cannot proceed (missing files, baseline mismatch).
Stdlib only.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
import tempfile
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

UNIT_FILES = ["planes.py", "helicopters.py", "vehicles.py", "ships.py", "statics.py"]
DECORATOR = {
    "planes.py": "planemod",
    "helicopters.py": "helicoptermod",
    "vehicles.py": "vehiclemod",
    "ships.py": "shipmod",
}
STATIC_DECORATOR = {"Cargo": "cargomod", "Fortification": "fortificationmod"}
YAML_DIR = {
    "planes.py": "aircraft",
    "helicopters.py": "aircraft",
    "vehicles.py": "ground_units",
    "ships.py": "ships",
}
REMOVE_FN = {
    "planes.py": "remove_aircraft",
    "helicopters.py": "remove_aircraft",
    "vehicles.py": "remove_vehicle",
    "ships.py": "remove_ship",
}
REF_DIRS = ["resources", "game", "qt_ui", "tests"]
REF_SUFFIXES = {".py", ".yaml", ".yml", ".json", ".lua"}
AIR_DEFENCE_PARENTS = {"AirDefence"}


# --------------------------------------------------------------------------- model


@dataclass
class Unit:
    id: str
    cls: str
    file: str  # export file name, e.g. vehicles.py
    parent: str  # enclosing category class (vehicles/statics) or ""
    display: str
    source: str  # dedented class source
    node: ast.ClassDef
    detection_range: float = 0


@dataclass
class Weapon:
    attr: str
    clsid: str
    source: str
    settings_hash: str | None


@dataclass
class Module:
    units: dict[str, Unit] = field(default_factory=dict)
    weapons: dict[str, Weapon] = field(default_factory=dict)  # by clsid
    settings: set[str] = field(default_factory=set)


def _base(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _const(body: list[ast.stmt], name: str) -> Any:
    for s in body:
        if (
            isinstance(s, ast.Assign)
            and len(s.targets) == 1
            and isinstance(s.targets[0], ast.Name)
            and s.targets[0].id == name
            and isinstance(s.value, ast.Constant)
        ):
            return s.value.value
    return None


def _segment(lines: list[str], node: ast.AST) -> str:
    start = node.lineno - 1  # type: ignore[attr-defined]
    decos = getattr(node, "decorator_list", [])
    if decos:
        start = decos[0].lineno - 1
    chunk = lines[start : node.end_lineno]  # type: ignore[attr-defined]
    return textwrap.dedent("".join(chunk)).rstrip() + "\n"


def parse_units(path: Path, fname: str, mod: Module) -> None:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines(keepends=True)
    tree = ast.parse(text, str(path))

    def visit(nodes: list[ast.stmt], parent: str) -> None:
        for n in nodes:
            if not isinstance(n, ast.ClassDef):
                continue
            if any(_base(b).endswith("Type") for b in n.bases):
                uid = _const(n.body, "id")
                if isinstance(uid, str):
                    mod.units[uid] = Unit(
                        id=uid,
                        cls=n.name,
                        file=fname,
                        parent=parent,
                        display=str(_const(n.body, "name") or ""),
                        source=_segment(lines, n),
                        node=n,
                        detection_range=float(_const(n.body, "detection_range") or 0),
                    )
            else:
                visit(n.body, n.name)

    visit(tree.body, "")


def parse_weapons(path: Path, mod: Module) -> None:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines(keepends=True)
    for n in ast.walk(ast.parse(text, str(path))):
        if not (isinstance(n, ast.ClassDef) and n.name.startswith("Weapons")):
            continue
        for s in n.body:
            if not (
                isinstance(s, ast.Assign)
                and len(s.targets) == 1
                and isinstance(s.targets[0], ast.Name)
                and isinstance(s.value, ast.Dict)
            ):
                continue
            clsid, h = "", None
            for k, v in zip(s.value.keys, s.value.values):
                if isinstance(k, ast.Constant) and k.value == "clsid":
                    clsid = str(getattr(v, "value", ""))
                if (
                    isinstance(k, ast.Constant)
                    and k.value == "settings"
                    and isinstance(v, ast.Subscript)
                    and isinstance(v.slice, ast.Constant)
                ):
                    h = str(v.slice.value)
            if clsid:
                mod.weapons[clsid] = Weapon(
                    s.targets[0].id, clsid, _segment(lines, s), h
                )


def parse_settings(path: Path, mod: Module) -> None:
    text = path.read_text(encoding="utf-8", errors="replace")
    mod.settings = set(re.findall(r'^\s{4}"([0-9a-f]{8})":', text, re.M))


def load(dir_: Path) -> Module:
    mod = Module()
    for f in UNIT_FILES:
        if (dir_ / f).is_file():
            parse_units(dir_ / f, f, mod)
    if (dir_ / "weapons_data.py").is_file():
        parse_weapons(dir_ / "weapons_data.py", mod)
    if (dir_ / "weapon_settings_data.py").is_file():
        parse_settings(dir_ / "weapon_settings_data.py", mod)
    return mod


def load_extension(path: Path) -> Module:
    """Parse an existing pydcs_extensions module (file or package dir)."""
    mod = Module()
    files = [path] if path.is_file() else sorted(path.glob("*.py"))
    for py in files:
        if py.name == "__init__.py":
            continue
        text = py.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines(keepends=True)
        tree = ast.parse(text, str(py))
        for n in tree.body:
            if isinstance(n, ast.ClassDef) and any(
                _base(b).endswith("Type") for b in n.bases
            ):
                uid = _const(n.body, "id")
                if isinstance(uid, str):
                    deco = [_base(d) for d in n.decorator_list if _base(d)]
                    f = {
                        "planemod": "planes.py",
                        "helicoptermod": "helicopters.py",
                        "vehiclemod": "vehicles.py",
                        "shipmod": "ships.py",
                    }.get(deco[0] if deco else "", "statics.py")
                    mod.units[uid] = Unit(
                        uid,
                        n.name,
                        f,
                        "",
                        str(_const(n.body, "name") or ""),
                        _segment(lines, n),
                        n,
                        float(_const(n.body, "detection_range") or 0),
                    )
        tmp = Module()
        parse_weapons(py, tmp)
        mod.weapons.update(tmp.weapons)
    return mod


# --------------------------------------------------------------------------- compare helpers


def norm_id(s: str) -> str:
    s = re.sub(r"^(CHAP|CH)[_ -]", "", s, flags=re.I)
    s = re.sub(r"\[CH\]", "", s)
    return re.sub(r"[^a-z0-9]", "", s.lower())


def members(node: ast.ClassDef, weapon_alias: re.Pattern[str]) -> dict[str, str]:
    """Top-level members of a unit class -> normalised AST dump (format-insensitive)."""
    out: dict[str, str] = {}
    for s in node.body:
        key = None
        if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name):
            key = s.targets[0].id
        elif isinstance(s, ast.ClassDef):
            key = f"class {s.name}"
        elif isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name):
            key = s.target.id
        if key:
            out[key] = weapon_alias.sub("Name(id='Weapons'", ast.dump(s))
    return out


def find_refs(
    root: Path, needles: dict[str, re.Pattern[str]], skip: set[Path]
) -> dict[str, list[str]]:
    hits: dict[str, list[str]] = {k: [] for k in needles}
    if not needles:
        return hits
    for d in REF_DIRS:
        base = root / d
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if p.suffix.lower() not in REF_SUFFIXES or not p.is_file() or p in skip:
                continue
            if "plugins" in p.relative_to(root).parts:  # vendored Lua (Moose, etc.)
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            rel = p.relative_to(root).as_posix()
            for k, pat in needles.items():
                if len(hits[k]) >= 15:
                    continue
                for i, line in enumerate(text.splitlines(), 1):
                    if pat.search(line):
                        hits[k].append(f"{rel}:{i}")
    return hits


def yaml_variants(path: Path) -> list[str]:
    """Variant names from a unit yaml (keys under `variants:`), without a yaml lib."""
    if not path.is_file():
        return []
    out, inside = [], False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if re.match(r"^variants:\s*$", line):
            inside = True
            continue
        if inside:
            if line and not line.startswith((" ", "\t")):
                break
            m = re.match(r"^\s{2}(?:\"(.+?)\"|'(.+?)'|([^:#][^:]*?)):", line)
            if m:
                out.append(next(g for g in m.groups() if g))
    return out


# --------------------------------------------------------------------------- generation


def camel(name: str) -> str:
    return "".join(p[:1].upper() + p[1:] for p in re.split(r"[^A-Za-z0-9]+", name) if p)


def generate(
    units: list[Unit],
    weapons: list[Weapon],
    weapons_cls: str,
    baseline_settings: set[str],
) -> tuple[str, list[str]]:
    notes: list[str] = []
    mod_attrs = {w.attr for w in weapons}
    imports = (
        {"from dcs import unittype"}
        if any(u.file in ("vehicles.py", "ships.py", "statics.py") for u in units)
        else set()
    )
    if any(u.file == "planes.py" for u in units):
        imports.add("from dcs.planes import PlaneType")
    if any(u.file == "helicopters.py" for u in units):
        imports.add("from dcs.helicopters import HelicopterType")
    if any(u.file in ("planes.py", "helicopters.py") for u in units):
        imports.add("from typing import Any, Dict, List, Set")
        imports.add("from dcs import task")
        imports.add("from dcs.unitpropertydescription import UnitPropertyDescription")
        imports.add("from dcs.weapons_data import Weapons")
    decos = set()
    body: list[str] = []

    if weapons:
        imports.add("from pydcs_extensions.weapon_injector import inject_weapons")
        lines = [f"class {weapons_cls}:"]
        for w in sorted(weapons, key=lambda w: w.attr):
            src = w.source
            if w.settings_hash and w.settings_hash not in baseline_settings:
                notes.append(
                    f"Weapon {w.attr} uses settings hash {w.settings_hash} that is not in "
                    "vanilla pydcs. Copy that entry from the export's "
                    "weapon_settings_data.py into the extension, or drop the settings key."
                )
            if w.settings_hash:
                imports.add(
                    "from dcs.weapon_settings_data import weapon_settings_registry"
                )
            lines.append(textwrap.indent(src.rstrip(), "    "))
        body.append("\n".join(lines) + f"\n\n\ninject_weapons({weapons_cls})\n")

    alias = (
        re.compile(r"\bWeapons\.(" + "|".join(map(re.escape, mod_attrs)) + r")\b")
        if mod_attrs
        else None
    )
    for u in units:
        deco = DECORATOR.get(u.file) or STATIC_DECORATOR.get(u.parent)
        if not deco:
            notes.append(
                f"{u.id}: static in category '{u.parent}' has no matching mod decorator."
            )
            deco = "fortificationmod"
        decos.add(deco)
        src = u.source
        if alias:
            src = alias.sub(lambda m: f"{weapons_cls}.{m.group(1)}", src)
        if u.file == "statics.py" or u.parent:
            src = re.sub(
                r"\(\s*(?:unittype\.)?(\w+Type)\s*\)", r"(unittype.\1)", src, count=1
            )
            imports.add("from dcs import unittype")
        body.append(f"@{deco}\n{src}")

    if decos:
        imports.add(f"from game.modsupport import {', '.join(sorted(decos))}")
    header = "# Generated by .claude/skills/mod-support/scripts/mod_report.py - adapt, don't commit as-is.\n"
    code = header + "\n".join(sorted(imports)) + "\n\n\n" + "\n\n".join(body)
    return code, notes


# --------------------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pydcs", type=Path, required=True)
    ap.add_argument("--retribution", type=Path, required=True)
    ap.add_argument(
        "--extension", type=Path, help="existing pydcs_extensions/<mod> dir or file"
    )
    ap.add_argument("--export-dir", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()

    R = a.retribution
    export_dir = a.export_dir or Path(
        os.environ.get("PYDCS_SKILL_EXPORT_DIR") or Path.home() / "pydcs_exports"
    )
    out_dir = a.out or Path(tempfile.gettempdir()) / "retribution_mod_report"
    out: list[str] = []
    problems: list[str] = []
    todo: list[str] = []
    human: list[str] = []

    def sec(title: str, lines: list[str]) -> None:
        out.append(f"## {title}")
        out.extend(f"- {l}" for l in (lines or ["(none)"]))
        out.append("")

    missing = [
        f for f in UNIT_FILES + ["weapons_data.py"] if not (export_dir / f).is_file()
    ]
    if missing:
        print(f"Missing export files in {export_dir}: {missing}")
        return 1

    base = load(a.pydcs / "dcs")
    exp = load(export_dir)

    # 1. baseline sanity
    vanish = sorted(set(base.units) - set(exp.units))
    changed_vanilla = sorted(
        uid
        for uid in set(base.units) & set(exp.units)
        if ast.dump(base.units[uid].node) != ast.dump(exp.units[uid].node)
    )
    sec(
        "Baseline check (pydcs vs export vanilla content)",
        [
            f"Export: {export_dir}",
            f"{len(vanish)} pydcs units missing from export: {', '.join(vanish[:15])}",
            f"{len(changed_vanilla)} pydcs units changed in export: {', '.join(changed_vanilla[:15])}",
        ],
    )
    if len(vanish) > 5 or len(changed_vanilla) > 20:
        problems.append(
            "pydcs does not match the installed DCS version. Run the update-pydcs skill "
            "first, or do a vanilla export and pass it as the baseline."
        )
    elif changed_vanilla:
        todo.append(
            "Stock units changed by the export: "
            + ", ".join(changed_vanilla)
            + ". If the mod alters stock aircraft (extra pylons/weapons), use "
            "pydcs_extensions/pylon_injector.py (see f4e_expanded_weapons). Otherwise pydcs is stale."
        )

    # 2. mod content
    ext_all: dict[str, str] = {}
    for py in (R / "pydcs_extensions").rglob("*.py"):
        try:
            for uid in load_extension(py).units:
                ext_all[uid] = py.parent.name
        except SyntaxError:
            pass
    target_name = a.extension.name if a.extension else None
    if a.extension and a.extension.is_file():
        target_name = a.extension.parent.name

    new_units = [exp.units[u] for u in sorted(set(exp.units) - set(base.units))]
    other = [u for u in new_units if ext_all.get(u.id) not in (None, target_name)]
    if other:
        problems.append(
            "Export contains units of OTHER mods: "
            + ", ".join(f"{u.id} ({ext_all[u.id]})" for u in other)
            + ". Only the mod being worked on should be installed during the export."
        )
    mod_units = [u for u in new_units if u not in other]
    mod_weapons = [w for c, w in exp.weapons.items() if c not in base.weapons]
    if not mod_units and not mod_weapons and not changed_vanilla:
        problems.append(
            "The export contains no mod content (identical to vanilla pydcs). The mod was "
            "not installed or not loaded during the export. Re-export with it installed."
        )
    sec(
        f"Mod units in export ({len(mod_units)})",
        [
            f"{u.file}{'/' + u.parent if u.parent else ''}: {u.id} = {u.cls} \"{u.display}\""
            for u in mod_units
        ],
    )
    sec(
        f"Mod weapons in export ({len(mod_weapons)}, by clsid)",
        [f"{w.attr} {w.clsid}" for w in mod_weapons[:60]],
    )

    # 3. compare with existing extension
    ext = load_extension(a.extension) if a.extension else Module()
    if a.extension and not ext.units and not ext.weapons:
        problems.append(f"No units or weapons parsed from {a.extension}.")
    weapons_cls = next(
        (
            m.group(1)
            for m in re.finditer(
                r"^class (Weapons\w*):",
                "\n".join(
                    p.read_text(encoding="utf-8", errors="replace")
                    for p in (
                        [a.extension]
                        if a.extension and a.extension.is_file()
                        else (sorted(a.extension.glob("*.py")) if a.extension else [])
                    )
                ),
                re.M,
            )
        ),
        "Weapons" + camel(target_name or "Mod"),
    )

    exp_ids = {u.id for u in mod_units}
    added = sorted(exp_ids - set(ext.units))
    removed = sorted(set(ext.units) - exp_ids)
    # In ast.dump output a mod weapons class shows up as Name(id='WeaponsUH60L'...).
    alias = re.compile(r"Name\(id='Weapons\w*'")
    changed: list[str] = []
    for uid in sorted(exp_ids & set(ext.units)):
        m_new = members(exp.units[uid].node, alias)
        m_old = members(ext.units[uid].node, alias)
        diffs = []
        for k in sorted(set(m_new) | set(m_old)):
            if m_new.get(k) == m_old.get(k):
                continue
            if k not in m_old:
                diffs.append(f"+{k}")
            elif k not in m_new:
                diffs.append(f"-{k}")
            else:
                o = _const(ext.units[uid].node.body, k)
                n = _const(exp.units[uid].node.body, k)
                diffs.append(
                    f"{k} {o!r}->{n!r}" if o is not None or n is not None else k
                )
        if ext.units[uid].cls != exp.units[uid].cls:
            diffs.insert(0, f"class name {ext.units[uid].cls} -> {exp.units[uid].cls}")
        if diffs:
            changed.append(f"{uid}: {', '.join(diffs)}")
    if a.extension:
        sec("Units ADDED by this mod version", added)
        sec("Units REMOVED from this mod version", removed)
        sec("Units CHANGED (members that differ; formatting ignored)", changed)
        w_new = {w.clsid: w for w in mod_weapons}
        w_add = sorted(set(w_new) - set(ext.weapons))
        w_rem = sorted(set(ext.weapons) - set(w_new))
        w_ren = sorted(
            f"{ext.weapons[c].attr} -> {w_new[c].attr} ({c})"
            for c in set(w_new) & set(ext.weapons)
            if ext.weapons[c].attr != w_new[c].attr
        )
        # clsids the extension defines that vanilla pydcs now has
        w_vanilla = sorted(c for c in w_rem if c in base.weapons)
        sec("Weapons added (clsid)", [f"{w_new[c].attr} {c}" for c in w_add])
        sec(
            "Weapons removed (clsid)",
            [
                f"{ext.weapons[c].attr} {c}"
                + ("  <- now in vanilla pydcs" if c in base.weapons else "")
                for c in w_rem
            ],
        )
        sec("Weapons renamed (same clsid)", w_ren)
        if w_vanilla:
            todo.append(
                f"{len(w_vanilla)} mod weapon clsid(s) are now in vanilla pydcs: drop them "
                f"from {weapons_cls} and use Weapons.<vanilla name> instead."
            )
        if w_ren:
            todo.append(
                "Renamed weapons: update references to the old attribute names."
            )

    # 4. removed units: migration candidates + references
    mig: list[str] = []
    needles: dict[str, re.Pattern[str]] = {}
    for uid in removed:
        old = ext.units[uid]
        exact = base.units.get(uid)
        similar = [
            u
            for u in base.units.values()
            if u.id != uid
            and (
                norm_id(u.id) == norm_id(uid)
                or (old.display and norm_id(u.display) == norm_id(old.display))
            )
        ]
        cand = (
            f"SAME ID now in base game ({exact.file}: {exact.cls})"
            if exact
            else (
                "base-game candidate(s): "
                + ", ".join(
                    f"{u.id} ({u.file}{'/' + u.parent if u.parent else ''}.{u.cls}), "
                    f'new variant name: "{u.display}"'
                    for u in similar
                )
                if similar
                else "no base-game equivalent found: renamed within the mod? (check ADDED) or dropped"
            )
        )
        ysub = YAML_DIR.get(old.file, "ground_units")
        yfile = R / "resources" / "units" / ysub / f"{uid}.yaml"
        variants = yaml_variants(yfile)
        mig.append(
            f"{uid} ({old.cls}; yaml {yfile.relative_to(R).as_posix() if yfile.is_file() else 'none'}; variants {variants}): {cand}"
        )
        needles[f"{uid} id"] = re.compile(r"[\"'/]" + re.escape(uid) + r"[\"'.]")
        needles[f"{uid} class {old.cls}"] = re.compile(
            r"\b\w+\." + re.escape(old.cls) + r"\b"
        )
        for v in variants:
            needles[f"{uid} variant '{v}'"] = re.compile(re.escape(v))
    if a.extension:
        sec("Removed units: base-game replacement candidates", mig)
        skip = set()
        if a.extension.is_dir():
            skip = set(a.extension.glob("*.py"))
        elif a.extension:
            skip = {a.extension}
        refs = find_refs(R, needles, skip)
        sec(
            "References to removed units (each needs a migration decision)",
            [f"{k}: {', '.join(v)}" for k, v in refs.items() if v],
        )

    # 5. checklist for added units
    faction_py = (R / "game" / "factions" / "faction.py").read_text(encoding="utf-8")
    radar_db = (R / "game" / "data" / "radar_db.py").read_text(encoding="utf-8")
    check: list[str] = []
    for uid in (added if a.extension else sorted(exp_ids)):
        u = exp.units[uid]
        items = []
        sub = YAML_DIR.get(u.file)
        if sub and not (R / "resources" / "units" / sub / f"{uid}.yaml").is_file():
            items.append(f"yaml resources/units/{sub}/{uid}.yaml (draft)")
        fn = REMOVE_FN.get(u.file)
        if fn and f'{fn}("{uid}")' not in faction_py:
            items.append(f'faction.py {fn}("{uid}")')
        if (
            u.parent in AIR_DEFENCE_PARENTS
            or (u.file == "ships.py" and u.detection_range > 0)
        ) and u.cls not in radar_db:
            items.append(
                "radar_db.py? (has radar: check if it is a search/track radar or radar SAM/ship)"
            )
        if u.file in ("planes.py", "helicopters.py"):
            ui = R / "resources" / "ui" / "units" / "aircrafts"
            if not (ui / "icons" / f"{uid}_24.jpg").is_file():
                items.append(
                    f"HUMAN: icon resources/ui/units/aircrafts/icons/{uid}_24.jpg (91x24 JPEG)"
                )
            if not (ui / "banners" / f"{uid}.jpg").is_file():
                items.append(
                    f"HUMAN: banner resources/ui/units/aircrafts/banners/{uid}.jpg (720x360 JPEG)"
                )
            if not (R / "resources" / "customized_payloads" / f"{uid}.lua").is_file():
                items.append(f"HUMAN: payloads resources/customized_payloads/{uid}.lua")
        if items:
            check.append(f"{uid}: " + "; ".join(items))
    sec("Checklist for new units", check)
    stale = []
    for uid in removed if a.extension else []:
        fn = REMOVE_FN.get(ext.units[uid].file, "remove_vehicle")
        if f'"{uid}"' in faction_py:
            stale.append(f'faction.py still has {fn}("{uid}")')
        if ext.units[uid].cls in radar_db:
            stale.append(f"radar_db.py still references {ext.units[uid].cls}")
    sec("Stale entries for removed units", stale)

    # version label
    setting = None
    some_ids = [u for u in (list(ext.units) or sorted(exp_ids))]
    for uid in some_ids:
        m = re.search(
            r"if not mod_settings\.(\w+):(?:(?!if not mod_settings).)*?\""
            + re.escape(uid)
            + '"',
            faction_py,
            re.S,
        )
        if m:
            setting = m.group(1)
            break
    label_lines = []
    if setting:
        qgs = (R / "qt_ui/windows/newgame/WizardPages/QGeneratorSettings.py").read_text(
            encoding="utf-8"
        )
        qgs = qgs[qgs.find("mod_pairs = [") :]
        m = re.search(
            r"\(\s*\"([^\"]+)\",\s*self\." + re.escape(setting) + r"\s*,?\s*\)", qgs
        )
        label_lines.append(f"ModSettings field: {setting}")
        label_lines.append(
            f"QGeneratorSettings label: {m.group(1) if m else 'not found'}"
        )
    else:
        label_lines.append(
            "No ModSettings field found: new mod -> wire it up (see reference.md 'New mod wiring')."
        )
    sec("Mod settings / version label", label_lines)

    # generated module
    out_dir.mkdir(parents=True, exist_ok=True)
    if a.extension:
        changed_ids = [c.split(":")[0] for c in changed]
        gen_units = [exp.units[u] for u in sorted(set(added) | set(changed_ids))]
        gen_weapons = [w for w in mod_weapons if w.clsid not in ext.weapons]
    else:
        gen_units, gen_weapons = mod_units, mod_weapons
    code, notes = generate(gen_units, gen_weapons, weapons_cls, base.settings)
    full_code, full_notes = generate(mod_units, mod_weapons, weapons_cls, base.settings)
    (out_dir / "generated_changed_units.py").write_text(code, encoding="utf-8")
    (out_dir / "generated_full_module.py").write_text(full_code, encoding="utf-8")
    human.extend(sorted(set(notes + full_notes)))
    summary = {
        "export_dir": str(export_dir),
        "extension": str(a.extension) if a.extension else None,
        "weapons_class": weapons_cls,
        "mod_units": [
            {
                "id": u.id,
                "class": u.cls,
                "file": u.file,
                "parent": u.parent,
                "name": u.display,
            }
            for u in mod_units
        ],
        "added": added,
        "removed": removed,
        "changed": changed,
        "mod_weapons": [{"attr": w.attr, "clsid": w.clsid} for w in mod_weapons],
    }
    (out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    sec(
        "Generated code",
        [
            f"{(out_dir / 'generated_full_module.py').as_posix()}: every mod unit + weapon, export order",
            f"{(out_dir / 'generated_changed_units.py').as_posix()}: only added/changed units + new weapons",
            f"{(out_dir / 'summary.json').as_posix()}",
        ],
    )

    print("# Mod report\n")
    print("\n".join(out))
    print("## To do (derived)")
    for t in todo or ["(none)"]:
        print(f"- {t}")
    print("\n## Notes for a human")
    for h in human or ["(none)"]:
        print(f"- {h}")
    print("\n## Problems")
    for p in problems or ["(none)"]:
        print(f"- {p}")
    print(f"\nRESULT: {'STOP' if problems else 'OK'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
