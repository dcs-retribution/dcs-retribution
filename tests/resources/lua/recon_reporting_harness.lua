-- Stub-DCS harness for resources/plugins/base/recon_reporting.lua (tk dr-vcrn).
--
-- Loads the runtime script against a minimal fake mission environment, drives
-- detection polls, menu submission, occupancy loss/rejoin, and finalize, then
-- prints ONE JSON document of everything observed. The payload is serialized
-- with the same bundled json.lua the production state writer uses, so the test
-- also proves the wire shape the Python debrief parser reads.
--
-- Usage: lua recon_reporting_harness.lua <recon_reporting.lua> <json.lua>
--
-- Scenario: one flight (Recon 1, one client slot + one AI wingman), three
-- enemy sites:
--   A: visual rule (player near, terrain LOS flag on)
--   B: SAM radar rule (getRadar tracked object is the flight member)
--   C: AI wingman detection rule (getDetectedTargets, type flag false)
--
-- Phase sequence:
--   1. Player near + visible, radar not tracking, AI targets empty.
--      Expect: site A contact offered, submit it. Site A never re-offered.
--   2. Player far, visual impossible, radar B tracks the player, AI sees a
--      site C unit with type=false. Expect: sites B and C offered; submit C.
--      Site B stays offered. Snapshot of C carries "unknown" type.
--   3. Player leaves. Expect: menu removed, on_flight_abandoned fired.
--   4. Player rejoins. Expect: menus rebuilt, site B offered, A and C not,
--      on_flight_resumed fired.
--   5. Launcher of site A dies (dead_events), mission_ended, final poll.
--      Expect: finalize snapshot marks launcher dead, targeted sortie record
--      for the flight's site-A target with metadata position and end state.

local script_path = arg[1] or error("usage: harness.lua <recon_reporting.lua> <json.lua>")
local json_path = arg[2] or error("usage: harness.lua <recon_reporting.lua> <json.lua>")

-- Bundled JSON library, loaded the same way the mission environment provides it.
dofile(json_path)
if type(json) ~= "table" then
    error("json.lua did not initialize its global module table")
end

-- Knobs the harness flips between phases.
STUB_VISIBLE = true
STUB_TIME = 100
STUB_RADAR_TRACKS = false
STUB_AI_TARGETS = {}

-- Mission environment globals the runtime reads additively.
dead_events = {}
crash_events = {}
unit_lost_events = {}
kill_events = {}
mission_ended = false
dirty_state = false

local SITE_A = "11111111-1111-1111-1111-111111111111"
local SITE_B = "22222222-2222-2222-2222-222222222222"
local SITE_C = "33333333-3333-3333-3333-333333333333"
local SITE_D = "44444444-4444-4444-4444-444444444444"
local SITE_E = "55555555-5555-5555-5555-555555555555"
local SITE_F = "66666666-6666-6666-6666-666666666666"

-- Stub DCS world ------------------------------------------------------------

local function make_unit(name, opts)
    opts = opts or {}
    local unit = {
        _name = name,
        _point = opts.point or { x = 1000, y = 5, z = 2000 },
        _life = opts.life or 100,
        _life0 = opts.life0 or 100,
        _player = nil,
        _in_air = false,
    }
    function unit:isExist()
        return self._exists ~= false
    end
    function unit:getPoint()
        return self._point
    end
    function unit:getLife()
        return self._life
    end
    function unit:getLife0()
        return self._life0
    end
    function unit:getPlayerName()
        return self._player
    end
    function unit:getName()
        return self._name
    end
    function unit:inAir()
        return self._in_air
    end
    return unit
end

local player_unit = make_unit("Recon 1-1", {
    point = { x = 1100, y = 100, z = 2100 },
})
local ai_unit = make_unit("Recon 1-2", { point = { x = 1200, y = 100, z = 2200 } })
function ai_unit:getController()
    return {
        getDetectedTargets = function(_, ...)
            return STUB_AI_TARGETS
        end,
    }
end

local radar_a_unit = make_unit("SAM radar A", { life = 100 })
function radar_a_unit:getRadar()
    return false, nil
end

local radar_b_unit = make_unit("SAM radar B", { life = 100, point = { x = 9000, y = 5, z = 8000 } })
function radar_b_unit:getRadar()
    if STUB_RADAR_TRACKS then
        return true, player_unit
    end
    return false, nil
end

local launcher_unit = make_unit("SAM launcher A", { life = 40 })
local site_c_unit = make_unit("AAA C", {
    life = 90,
    point = { x = 50000, y = 100, z = 60000 }
})
local site_c_sibling = make_unit("AAA C unseen sibling", {
    life = 80,
    point = { x = 51000, y = 100, z = 60000 }
})
local parked_ai = make_unit("Target AI parked")
local occupied_parked = make_unit("Target human parked")
local ground_lost_ai = make_unit("Target AI lost")
local flown_landed_ai = make_unit("Target AI flown")
local flown_lost_human = make_unit("Target human flown lost")
local airstart_ai = make_unit("Target AI airstart", { point = { x = 10000, y = 1000, z = 10000 } })
local airstart_human = make_unit("Target human airstart")
local ai_only_air = make_unit("Target AI only air")
local ai_only_parked = make_unit("Target AI only parked")
airstart_ai._in_air = true
ai_only_air._in_air = true

local stub_units = {
    ["Recon 1-1"] = player_unit,
    ["Recon 1-2"] = ai_unit,
    ["SAM radar A"] = radar_a_unit,
    ["SAM radar B"] = radar_b_unit,
    ["SAM launcher A"] = launcher_unit,
    ["AAA C"] = site_c_unit,
    ["AAA C unseen sibling"] = site_c_sibling,
    ["Target AI parked"] = parked_ai,
    ["Target human parked"] = occupied_parked,
    ["Target AI lost"] = ground_lost_ai,
    ["Target AI flown"] = flown_landed_ai,
    ["Target human flown lost"] = flown_lost_human,
    ["Target AI airstart"] = airstart_ai,
    ["Target human airstart"] = airstart_human,
    ["Target AI only air"] = ai_only_air,
    ["Target AI only parked"] = ai_only_parked,
}

Unit = {
    getByName = function(name)
        return stub_units[name]
    end,
}

local world_handler
world = {
    event = { S_EVENT_TAKEOFF = 3 },
    addEventHandler = function(handler)
        world_handler = handler
    end,
}

Controller = {
    Detection = { VISUAL = 1, OPTIC = 2, RADAR = 3, IRST = 4, RWR = 5, DATALINK = 6 },
}

land = {
    isVisible = function(_, _)
        return STUB_VISIBLE
    end,
}

timer = {
    getTime = function()
        return STUB_TIME
    end,
}

-- Menu and mist captures ------------------------------------------------------

local menus = { roots = {}, commands = {}, removals = {} }
missionCommands = {
    addSubMenuForGroup = function(group_id, label, _path)
        local token = "root-" .. tostring(group_id)
        menus.roots[token] = { group = group_id, label = label }
        return token
    end,
    addCommandForGroup = function(group_id, label, _path, fn)
        local token = "cmd-" .. tostring(group_id) .. "-" .. label
        menus.commands[token] = { group = group_id, label = label, fn = fn }
        return token
    end,
    removeItemForGroup = function(group_id, path)
        menus.removals[#menus.removals + 1] = path
        menus.commands[path] = nil
        menus.roots[path] = nil
        -- DCS removes the commands nested under a removed submenu as well.
        for token, command in pairs(menus.commands) do
            if command.group == group_id then
                menus.commands[token] = nil
            end
        end
    end,
}

local scheduled = {}
local messages = {}
mist = {
    Logger = {
        new = function()
            return { info = function() end, warn = function() end }
        end,
    },
    scheduleFunction = function(fn, args, time)
        scheduled[#scheduled + 1] = { fn = fn, args = args, time = time }
    end,
    message = {
        add = function(msg)
            messages[#messages + 1] = msg
        end,
    },
}

-- Generation metadata (same shape the LuaData serializer emits). Every site
-- unit appears under exactly one site: the exact-name mapping must never
-- assign one unit to two sites.
dcsRetribution = {
    ReconReporting = {
        Sites = {
            {
                uuid = SITE_A,
                x = "1000",
                z = "2000",
                units = {
                    { name = "SAM radar A", id = "101", type = "SA-10", sam = "true" },
                    { name = "SAM launcher A", id = "102", type = "SA-10 TEL", sam = "false" },
                },
            },
            {
                uuid = SITE_B,
                x = "9000",
                z = "8000",
                units = {
                    { name = "SAM radar B", id = "103", type = "SA-8", sam = "true" },
                },
            },
            {
                uuid = SITE_C,
                x = "50000",
                z = "60000",
                units = {
                    { name = "AAA C", id = "104", type = "ZSU-23-4", sam = "true" },
                    { name = "AAA C unseen sibling", id = "105", type = "ZSU-23-4", sam = "false" },
                },
            },
        },
        Flights = {
            {
                groupId = "42",
                name = "Recon 1",
                target = SITE_A,
                units = {
                    { name = "Recon 1-1", client = "true" },
                    { name = "Recon 1-2", client = "false" },
                },
            },
        },
        TargetedFlights = {
            { groupId = "50", name = "Parked AI", target = SITE_D,
                units = { { name = "Target AI parked", client = "false" } } },
            { groupId = "51", name = "Parked occupied", target = SITE_E,
                units = { { name = "Target human parked", client = "true" } } },
            { groupId = "55", name = "Human parked only", target = SITE_F,
                units = { { name = "Target human parked", client = "true" } } },
            { groupId = "52", name = "Ground lost", target = SITE_F,
                units = { { name = "Target AI lost", client = "false" } } },
            { groupId = "53", name = "Flown landed", target = SITE_D,
                units = { { name = "Target AI flown", client = "false" },
                    { name = "Target human flown lost", client = "true" } } },
            { groupId = "54", name = "Airstart", target = SITE_E,
                units = { { name = "Target AI airstart", client = "false" },
                    { name = "Target human airstart", client = "true" } } },
            { groupId = "56", name = "AI only air", target = SITE_D,
                units = { { name = "Target AI only air", client = "false" } } },
            { groupId = "57", name = "AI only parked", target = SITE_E,
                units = { { name = "Target AI only parked", client = "false" } } },
        },
    },
}

-- Callback log ----------------------------------------------------------------

local callbacks = {}
recon_reporting_register = {
    on_report_submitted = function(group_id, _flight_name, site_uuid, observed, identified)
        callbacks[#callbacks + 1] = {
            event = "report", group = group_id, site = site_uuid,
            observed = observed, identified = identified,
        }
    end,
    on_flight_abandoned = function(group_id, _flight_name)
        callbacks[#callbacks + 1] = { event = "abandoned", group = group_id }
    end,
    on_flight_resumed = function(group_id, _flight_name)
        callbacks[#callbacks + 1] = { event = "resumed", group = group_id }
    end,
}

-- Load the runtime script ------------------------------------------------------

dofile(script_path)

if type(recon_reporting) ~= "table" then
    error("recon_reporting global missing after loading the runtime script")
end
recon_reporting.register_callbacks(recon_reporting_register)

-- Helpers ----------------------------------------------------------------------

local function command_labels()
    local labels = {}
    for _, cmd in pairs(menus.commands) do
        labels[#labels + 1] = cmd.label
    end
    table.sort(labels)
    return labels
end

local function submit(label_substring)
    for _, cmd in pairs(menus.commands) do
        if string.find(cmd.label, label_substring, 1, true) then
            cmd.fn()
            return cmd.label
        end
    end
    return nil
end

local function root_removed(group_id)
    for _, path in ipairs(menus.removals) do
        if path == "root-" .. tostring(group_id) then
            return true
        end
    end
    return false
end

-- Phase 1: visual rule, submit site A ------------------------------------------

world_handler:onEvent({ id = world.event.S_EVENT_TAKEOFF, initiator = player_unit })
STUB_VISIBLE = true
player_unit._player = "Wing Cmdr"
player_unit._in_air = true
player_unit._point = { x = 1100, y = 100, z = 2100 }
STUB_RADAR_TRACKS = false
STUB_AI_TARGETS = {}

recon_reporting.poll()

local phase1 = {
    labels = command_labels(),
    scheduled = #scheduled,
}
assert(phase1.labels[1] ~= nil, "expected a Report contact entry after visual detection")
assert(string.find(phase1.labels[1], "SA-10", 1, true) ~= nil,
    "visual identification should reveal its identified types, got: " .. tostring(phase1.labels[1]))
assert(string.find(phase1.labels[1], "SA-10 TEL", 1, true) ~= nil,
    "visual identification should collect all visible unit types, got: " .. tostring(phase1.labels[1]))
assert(string.find(phase1.labels[1], "unknown", 1, true) == nil,
    "visually identified site should not label its units unknown")
-- One observed site unit disappears after contact but before submission. Its
-- identity must remain in the report without invented liveness or health.
launcher_unit._exists = false
phase1.submitted_label = submit("SA-10")
assert(phase1.submitted_label ~= nil, "visual site submit failed")
local report_callback = callbacks[2]
assert(report_callback.observed["SAM radar A"] == true)
assert(report_callback.observed["SAM launcher A"] == true)
-- Later phases exercise periodic and mission-end live sampling independently.
launcher_unit._exists = true
assert(report_callback.identified["SAM radar A"] == true)
assert(report_callback.identified["SAM launcher A"] == true)
assert(report_callback.observed["SAM radar B"] == nil, "unseen sibling/site leaked to report")
assert(#messages == 1, "expected one acknowledgment message")
assert(dirty_state == true, "submission must dirty the state")
phase1.export = recon_reporting.export()
local submitted_units = phase1.export.reports[1].units
local disappeared_launcher
for _, unit in pairs(submitted_units) do
    if unit.name == "SAM launcher A" then disappeared_launcher = unit end
end
assert(disappeared_launcher ~= nil, "disappeared spotted unit identity was dropped")
assert(disappeared_launcher.alive == nil and disappeared_launcher.health == nil,
    "disappeared unit must not gain fabricated liveness or health")

-- Site A must not be re-offered after submission.
recon_reporting.poll()
phase1.labels_after_resubmit_poll = command_labels()

-- Phase 2: SAM radar rule and AI rule; visual impossible ------------------------

STUB_VISIBLE = false
player_unit._point = { x = 110000, y = 100, z = 210000 }
STUB_RADAR_TRACKS = true
STUB_AI_TARGETS = {
    {
        object = site_c_unit,
        visible = true,
        type = false,
        distance = 5000,
    },
}

recon_reporting.poll()

local phase2 = { labels = command_labels() }
assert(#phase2.labels == 2, "expected radar (site B) and AI (site C) contacts, got: "
    .. table.concat(phase2.labels, " | "))

-- Site B by radar remains unsubmitted for the rejoin check; rule 2 identifies it.
-- Site C by AI with type flag false: label must say unknown.
local site_c_label = nil
for _, label in ipairs(phase2.labels) do
    if string.find(label, "unknown", 1, true) then
        site_c_label = label
    end
end
assert(site_c_label ~= nil, "AI-detected site should carry an unknown-count label; got: "
    .. table.concat(phase2.labels, " | "))
phase2.submitted_c = submit("unknown")
local site_c_callback = callbacks[#callbacks]
assert(site_c_callback.observed["AAA C"] == true)
assert(site_c_callback.identified["AAA C"] == false)
assert(site_c_callback.observed["AAA C unseen sibling"] == nil,
    "unseen site sibling leaked through report callback")
phase2.export = recon_reporting.export()

-- Phase 3: player leaves ---------------------------------------------------------

player_unit._player = nil
recon_reporting.poll()
local phase3 = {
    labels = command_labels(),
    root_removed = root_removed(42),
}

-- Phase 4: player rejoins ----------------------------------------------------------

player_unit._player = "Wing Cmdr"
occupied_parked._player = "Parked Pilot"
airstart_human._player = "Airstart Pilot"
flown_lost_human._player = "Flown Pilot"
world_handler:onEvent({ id = world.event.S_EVENT_TAKEOFF, initiator = flown_landed_ai })
dead_events[#dead_events + 1] = "Target AI lost"
dead_events[#dead_events + 1] = "Target human flown lost"
recon_reporting.poll()
local phase4 = { labels = command_labels() }
-- Site B was never submitted, so it must be offered again; A and C must not.
assert(#phase4.labels == 1, "rejoin should re-offer only unsubmitted site B, got: "
    .. table.concat(phase4.labels, " | "))

-- Periodic refresh: change a reported unit's health after submission.
radar_a_unit._life = 25
 dirty_state = false
recon_reporting.poll()
local periodic_export = recon_reporting.export()
assert(dirty_state == true, "changed reported health must dirty the existing writer")
local periodic_report
for _, report in pairs(periodic_export.reports) do
    if report.site == SITE_A then periodic_report = report end
end
local periodic_radar
for _, unit in pairs(periodic_report.units) do
    if unit.name == "SAM radar A" then periodic_radar = unit end
end
assert(periodic_radar.health == 0.25,
    "periodic poll must refresh health for an already reported unit")

-- Phase 5: death evidence + finalize --------------------------------------------------

dead_events[#dead_events + 1] = "SAM launcher A"
mission_ended = true
recon_reporting.poll()

local phase5 = { export = recon_reporting.export() }

-- Emit everything ----------------------------------------------------------------------

local result = {
    phase1 = phase1,
    phase2 = phase2,
    phase3 = phase3,
    phase4 = phase4,
    phase5 = phase5,
    callbacks = callbacks,
}
print(json:encode(result))
