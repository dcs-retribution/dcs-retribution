"""Validate a pydcs export and summarise what it changes, before copying it into pydcs.

Checks:
  * all expected export files exist, are recent, and were written in one run
  * export.log has no obvious errors
  * LEAK GUARD: no newly added unit/weapon matches something Retribution already
    defines in pydcs_extensions (i.e. a mod was installed during the export)
  * diff vs current pydcs/dcs: added / removed unit IDs, class names, weapons, countries
  * removed names that Retribution still references (will break Retribution)
  * new aircraft / ground units / ships without a resources/units/*.yaml file

Exit codes: 0 = no errors (warnings may exist), 1 = errors, do not proceed.

Usage:
    python check_export.py --pydcs ../pydcs --retribution . [--export-dir DIR]
                           [--dcs-dir "C:/Program Files/Eagle Dynamics/DCS World"]
                           [--max-age-hours 72]

--export-dir defaults to $PYDCS_SKILL_EXPORT_DIR or ~/pydcs_exports.
Stdlib only; run with any Python 3.10+.
"""

from __future__ import annotations

import argparse
import ast
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

EXPORT_FILES = [
    "planes.py",
    "helicopters.py",
    "vehicles.py",
    "ships.py",
    "statics.py",
    "countries.py",
    "weapons_data.py",
    "weapon_settings_data.py",
]
UNIT_FILES = ["planes.py", "helicopters.py", "vehicles.py", "ships.py", "statics.py"]
YAML_DIR_FOR = {
    "planes.py": "aircraft",
    "helicopters.py": "aircraft",
    "vehicles.py": "ground_units",
    "ships.py": "ships",
}
SEARCH_DIRS = ["game", "qt_ui", "pydcs_extensions", "resources", "tests"]
SEARCH_SUFFIXES = {".py", ".yaml", ".yml", ".json", ".lua"}
DCS_DIR_GUESSES = [
    r"C:\Program Files\Eagle Dynamics\DCS World",
    r"C:\Program Files\Eagle Dynamics\DCS World OpenBeta",
    r"C:\Program Files (x86)\Steam\steamapps\common\DCSWorld",
    r"D:\DCS World",
    r"D:\Eagle Dynamics\DCS World",
]


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    sections: list[tuple[str, list[str]]] = field(default_factory=list)

    def section(self, title: str, lines: list[str]) -> None:
        self.sections.append((title, lines or ["(none)"]))


# --------------------------------------------------------------------------- parsing


def _base_name(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _str_assign(body: list[ast.stmt], target: str) -> str | None:
    for stmt in body:
        if (
            isinstance(stmt, ast.Assign)
            and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and stmt.targets[0].id == target
            and isinstance(stmt.value, ast.Constant)
            and isinstance(stmt.value.value, str)
        ):
            return stmt.value.value
    return None


def unit_classes(tree: ast.AST) -> dict[str, str]:
    """Map unit id -> class name for every *Type subclass that declares an id."""
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        if not any(_base_name(b).endswith("Type") for b in node.bases):
            continue
        uid = _str_assign(node.body, "id")
        if uid is not None:
            out[uid] = node.name
    return out


def weapons(tree: ast.AST) -> dict[str, str]:
    """Map weapon attribute name -> clsid for classes named Weapons*."""
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.ClassDef) and node.name.startswith("Weapons")):
            continue
        for stmt in node.body:
            if not (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
                and isinstance(stmt.value, ast.Dict)
            ):
                continue
            clsid = ""
            for k, v in zip(stmt.value.keys, stmt.value.values):
                if (
                    isinstance(k, ast.Constant)
                    and k.value == "clsid"
                    and isinstance(v, ast.Constant)
                ):
                    clsid = str(v.value)
            out[stmt.targets[0].id] = clsid
    return out


def countries(tree: ast.AST) -> set[str]:
    return {
        n.name
        for n in getattr(tree, "body", [])
        if isinstance(n, ast.ClassDef)
        and any(_base_name(b) == "Country" for b in n.bases)
    }


def parse(path: Path, report: Report) -> ast.AST | None:
    try:
        return ast.parse(path.read_text(encoding="utf-8", errors="replace"), str(path))
    except SyntaxError as e:
        report.errors.append(f"{path} is not valid Python: {e}")
        return None


# --------------------------------------------------------------------------- checks


def check_files(export_dir: Path, max_age_h: float, report: Report) -> bool:
    missing = [f for f in EXPORT_FILES if not (export_dir / f).is_file()]
    if missing:
        report.errors.append(
            f"Missing export files in {export_dir}: {', '.join(missing)}"
        )
        return False
    mtimes = {f: (export_dir / f).stat().st_mtime for f in EXPORT_FILES}
    newest, oldest = max(mtimes.values()), min(mtimes.values())
    age_h = (time.time() - newest) / 3600
    lines = [
        f"Export dir: {export_dir}",
        f"Newest file written {age_h:.1f} h ago "
        f"({time.strftime('%Y-%m-%d %H:%M', time.localtime(newest))})",
    ]
    if age_h > max_age_h:
        report.warnings.append(
            f"Export is {age_h:.0f} h old (> {max_age_h} h). Confirm with the human that "
            "it came from the current DCS version, or re-export."
        )
    if newest - oldest > 600:
        report.warnings.append(
            "Export files were written more than 10 minutes apart - they may come from "
            "different export runs. Ask the human to re-export into an empty folder."
        )
    log = export_dir / "export.log"
    if log.is_file():
        text = log.read_text(encoding="utf-8", errors="replace").splitlines()
        bad = [
            l
            for l in text
            if re.search(r"error|fail|attempt to|stack traceback", l, re.I)
        ]
        lines.append(f"export.log: {len(text)} lines, {len(bad)} suspicious")
        for l in bad[:20]:
            report.warnings.append(f"export.log: {l.strip()}")
    else:
        report.warnings.append(
            "export.log not found; cannot confirm the export ran cleanly."
        )
    report.section("Export files", lines)
    return True


def dcs_version(dcs_dir: Path | None) -> str | None:
    candidates = [dcs_dir] if dcs_dir else [Path(p) for p in DCS_DIR_GUESSES]
    for d in candidates:
        cfg = d / "autoupdate.cfg"
        if cfg.is_file():
            m = re.search(r'"version"\s*:\s*"([^"]+)"', cfg.read_text(errors="replace"))
            if m:
                return f"{m.group(1)} (from {cfg})"
    return None


def extension_names(
    retribution: Path, report: Report
) -> tuple[dict[str, str], set[str]]:
    ids: dict[str, str] = {}
    clsids: set[str] = set()
    ext = retribution / "pydcs_extensions"
    for py in ext.rglob("*.py"):
        tree = parse(py, report)
        if tree is None:
            continue
        for uid in unit_classes(tree):
            ids[uid] = str(py.relative_to(retribution))
        clsids.update(c for c in weapons(tree).values() if c)
    return ids, clsids


def find_refs(
    retribution: Path, needles: dict[str, re.Pattern[str]]
) -> dict[str, list[str]]:
    hits: dict[str, list[str]] = {k: [] for k in needles}
    if not needles:
        return hits
    for d in SEARCH_DIRS:
        root = retribution / d
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if path.suffix.lower() not in SEARCH_SUFFIXES or not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            rel = path.relative_to(retribution).as_posix()
            for key, pat in needles.items():
                for i, line in enumerate(text.splitlines(), 1):
                    if pat.search(line):
                        hits[key].append(f"{rel}:{i}")
                        if len(hits[key]) >= 10:
                            break
    return hits


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--pydcs", type=Path, required=True, help="pydcs checkout")
    p.add_argument(
        "--retribution", type=Path, required=True, help="dcs-retribution checkout"
    )
    p.add_argument("--export-dir", type=Path)
    p.add_argument("--dcs-dir", type=Path)
    p.add_argument("--max-age-hours", type=float, default=72)
    a = p.parse_args()
    export_dir = a.export_dir or Path(
        os.environ.get("PYDCS_SKILL_EXPORT_DIR") or Path.home() / "pydcs_exports"
    )
    pydcs_dcs = a.pydcs / "dcs"
    report = Report()

    if not pydcs_dcs.is_dir():
        report.errors.append(f"{pydcs_dcs} not found - is --pydcs the pydcs repo root?")
    if not (a.retribution / "pydcs_extensions").is_dir():
        report.errors.append(f"{a.retribution} does not look like dcs-retribution")
    if report.errors or not check_files(export_dir, a.max_age_hours, report):
        return emit(report)

    ver = dcs_version(a.dcs_dir)
    report.section(
        "DCS version",
        [
            ver
            or "Not found automatically - ask the human for the DCS version (Main menu, bottom right)."
        ],
    )

    ext_ids, ext_clsids = extension_names(a.retribution, report)

    added_units: dict[str, list[str]] = {}
    removed_ids: dict[str, str] = {}  # id -> old class name
    renamed: list[str] = []
    leaks: list[str] = []
    unchanged_files: list[str] = []

    for f in UNIT_FILES:
        new_t, old_t = parse(export_dir / f, report), parse(pydcs_dcs / f, report)
        if new_t is None or old_t is None:
            continue
        new, old = unit_classes(new_t), unit_classes(old_t)
        if (export_dir / f).read_bytes().replace(b"\r\n", b"\n") == (
            pydcs_dcs / f
        ).read_bytes().replace(b"\r\n", b"\n"):
            unchanged_files.append(f)
        added = sorted(set(new) - set(old))
        added_units[f] = added
        for uid in sorted(set(old) - set(new)):
            removed_ids[uid] = old[uid]
        for uid in sorted(set(new) & set(old)):
            if new[uid] != old[uid]:
                renamed.append(f"{f}: id '{uid}' class {old[uid]} -> {new[uid]}")
        for uid in added:
            if uid in ext_ids:
                leaks.append(f"{f}: '{uid}' is defined by mod file {ext_ids[uid]}")

    new_w_t = parse(export_dir / "weapons_data.py", report)
    old_w_t = parse(pydcs_dcs / "weapons_data.py", report)
    added_w: list[str] = []
    removed_w: list[str] = []
    weapon_renames: dict[str, str] = {}  # old attr -> new attr (same clsid)
    if new_w_t and old_w_t:
        new_w, old_w = weapons(new_w_t), weapons(old_w_t)
        added_w = sorted(set(new_w) - set(old_w))
        removed_w = sorted(set(old_w) - set(new_w))
        # A removed name whose clsid still exists under a new name is a rename.
        new_by_clsid: dict[str, list[str]] = {}
        for w in added_w:
            if new_w[w]:
                new_by_clsid.setdefault(new_w[w], []).append(w)
        for w in removed_w:
            candidates = new_by_clsid.get(old_w[w], [])
            if len(candidates) == 1:
                weapon_renames[w] = candidates[0]
        removed_w = [w for w in removed_w if w not in weapon_renames]
        added_w = [w for w in added_w if w not in set(weapon_renames.values())]
        old_clsids = set(old_w.values())
        mod_weapon_leaks = [
            w
            for w in added_w
            if new_w[w] and new_w[w] in ext_clsids and new_w[w] not in old_clsids
        ]
        for w in mod_weapon_leaks:
            leaks.append(f"weapons_data.py: {w} (clsid {new_w[w]}) is a mod weapon")

    new_c_t = parse(export_dir / "countries.py", report)
    old_c_t = parse(pydcs_dcs / "countries.py", report)
    added_c = removed_c = []
    if new_c_t and old_c_t:
        added_c = sorted(countries(new_c_t) - countries(old_c_t))
        removed_c = sorted(countries(old_c_t) - countries(new_c_t))

    if leaks:
        report.errors.append(
            "MOD LEAK: the export contains modded content. A unit mod was installed "
            "during the export. Do NOT copy this export into pydcs; ask the human to "
            "move mods out of Saved Games/DCS/Mods and re-export."
        )
    report.section(
        "Mod leak guard",
        leaks or ["OK - no added unit/weapon matches pydcs_extensions"],
    )

    if len(unchanged_files) == len(UNIT_FILES) and not added_w and not removed_w:
        report.warnings.append(
            "Export is identical to current pydcs for all unit files and weapons. "
            "Either nothing changed in DCS or the export is stale."
        )

    report.section(
        "Added units",
        [f"{f}: {', '.join(ids)}" for f, ids in added_units.items() if ids],
    )
    report.section(
        "Removed unit ids (id -> old class)",
        [f"{k} -> {v}" for k, v in removed_ids.items()],
    )
    report.section("Class renames for an existing id", renamed)
    report.section(
        f"Added weapons ({len(added_w)}, new clsids; first 40 shown)",
        added_w[:40]
        + ([f"... and {len(added_w) - 40} more"] if len(added_w) > 40 else []),
    )
    report.section(
        f"Renamed weapons ({len(weapon_renames)}, same clsid; old -> new)",
        [f"{o} -> {n}" for o, n in sorted(weapon_renames.items())],
    )
    report.section(
        f"Removed weapons ({len(removed_w)}, clsid gone or ambiguous)", removed_w
    )
    report.section("Added countries", added_c)
    report.section("Removed countries", removed_c)

    # References in Retribution to things that disappeared.
    needles: dict[str, re.Pattern[str]] = {}
    for uid, cls in removed_ids.items():
        needles[f"unit id '{uid}'"] = re.compile(r"""(["'])""" + re.escape(uid) + r"\1")
        needles[f"class {cls}"] = re.compile(r"\." + re.escape(cls) + r"\b")
    for line in renamed:
        old_cls = line.split(" class ")[1].split(" -> ")[0]
        needles[f"class {old_cls}"] = re.compile(r"\." + re.escape(old_cls) + r"\b")
    for w in removed_w:
        needles[f"weapon {w} (removed)"] = re.compile(
            r"Weapons\." + re.escape(w) + r"\b"
        )
    for o, n in weapon_renames.items():
        needles[f"weapon {o} (rename to {n})"] = re.compile(
            r"Weapons\." + re.escape(o) + r"\b"
        )
    for c in removed_c:
        needles[f"country {c}"] = re.compile(r"\b" + re.escape(c) + r"\b")
    refs = find_refs(a.retribution, needles)
    broken = [f"{k}: {', '.join(v)}" for k, v in refs.items() if v]
    if broken:
        report.warnings.append(
            "Retribution still references removed/renamed pydcs names - see "
            "'Retribution references to removed names'. Fix or report these."
        )
    report.section("Retribution references to removed names", broken)

    missing_yaml: list[str] = []
    units_root = a.retribution / "resources" / "units"
    for f, ids in added_units.items():
        sub = YAML_DIR_FOR.get(f)
        if not sub:
            continue
        for uid in ids:
            if not (units_root / sub / f"{uid}.yaml").is_file():
                missing_yaml.append(f"{sub}/{uid}.yaml  (new in {f})")
    report.section(
        "New units with no resources/units yaml (report to human)", missing_yaml
    )

    return emit(report)


def emit(report: Report) -> int:
    print("# pydcs export check\n")
    for title, lines in report.sections:
        print(f"## {title}")
        for l in lines:
            print(f"- {l}")
        print()
    print("## Warnings")
    for w in report.warnings or ["(none)"]:
        print(f"- {w}")
    print("\n## Errors")
    for e in report.errors or ["(none)"]:
        print(f"- {e}")
    print(f"\nRESULT: {'FAIL' if report.errors else 'PASS'}")
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
