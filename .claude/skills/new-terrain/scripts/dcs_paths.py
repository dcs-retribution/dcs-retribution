"""Find the DCS install, its Saved Games folder and the pydcs checkout on any setup.

Shared by the new-terrain scripts. Each lookup takes an explicit value first, then an
environment variable, then detection:

  DCS install   --dcs-dir, $DCS_DIR, the registry (HKCU/HKLM Software\\Eagle Dynamics\\
                DCS World[ OpenBeta], value Path), then common install folders.
  Saved Games   --saved-games, $DCS_SAVED_GAMES, else <Saved Games>/DCS[.<variant>].
                <Saved Games> is the Windows known folder (it can be moved), else
                <home>/Saved Games. <variant> comes from <DCS>/dcs_variant.txt (DCS's
                own rule; OpenBeta installs say "openbeta").
  pydcs         --pydcs, $PYDCS_DIR, a sibling ../pydcs of the Retribution repo, then the
                checkout the running Python imports `dcs` from (an editable install).
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from typing import Optional

DCS_DIR_CANDIDATES = [
    Path("C:/Program Files/Eagle Dynamics/DCS World"),
    Path("D:/Eagle Dynamics/DCS World"),
    Path("D:/Program Files/Eagle Dynamics/DCS World"),
    Path("C:/Program Files/Eagle Dynamics/DCS World OpenBeta"),
    Path("D:/Eagle Dynamics/DCS World OpenBeta"),
]
DEFAULT_BACKUP_DIR = Path.home() / "dcs-terrain-export-backup"  # dcs_session.py
REGISTRY_KEYS = [
    "Software\\Eagle Dynamics\\DCS World",
    "Software\\Eagle Dynamics\\DCS World OpenBeta",
]


def is_dcs_dir(path: Path) -> bool:
    return (path / "Mods" / "terrains").is_dir()


def _registry_dcs_dirs() -> list[Path]:
    if sys.platform != "win32":
        return []
    import winreg

    out = []
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for key in REGISTRY_KEYS:
            try:
                with winreg.OpenKey(hive, key) as k:
                    value, _ = winreg.QueryValueEx(k, "Path")
            except OSError:
                continue
            out.append(Path(value))
    return out


def find_dcs_dir(arg: Optional[str] = None) -> Optional[Path]:
    """The DCS install, or None. An explicit or $DCS_DIR value is returned as given."""
    if arg:
        return Path(arg)
    env = os.environ.get("DCS_DIR")
    if env:
        return Path(env)
    for c in _registry_dcs_dirs() + DCS_DIR_CANDIDATES:
        if is_dcs_dir(c):
            return c
    return None


def saved_games_dir(dcs_dir: Optional[Path], arg: Optional[str] = None) -> Path:
    """DCS's Saved Games folder for this install (it may not exist yet)."""
    if arg:
        return Path(arg)
    env = os.environ.get("DCS_SAVED_GAMES")
    if env:
        return Path(env)
    name = "DCS"
    variant_file = dcs_dir / "dcs_variant.txt" if dcs_dir else None
    if variant_file and variant_file.is_file():
        variant = variant_file.read_text(encoding="utf-8", errors="replace").strip()
        if variant:
            name = f"DCS.{variant}"
    return saved_games_root() / name


# The Windows "Saved Games" known folder, which users can move (Properties > Location).
SAVED_GAMES_FOLDER_ID = "{4C5C32FF-BB9D-43b0-B5B4-2D72E54EAAA4}"


def saved_games_root() -> Path:
    """The user's Saved Games folder, wherever Windows has it."""
    if sys.platform == "win32":
        import winreg

        key = (
            "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\User Shell Folders"
        )
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                value, _ = winreg.QueryValueEx(k, SAVED_GAMES_FOLDER_ID)
            return Path(os.path.expandvars(value))
        except OSError:
            pass
    return Path.home() / "Saved Games"


def is_pydcs_checkout(path: Path) -> bool:
    return (path / "dcs" / "terrain").is_dir() and (path / "tools").is_dir()


def find_pydcs(retribution: Path, arg: Optional[Path] = None) -> Optional[Path]:
    """The pydcs git checkout (with tools/), or None. Never a site-packages copy."""
    if arg:
        return arg
    env = os.environ.get("PYDCS_DIR")
    if env:
        return Path(env)
    sibling = retribution.parent / "pydcs"
    if is_pydcs_checkout(sibling):
        return sibling
    spec = importlib.util.find_spec("dcs")
    if spec and spec.origin:
        root = Path(spec.origin).resolve().parent.parent
        if is_pydcs_checkout(root):
            return root
    return None
