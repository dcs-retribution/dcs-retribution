"""Adapts the upstream Pretense script to MOOSE during mission generation.

resources/plugins/pretense/pretense_compiled.lua is kept exactly as upstream ships it,
which means it is written against MIST. Retribution missions load MOOSE and
retribution_utils.lua instead, so the changes needed to run on those are injected into a
copy of the script, and that copy is what goes into the mission.

- The new `pretensescriptinjector.py` rewrites every `mist.*` call in the upstream
  compiled script into `UTILS.*` / `RetUtils.*` / MOOSE equivalents
  (vectors, distances, polygons, MGRS, random points, respawn/teleport, group-database access,
  coalition checks), renames mission classes `SEAD`/`CSAR` → `PretenseSEAD`/`PretenseCSAR`
  to avoid clobbering MOOSE classes, and replaces the O(n) zone-name lookup with an indexed one.
  It __raises `PretenseInjectionError`__ if the upstream script changes shape
  (any injection pattern not matching, or a leftover `mist.` reference)
  — so future upstream updates to `pretense_compiled.lua` will fail loudly at mission-generation
  time.

- The injector writes `pretense_compiled_injected.lua` into `resources/plugins/pretense/`
  on every generation run — a generated artifact appearing in the resources tree.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

PRETENSE_SCRIPT = "pretense_compiled.lua"
INJECTED_PRETENSE_SCRIPT = "pretense_compiled_injected.lua"

MIST_REFERENCE = re.compile(r"\bmist\s*[.\[].*")


class PretenseInjectionError(RuntimeError):
    """The Pretense script doesn't look the way the injector expects."""


@dataclass(frozen=True)
class Injection:
    """Replaces every match of a pattern, which must occur at least once."""

    pattern: re.Pattern[str]
    replacement: str

    @classmethod
    def literal(cls, old: str, new: str) -> Injection:
        return cls(re.compile(re.escape(old)), new.replace("\\", r"\\"))

    @classmethod
    def regex(cls, pattern: str, replacement: str) -> Injection:
        return cls(re.compile(pattern, re.MULTILINE), replacement)

    def apply(self, source: str) -> str:
        result, count = self.pattern.subn(self.replacement, source)
        if not count:
            raise PretenseInjectionError(
                f"Nothing in the Pretense script matches {self.pattern.pattern!r}. If "
                "the script was updated, update game/pretense/pretensescriptinjector.py."
            )
        return result


# Upstream scans every trigger zone of the mission on each lookup by name.
ZONE_LOOKUP = """\
	function CustomZone:getByName(name)
		local obj = {}
		obj.name = name
		
		local zd = nil
		for _,v in ipairs(env.mission.triggers.zones) do
			if v.name == name then
				zd = v
				break
			end
		end
"""

INDEXED_ZONE_LOOKUP = """\
	-- Mission trigger zones indexed by name. The zone list never changes during a
	-- mission, so it is indexed once instead of being scanned on every lookup.
	local zoneDataByName = nil
	local function findZoneData(name)
		if not zoneDataByName then
			zoneDataByName = {}
			for _,v in ipairs(env.mission.triggers.zones) do
				-- the first zone with a given name wins, like the scan this replaces
				if zoneDataByName[v.name] == nil then
					zoneDataByName[v.name] = v
				end
			end
		end
		return zoneDataByName[name]
	end

	function CustomZone:getByName(name)
		local obj = {}
		obj.name = name
		
		local zd = findZoneData(name)
"""

INJECTIONS: tuple[Injection, ...] = (
    Injection.literal(
        "Makes use of Mission scripting tools (Mist): "
        "<https://github.com/mrSkortch/MissionScriptingTools>\n",
        "This DCS Retribution build runs on MOOSE and Retribution's "
        "retribution_utils.lua instead of\n"
        "Mission scripting tools (Mist), which the upstream script uses.\n",
    ),
    # Vectors, distances and coordinate formatting
    Injection.literal("mist.vec.mag(", "UTILS.VecNorm("),
    Injection.literal("mist.utils.get2DDist(", "RetUtils.get2DDist("),
    Injection.literal("mist.utils.get3DDist(", "UTILS.VecDist3D("),
    Injection.literal("mist.pointInPolygon(", "UTILS.IsPointInPolygon("),
    Injection.literal("mist.tostringLL(", "UTILS.tostringLL("),
    Injection.literal("mist.tostringMGRS(", "UTILS.tostringMGRS("),
    # Random points
    Injection.literal("mist.getRandPointInCircle(", "RetUtils.getRandPointInCircle("),
    Injection.regex(
        r"\bmist\.getRandomPointInZone\((\w+)\)",
        r"ZONE:FindByName(\1):GetRandomVec2()",
    ),
    # Spawning. RetUtils always respawns with the original route, which is what the
    # second argument of the MIST function asks for.
    Injection.literal("mist.teleportToPoint(", "RetUtils.teleportGroup("),
    Injection.regex(
        r"\bmist\.respawnGroup\(([\w.]+), ?true\)", r"RetUtils.respawnGroup(\1)"
    ),
    # Searching the mission's groups for client slots
    Injection.literal(
        "pairs(mist.DBs.groupsByName)", "pairs(_DATABASE.Templates.Groups)"
    ),
    Injection.literal(
        "if v.units[1].skill == 'Client' then",
        "if v.Template.units[1] and v.Template.units[1].skill == 'Client' then",
    ),
    Injection.regex(r"\bv\.units\[1\]\.point\.([xy])\b", r"v.Template.units[1].\1"),
    Injection.literal(
        "if v.coalition=='blue' then", "if v.CoalitionID == coalition.side.BLUE then"
    ),
    Injection.literal(
        "elseif v.coalition=='red' then",
        "elseif v.CoalitionID == coalition.side.RED then",
    ),
    # These mission classes would replace the MOOSE classes of the same name
    Injection.regex(r"\bSEAD(?= = Mission:new\(\)|[.:]\w+\()", "PretenseSEAD"),
    Injection.regex(r"\bCSAR(?= = Mission:new\(\)|[.:]\w+\()", "PretenseCSAR"),
    Injection.literal(ZONE_LOOKUP, INDEXED_ZONE_LOOKUP),
)


def inject_moose_support(source: str) -> str:
    """Returns the Pretense script with every injection applied."""
    for injection in INJECTIONS:
        source = injection.apply(source)

    leftovers = [match.group().strip() for match in MIST_REFERENCE.finditer(source)]
    if leftovers:
        raise PretenseInjectionError(
            "The Pretense script uses MIST in ways the injector doesn't handle: "
            + "; ".join(leftovers[:5])
        )
    return source


def write_injected_script(plugin_dir: Path) -> str:
    """Writes the adapted script next to the original and returns its file name."""
    source = (plugin_dir / PRETENSE_SCRIPT).read_text(encoding="utf-8")
    (plugin_dir / INJECTED_PRETENSE_SCRIPT).write_text(
        inject_moose_support(source), encoding="utf-8", newline="\n"
    )
    return INJECTED_PRETENSE_SCRIPT
