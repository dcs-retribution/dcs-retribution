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
-- Scenario: one flight (Recon 1, two client slots + JOIN metadata), three
-- enemy sites:
--   A: visual rule (player near, terrain LOS flag on)
--   B: SAM radar rule (getRadar tracked object is the flight member)
--   C: AI wingman detection rule (getDetectedTargets, type flag false)
--
-- Phase sequence:
--   0. Occupied on the ramp (grounded), no contacts. Expect: no prompt, no
--      menu, no churn.
--   1. Takeoff near JOIN, site A visible. Expect: contacts alone surface the
--      shared check-in command plus report offers (site A, and site B since
--      the stub LOS flag is global); submit A; A never re-offered; still near
--      JOIN so no departure prompt yet.
--   2. Far from JOIN, radar B tracks, AI sees C (type=false). Expect: the
--      departure prompt fires exactly once (an identical poll adds nothing),
--      sites B and C offered; submit C. Site B stays offered.
--   3. Player leaves. Expect: menu removed, on_flight_abandoned fired, no
--      prompt from an abandoned flight.
--   4. Both client slots occupied (multiplayer). Expect: one shared check-in
--      command for the whole flight, no repeated prompt; invoking it
--      acknowledges both players exactly once; duplicate invocation is a
--      no-op; afterwards only the site B report remains, and unchanged polls
--      never remove or rebuild the menu.
--   4b. Two occupied clients 5 km and 14 km from JOIN (Recon 2), stationary:
--      per-unit closest-approach samples never prompt even with the nearer
--      unit armed; a landed unit's sample clears so a relanded aircraft never
--      inherits an armed minimum.
--   4c. Approaching JOIN within the 5 NM arm distance then departing (Recon 3)
--      prompts exactly once; a flight that takes off 50 km from JOIN and flies
--      away (Recon 4) never arms and is never prompted.
--   4d. Checking in on early contact then departing JOIN (Recon 5) never
--      prompts, and submitting the flight's last report keeps the persistent
--      root in place while the flight stays occupied.
--   4e. Check-in with zero reports (Recon 6) empties the menu but keeps the
--      persistent root without churn.
--   4f. A player leaves while the aircraft stays airborne (Recon 2): the
--      AI-flown vacated slot loses its sample and never prompts, however far
--      it flies from JOIN, while the still-occupied flight stays sampled.
--   4g. Every slot vacated for one poll (Recon 2) abandons the flight and
--      resets the JOIN minima; reoccupying the slot samples fresh (no stale
--      prompt), and a genuine armed departure afterwards prompts exactly once.
--   5. Launcher of site A dies (dead_events), mission_ended, final poll.
--      Expect: finalize snapshot marks launcher dead, reports persist for
--      submitted sites only (A and C; B and the targeted flights have none),
--      targeted sortie record for the flight's site-A target with metadata
--      position and end state.
--   6. Advancing the simulated clock runs the poll through the mist scheduling
--      path: the registered task carries a repeat interval and fires once per
--      interval (three intervals -> three polls) while rescheduling itself.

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

-- AI wingman: non-client slot so the AI-detection rule still applies while the
-- two client slots exercise the multiplayer check-in path.
local ai_wing_unit = make_unit("Recon 1-3", { point = { x = 1300, y = 100, z = 2300 } })
function ai_wing_unit:getController()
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

-- Additional reporting flights for the JOIN-departure phases. Every client
-- position stays more than 10 NM from every site unless a phase deliberately
-- wants a visual contact, so stray stub flags cannot create contacts.
local recon2_unit_1 = make_unit("Recon 2-1", { point = { x = 196000, y = 100, z = 200000 } })
local recon2_unit_2 = make_unit("Recon 2-2", { point = { x = 200000, y = 100, z = 200000 } })
local recon3_unit = make_unit("Recon 3-1", { point = { x = 178000, y = 100, z = 200000 } })
local recon4_unit = make_unit("Recon 4-1", { point = { x = 200000, y = 100, z = 0 } })
local recon5_unit = make_unit("Recon 5-1", { point = { x = -14000, y = 100, z = 2000 } })
local recon6_unit = make_unit("Recon 6-1", { point = { x = 258000, y = 100, z = 0 } })

local stub_units = {
    ["Recon 1-1"] = player_unit,
    ["Recon 1-2"] = ai_unit,
    ["Recon 1-3"] = ai_wing_unit,
    ["Recon 2-1"] = recon2_unit_1,
    ["Recon 2-2"] = recon2_unit_2,
    ["Recon 3-1"] = recon3_unit,
    ["Recon 4-1"] = recon4_unit,
    ["Recon 5-1"] = recon5_unit,
    ["Recon 6-1"] = recon6_unit,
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

-- Command tokens are unique per registration so duplicate registrations of the
-- same label become countable instead of silently overwriting each other.
local menus = { roots = {}, commands = {}, removals = {}, command_count = 0 }
missionCommands = {
    addSubMenuForGroup = function(group_id, label, _path)
        local token = "root-" .. tostring(group_id)
        menus.roots[token] = { group = group_id, label = label }
        return token
    end,
    addCommandForGroup = function(group_id, label, _path, fn)
        menus.command_count = menus.command_count + 1
        local token = "cmd-" .. tostring(group_id) .. "-" .. label
            .. "-" .. tostring(menus.command_count)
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
    scheduleFunction = function(fn, args, time, rep)
        scheduled[#scheduled + 1] = { fn = fn, args = args, time = time, rep = rep }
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
                joinX = "1000",
                joinZ = "2000",
                units = {
                    { name = "Recon 1-1", client = "true" },
                    { name = "Recon 1-2", client = "true" },
                    { name = "Recon 1-3", client = "false" },
                },
            },
            {
                groupId = "60",
                name = "Recon 2",
                joinX = "186000",
                joinZ = "200000",
                units = {
                    { name = "Recon 2-1", client = "true" },
                    { name = "Recon 2-2", client = "true" },
                },
            },
            {
                groupId = "61",
                name = "Recon 3",
                joinX = "186000",
                joinZ = "200000",
                units = { { name = "Recon 3-1", client = "true" } },
            },
            {
                groupId = "62",
                name = "Recon 4",
                joinX = "150000",
                joinZ = "0",
                units = { { name = "Recon 4-1", client = "true" } },
            },
            {
                groupId = "63",
                name = "Recon 5",
                joinX = "-15000",
                joinZ = "2000",
                units = { { name = "Recon 5-1", client = "true" } },
            },
            {
                groupId = "64",
                name = "Recon 6",
                joinX = "250000",
                joinZ = "0",
                units = { { name = "Recon 6-1", client = "true" } },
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

-- Counts every executed poll tick, so the scheduling-path phase can prove the
-- registered task repeats without re-deriving it from the task table.
local poll_count = 0
recon_reporting.register_callbacks({
    on_poll = function()
        poll_count = poll_count + 1
    end,
})

-- Helpers ----------------------------------------------------------------------

local function command_labels()
    local labels = {}
    for _, cmd in pairs(menus.commands) do
        labels[#labels + 1] = cmd.label
    end
    table.sort(labels)
    return labels
end

local function command_tokens_for(group_id, label_substring)
    local tokens = {}
    for token, cmd in pairs(menus.commands) do
        if cmd.group == group_id
            and string.find(cmd.label, label_substring, 1, true) then
            tokens[#tokens + 1] = token
        end
    end
    return tokens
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

local function root_present(group_id)
    return menus.roots["root-" .. tostring(group_id)] ~= nil
end

local function prompt_message_count()
    local count = 0
    for _, msg in ipairs(messages) do
        if string.find(msg.text, "Check in with Overlord", 1, true) then
            count = count + 1
        end
    end
    return count
end

local function command_labels_for(group_id)
    local labels = {}
    for _, cmd in pairs(menus.commands) do
        if cmd.group == group_id then
            labels[#labels + 1] = cmd.label
        end
    end
    table.sort(labels)
    return labels
end

local function invoke_checkin(group_id)
    for _, cmd in pairs(menus.commands) do
        if cmd.group == group_id and cmd.label == "Check in with Overlord" then
            cmd.fn()
            return true
        end
    end
    return nil
end

local function submit_for(group_id, label_substring)
    for _, cmd in pairs(menus.commands) do
        if cmd.group == group_id
            and string.find(cmd.label, label_substring, 1, true) then
            cmd.fn()
            return cmd.label
        end
    end
    return nil
end

-- Lua 5.1 (DCS / LuaJIT) provides global `unpack`; 5.2+ moved it to
-- table.unpack.
local unpack_args = table.unpack or unpack

-- Advance the simulated clock, running every scheduled callback that comes
-- due, honoring the mist repeat contract: a task registered with a repeat
-- interval reschedules itself after each run; one without is removed after
-- firing once.
local function advance_clock(seconds)
    local horizon = STUB_TIME + seconds
    while true do
        local due_index
        for index, task in ipairs(scheduled) do
            if task.time <= horizon then
                due_index = index
                break
            end
        end
        if due_index == nil then
            break
        end
        local task = table.remove(scheduled, due_index)
        STUB_TIME = task.time
        task.fn(unpack_args(task.args or {}))
        if task.rep ~= nil and task.rep > 0 then
            scheduled[#scheduled + 1] = {
                fn = task.fn,
                args = task.args,
                time = task.time + task.rep,
                rep = task.rep,
            }
        end
    end
    STUB_TIME = horizon
end

-- Phase 0: occupied on the ramp, grounded, no contacts ---------------------------

STUB_VISIBLE = false
player_unit._player = "Wing Cmdr"
recon_reporting.poll()

local phase0 = {
    messages = #messages,
    labels = command_labels(),
    removals = #menus.removals,
}
assert(phase0.messages == 0, "grounded flight must not be prompted yet")
assert(#phase0.labels == 0, "no menu entries while grounded without contacts, got: "
    .. table.concat(phase0.labels, " | "))
assert(phase0.removals == 0, "empty menu build must not churn the F10 tree")

-- Phase 1: visual rule, submit site A ------------------------------------------

world_handler:onEvent({ id = world.event.S_EVENT_TAKEOFF, initiator = player_unit })
STUB_VISIBLE = true
player_unit._in_air = true
player_unit._point = { x = 1100, y = 100, z = 2100 }
STUB_RADAR_TRACKS = false
STUB_AI_TARGETS = {}

recon_reporting.poll()

local phase1 = {
    labels = command_labels(),
    scheduled = #scheduled,
    messages = #messages,
    removals = #menus.removals,
    checkin_commands = #command_tokens_for(42, "Check in with Overlord"),
}
assert(#phase1.labels == 3, "expected shared check-in plus reports for sites A and B, got: "
    .. table.concat(phase1.labels, " | "))
-- The stub's terrain LOS flag is global, so site B (~9.9 km, within the 10 NM
-- visual range) is also visually detected here; site A still sorts first.
assert(phase1.labels[1] == "Check in with Overlord",
    "contacts alone should surface the shared check-in command, got: "
    .. tostring(phase1.labels[1]))
assert(string.find(phase1.labels[2], "SA-10", 1, true) ~= nil,
    "visual identification should reveal its identified types, got: " .. tostring(phase1.labels[2]))
assert(string.find(phase1.labels[2], "SA-10 TEL", 1, true) ~= nil,
    "visual identification should collect all visible unit types, got: " .. tostring(phase1.labels[2]))
assert(string.find(phase1.labels[2], "unknown", 1, true) == nil,
    "visually identified site should not label its units unknown")
assert(#command_tokens_for(42, "Check in with Overlord") == 1,
    "exactly one check-in command may exist for the flight")
assert(phase1.messages == 0, "still at the closest JOIN approach: no prompt yet, got: "
    .. tostring(phase1.messages))
assert(phase1.removals == 0, "first menu build must not record a removal")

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

-- Site A must not be re-offered after submission; the check-in command and the
-- never-submitted site B report stay.
phase1.removals_after_submit = #menus.removals
recon_reporting.poll()
phase1.labels_after_resubmit_poll = command_labels()
phase1.removals_after_resubmit_poll = #menus.removals
assert(#phase1.labels_after_resubmit_poll == 2,
    "after submission the check-in command and site B report should remain, got: "
    .. table.concat(phase1.labels_after_resubmit_poll, " | "))
assert(phase1.labels_after_resubmit_poll[1] == "Check in with Overlord",
    "the shared check-in command must survive site A submission, got: "
    .. tostring(phase1.labels_after_resubmit_poll[1]))
assert(string.find(phase1.labels_after_resubmit_poll[2], "SA-8", 1, true) ~= nil,
    "site B must remain reportable after submitting site A, got: "
    .. tostring(phase1.labels_after_resubmit_poll[2]))
assert(phase1.removals_after_resubmit_poll == phase1.removals_after_submit,
    "unchanged poll must not rebuild the flight menu")

-- Phase 2: departure prompt, SAM radar rule and AI rule --------------------------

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
phase2.checkin_commands = #command_tokens_for(42, "Check in with Overlord")
assert(#messages == 2, "departure from JOIN must prompt exactly once so far, got: "
    .. tostring(#messages))
assert(string.find(messages[2].text, "Check in with Overlord", 1, true) ~= nil,
    "prompt should point at the check-in command, got: " .. tostring(messages[2].text))
assert(messages[2].msgFor.units[1] == "Recon 1-1",
    "prompt must target the flight's occupied player units")

-- An identical poll must not prompt again and must not churn the menu.
phase2.removals_after_prompt = #menus.removals
recon_reporting.poll()
phase2.labels_after_repoll = command_labels()
phase2.messages_after_repoll = #messages
phase2.removals_after_repoll = #menus.removals
assert(phase2.messages_after_repoll == 2, "departure prompt must fire once per flight")
assert(table.concat(phase2.labels_after_repoll, "|") == table.concat(phase2.labels, "|"),
    "unchanged poll must keep the same menu entries")
assert(phase2.removals_after_repoll == phase2.removals_after_prompt,
    "unchanged poll must not rebuild the flight menu")

assert(#phase2.labels == 3, "expected check-in, radar (site B) and AI (site C) contacts, got: "
    .. table.concat(phase2.labels, " | "))
assert(#command_tokens_for(42, "Check in with Overlord") == 1,
    "prompt must not duplicate the shared check-in command")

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

local messages_before_abandon = #messages
player_unit._player = nil
recon_reporting.poll()
local phase3 = {
    labels = command_labels(),
    root_removed = root_removed(42),
    messages = #messages,
}
assert(phase3.messages == messages_before_abandon,
    "abandoned flight must not prompt")

-- Phase 4: both players rejoin; shared check-in ack -------------------------------

player_unit._player = "Wing Cmdr"
ai_unit._player = "Wingman"
ai_unit._in_air = true
occupied_parked._player = "Parked Pilot"
airstart_human._player = "Airstart Pilot"
flown_lost_human._player = "Flown Pilot"
world_handler:onEvent({ id = world.event.S_EVENT_TAKEOFF, initiator = flown_landed_ai })
dead_events[#dead_events + 1] = "Target AI lost"
dead_events[#dead_events + 1] = "Target human flown lost"
local messages_before_rejoin = #messages
recon_reporting.poll()
local phase4 = { labels = command_labels() }
phase4.checkin_commands = #command_tokens_for(42, "Check in with Overlord")
-- Site B was never submitted, so it is offered again; A and C must not. The
-- departure prompt already fired in phase 2, so rejoining must not repeat it.
assert(#phase4.labels == 2, "rejoin should offer the shared check-in plus site B, got: "
    .. table.concat(phase4.labels, " | "))
assert(phase4.labels[1] == "Check in with Overlord",
    "the shared check-in command must return on rejoin, got: "
    .. tostring(phase4.labels[1]))
assert(string.find(phase4.labels[2], "SA-8", 1, true) ~= nil,
    "rejoin should re-offer only unsubmitted site B, got: "
    .. table.concat(phase4.labels, " | "))
phase4.messages_before_checkin = #messages
assert(phase4.messages_before_checkin == messages_before_rejoin,
    "rejoin must not repeat the departure prompt")
assert(#command_tokens_for(42, "Check in with Overlord") == 1,
    "both occupied players must share exactly one check-in command")

-- Check in via the registered F10 command: one ack reaching every occupied
-- player of the flight.
local checkin_handler
for _, cmd in pairs(menus.commands) do
    if cmd.group == 42 and cmd.label == "Check in with Overlord" then
        checkin_handler = cmd.fn
    end
end
assert(checkin_handler ~= nil, "check-in command missing at rejoin")
checkin_handler()
phase4.ack_text = messages[#messages] and messages[#messages].text or nil
phase4.messages_after_checkin = #messages
assert(phase4.messages_after_checkin == phase4.messages_before_checkin + 1,
    "check-in must acknowledge exactly once, got: "
    .. tostring(phase4.messages_after_checkin))
assert(string.find(phase4.ack_text, "checked in", 1, true) ~= nil,
    "check-in ack text, got: " .. tostring(phase4.ack_text))
local ack_units = {}
for _, unit_name in pairs(messages[#messages].msgFor.units) do
    ack_units[unit_name] = true
end
phase4.ack_units = { "Recon 1-1", "Recon 1-2" }
for _, unit_name in ipairs({ "Recon 1-1", "Recon 1-2" }) do
    assert(ack_units[unit_name], "check-in ack must reach occupied player " .. unit_name)
end

-- Duplicate invocation (stale menu entry, double click) must be a no-op.
checkin_handler()
phase4.messages_after_duplicate = #messages
assert(phase4.messages_after_duplicate == phase4.messages_after_checkin,
    "duplicate check-in must not re-acknowledge")

-- After check-in the command disappears; the site B report stays.
phase4.labels_after_checkin = command_labels()
phase4.removals_after_checkin = #menus.removals
assert(#phase4.labels_after_checkin == 1
    and string.find(phase4.labels_after_checkin[1], "Report contact", 1, true) ~= nil,
    "after check-in only the site B report should remain, got: "
    .. table.concat(phase4.labels_after_checkin, " | "))

-- Unchanged poll: no menu churn.
recon_reporting.poll()
phase4.labels_after_unchanged_poll = command_labels()
phase4.removals_after_unchanged_poll = #menus.removals
assert(table.concat(phase4.labels_after_unchanged_poll, "|")
    == table.concat(phase4.labels_after_checkin, "|"),
    "unchanged poll must keep the menu stable")
assert(phase4.removals_after_unchanged_poll == phase4.removals_after_checkin,
    "unchanged poll must not rebuild the flight menu")

-- Periodic refresh: change a reported unit's health after submission.
radar_a_unit._life = 25
dirty_state = false
recon_reporting.poll()
local periodic_export = recon_reporting.export()
assert(dirty_state == true, "changed reported health must dirty the existing writer")
assert(#menus.removals == phase4.removals_after_unchanged_poll,
    "health-only change must not rebuild the flight menu")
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

-- Phase 4b: per-unit JOIN departure samples (Recon 2) -----------------------------
--
-- Two occupied clients hold 5 km and 14 km from JOIN, so the nearer client
-- sits inside the arm distance. Each unit records its own closest approach, so
-- the farther client can never exceed the nearer client's minimum plus the
-- departure radius and stationary flights never prompt. Landing clears a
-- unit's sample: a relanded aircraft starts fresh instead of inheriting an
-- armed minimum.

local messages_before_4b = #messages
recon2_unit_1._player = "Lead Two"
recon2_unit_2._player = "Two Two"
recon2_unit_1._point = { x = 191000, y = 100, z = 200000 } -- 5 km: inside the arm distance
recon2_unit_1._in_air = true
recon2_unit_2._in_air = true
recon_reporting.poll() -- first airborne poll records each unit's own minimum
recon_reporting.poll()
recon_reporting.poll()

local phase4b = {
    stationary_messages = #messages - messages_before_4b,
    root_present = root_present(60),
    labels = command_labels_for(60),
}
assert(phase4b.stationary_messages == 0,
    "stationary occupied clients at different JOIN distances must never prompt, got: "
        .. tostring(phase4b.stationary_messages))
assert(#phase4b.labels == 0, "a flight without contacts or prompt has no menu")
assert(not phase4b.root_present, "no menu exists before contacts or the prompt")

recon2_unit_1._point = { x = 191000, y = 100, z = 200000 } -- 5 km: armed
recon_reporting.poll()
recon2_unit_1._in_air = false
recon_reporting.poll() -- landed: the sample clears
recon2_unit_1._point = { x = 198000, y = 100, z = 200000 } -- 12 km, in air again
recon2_unit_1._in_air = true
recon_reporting.poll() -- fresh minimum: 12 km, outside the arm distance
recon2_unit_1._point = { x = 201000, y = 100, z = 200000 } -- 15 km: past 1 NM growth
recon_reporting.poll()

phase4b.reland_messages = #messages - messages_before_4b
assert(phase4b.reland_messages == 0,
    "a relanded unit must start fresh, not inherit an armed minimum, got: "
        .. tostring(phase4b.reland_messages))

-- Phase 4c: arming (Recon 3) and distant-JOIN non-arming (Recon 4) ------------------
--
-- Recon 3 approaches to 8 km (inside the 5 NM arm distance) and then departs to
-- 12 km: growth from an armed minimum prompts exactly once. Recon 4 takes off
-- 50 km from JOIN and flies away: growth without arming never prompts.

local messages_before_4c = #messages
local prompts_before_4c = prompt_message_count()
recon3_unit._player = "Recon Three"
recon3_unit._in_air = true
recon_reporting.poll() -- armed at 8 km, no growth yet
assert(#messages == messages_before_4c, "approach without growth must not prompt")

recon3_unit._point = { x = 174000, y = 100, z = 200000 } -- 12 km from JOIN
recon_reporting.poll()

local phase4c = {
    armed_prompts = prompt_message_count() - prompts_before_4c,
    armed_messages = #messages - messages_before_4c,
}
assert(phase4c.armed_prompts == 1,
    "armed approach then departure must prompt exactly once, got: "
        .. tostring(phase4c.armed_prompts))

recon_reporting.poll() -- identical poll: the prompt must not repeat
assert(prompt_message_count() - prompts_before_4c == 1,
    "the departure prompt fires once per flight")

local messages_before_recon4 = #messages
recon4_unit._player = "Recon Four"
recon4_unit._in_air = true
recon_reporting.poll() -- 50 km minimum, outside the arm distance
recon4_unit._point = { x = 202000, y = 100, z = 0 } -- 52 km
recon_reporting.poll()
recon4_unit._point = { x = 204000, y = 100, z = 0 } -- 54 km
recon_reporting.poll()

phase4c.distant_messages = #messages - messages_before_recon4
phase4c.distant_root_present = root_present(62)
assert(phase4c.distant_messages == 0,
    "growth past a distant, never-armed JOIN must not prompt, got: "
        .. tostring(phase4c.distant_messages))
assert(not phase4c.distant_root_present, "a never-prompted flight has no menu")

-- Phase 4d: check-in suppresses departure prompting (Recon 5) ----------------------
--
-- Recon 5 sees contacts while still near its JOIN point and checks in through
-- the F10 command. Departing afterwards must not prompt (the check-in command
-- no longer exists), and submitting its only report leaves the persistent root
-- in place while the flight stays occupied.

local prompts_before_4d = prompt_message_count()
STUB_VISIBLE = true
recon5_unit._player = "Recon Five"
recon5_unit._in_air = true
recon_reporting.poll()

local phase4d = {
    root_after_contacts = root_present(63),
    labels = command_labels_for(63),
}
assert(phase4d.root_after_contacts, "contacts must build the Overlord root")
assert(#phase4d.labels == 2, "contacts offer check-in plus the site report, got: "
    .. table.concat(phase4d.labels, " | "))

assert(invoke_checkin(63), "check-in command missing for Recon 5")
phase4d.labels_after_checkin = command_labels_for(63)
phase4d.root_after_checkin = root_present(63)
assert(#phase4d.labels_after_checkin == 1,
    "checked-in flight keeps only its report offers, got: "
        .. table.concat(phase4d.labels_after_checkin, " | "))
assert(phase4d.root_after_checkin, "occupied flight keeps its root after check-in")

STUB_VISIBLE = false
recon5_unit._point = { x = -22000, y = 100, z = 2000 } -- 7 km from JOIN
recon_reporting.poll() -- would prompt a flight that has not checked in
phase4d.prompts_after_departure = prompt_message_count() - prompts_before_4d
assert(phase4d.prompts_after_departure == 0,
    "a checked-in flight must not be prompted to check in again, got: "
        .. tostring(phase4d.prompts_after_departure))

phase4d.submitted_label = submit_for(63, "Report contact")
assert(phase4d.submitted_label ~= nil, "Recon 5 report submit failed")
phase4d.labels_after_submit = command_labels_for(63)
phase4d.root_after_submit = root_present(63)
phase4d.removals_after_submit = #menus.removals
assert(#phase4d.labels_after_submit == 0,
    "submitting the last report empties the menu, got: "
        .. table.concat(phase4d.labels_after_submit, " | "))
assert(phase4d.root_after_submit, "occupied flight keeps its root after its last report")

recon_reporting.poll() -- identical poll: no churn, root stays
phase4d.removals_after_repoll = #menus.removals
phase4d.root_after_repoll = root_present(63)
assert(phase4d.removals_after_repoll == phase4d.removals_after_submit,
    "an occupied flight with no offers must keep its root without churn")
assert(phase4d.root_after_repoll, "root persists across unchanged polls")

-- Phase 4e: check-in with zero reports keeps the persistent root (Recon 6) --------
--
-- Recon 6 has no contacts. Its departure prompt offers only the check-in
-- command; after acknowledgement the menu is empty while the flight stays
-- occupied, and the root must stay in place without churn.

local messages_before_4e = #messages
recon6_unit._player = "Recon Six"
recon6_unit._in_air = true
recon_reporting.poll() -- armed at 8 km, no growth, no contacts, no menu

local phase4e = {
    root_before_prompt = root_present(64),
    approach_messages = #messages - messages_before_4e,
}
assert(phase4e.approach_messages == 0, "approach without growth must not prompt")
assert(not phase4e.root_before_prompt, "no menu exists before the departure prompt")

recon6_unit._point = { x = 262000, y = 100, z = 0 } -- 12 km from JOIN
recon_reporting.poll()
phase4e.root_after_prompt = root_present(64)
assert(phase4e.root_after_prompt, "the departure prompt must build the root")
assert(#command_labels_for(64) == 1, "only the check-in command is offered, got: "
    .. table.concat(command_labels_for(64), " | "))

assert(invoke_checkin(64), "check-in command missing for Recon 6")
phase4e.labels_after_checkin = command_labels_for(64)
phase4e.root_after_checkin = root_present(64)
phase4e.removals_after_checkin = #menus.removals
assert(#phase4e.labels_after_checkin == 0,
    "check-in with zero reports empties the menu, got: "
        .. table.concat(phase4e.labels_after_checkin, " | "))
assert(phase4e.root_after_checkin, "occupied flight keeps its root with no offers")

recon_reporting.poll()
phase4e.removals_after_repoll = #menus.removals
phase4e.root_after_repoll = root_present(64)
assert(phase4e.removals_after_repoll == phase4e.removals_after_checkin,
    "an occupied flight with no offers must keep its root without churn")
assert(phase4e.root_after_repoll, "root persists after check-in with zero reports")

-- Phase 4f: a vacated slot flown by AI never spends the prompt (Recon 2) -----------
--
-- The nearer client re-arms inside the arm distance, then its player leaves
-- while the aircraft stays airborne: the slot is now AI-flown, so the sampler
-- drops its sample and never prompts, no matter how far the AI flies, while
-- the other occupied client keeps its own sample.

local messages_before_4f = #messages
recon2_unit_1._point = { x = 191000, y = 100, z = 200000 } -- 5 km: armed while occupied
recon_reporting.poll()
recon2_unit_1._player = nil -- the player leaves; the vacated slot reverts to AI
recon2_unit_1._point = { x = 219000, y = 100, z = 200000 } -- 33 km, AI-flown, airborne
recon_reporting.poll()
recon2_unit_1._point = { x = 240000, y = 100, z = 200000 } -- 54 km
recon_reporting.poll()

local phase4f = { vacated_messages = #messages - messages_before_4f }
assert(phase4f.vacated_messages == 0,
    "an AI-flown vacated slot departing JOIN must not prompt, got: "
        .. tostring(phase4f.vacated_messages))

-- Phase 4g: abandonment clears JOIN minima; reoccupation starts fresh -------------
--
-- With the nearer client armed again (5 km), all players leave for one poll:
-- the abandonment branch fires and resets the per-unit minima. Reoccupying the
-- slot at 12 km must not prompt off the stale armed minimum, and a genuine
-- armed departure afterwards still prompts exactly once.

local messages_before_4g = #messages
local prompts_before_4g = prompt_message_count()
recon2_unit_1._player = "Lead Two"
recon2_unit_1._point = { x = 191000, y = 100, z = 200000 } -- 5 km: armed again
recon_reporting.poll()
recon2_unit_1._player = nil
recon2_unit_2._player = nil
recon_reporting.poll() -- all players gone: abandoned, per-unit minima reset

local abandoned_callback = callbacks[#callbacks]
local phase4g = {
    abandoned_event = abandoned_callback and abandoned_callback.event or nil,
    abandoned_group = abandoned_callback and abandoned_callback.group or nil,
}
assert(phase4g.abandoned_event == "abandoned" and phase4g.abandoned_group == 60,
    "vacating every slot must abandon the flight, got: "
        .. tostring(phase4g.abandoned_event) .. "/"
        .. tostring(phase4g.abandoned_group))

recon2_unit_1._player = "Lead Two"
recon2_unit_1._point = { x = 198000, y = 100, z = 200000 } -- 12 km: reoccupied airborne
recon_reporting.poll() -- fresh minimum: 12 km, outside the arm distance
phase4g.reoccupation_messages = #messages - messages_before_4g
assert(phase4g.reoccupation_messages == 0,
    "reoccupation must sample fresh, not inherit the abandoned minimum, got: "
        .. tostring(phase4g.reoccupation_messages))

recon2_unit_1._point = { x = 190000, y = 100, z = 200000 } -- 4 km: armed
recon_reporting.poll()
recon2_unit_1._point = { x = 194000, y = 100, z = 200000 } -- 8 km: departed JOIN
recon_reporting.poll()
phase4g.late_prompts = prompt_message_count() - prompts_before_4g
phase4g.root_after_prompt = root_present(60)
assert(phase4g.late_prompts == 1,
    "a genuine occupied departure after reoccupation must prompt exactly once, got: "
        .. tostring(phase4g.late_prompts))
assert(phase4g.root_after_prompt, "the departure prompt must rebuild the flight menu")

-- Phase 5: death evidence + finalize --------------------------------------------------

dead_events[#dead_events + 1] = "SAM launcher A"
mission_ended = true
recon_reporting.poll()

local phase5 = { export = recon_reporting.export() }
-- Submitted reports persist to mission end; never-submitted sites and the
-- targeted flights contribute no reports.
local reported_sites = {}
for _, report in pairs(phase5.export.reports) do
    reported_sites[report.site] = true
end
phase5.reported_sites = {}
for site_uuid in pairs(reported_sites) do
    phase5.reported_sites[#phase5.reported_sites + 1] = site_uuid
end
table.sort(phase5.reported_sites)
assert(reported_sites[SITE_A] and reported_sites[SITE_C],
    "submitted reports must persist to mission end")
assert(reported_sites[SITE_B] == nil, "unsubmitted site must not gain a report")
assert(reported_sites[SITE_D] == nil and reported_sites[SITE_E] == nil
    and reported_sites[SITE_F] == nil,
    "targeted flights must not create reports")

-- Phase 6: the scheduled poll task repeats ------------------------------------------
--
-- The load-time registration must carry mist's repeat interval, and advancing
-- the simulated clock must execute the poll through the scheduling path, with
-- the task rescheduling itself after every run.

local registration = scheduled[1]
assert(#scheduled == 1, "the poll loop must register exactly one task at load")
assert(registration.rep == RECON_POLL_IN_SECONDS,
    "the poll task must register with a repeat interval, got: "
        .. tostring(registration.rep))
assert(registration.time == 110, "the first poll is due one interval after load")

local polls_before_phase6 = poll_count
local messages_before_phase6 = #messages
local removals_before_phase6 = #menus.removals
advance_clock(3 * RECON_POLL_IN_SECONDS)

local phase6 = {
    rep = registration.rep,
    time = registration.time,
    poll_runs = poll_count - polls_before_phase6,
    messages = #messages - messages_before_phase6,
    removals = #menus.removals - removals_before_phase6,
    next_due = scheduled[1] and scheduled[1].time or nil,
    next_rep = scheduled[1] and scheduled[1].rep or nil,
    root_63 = root_present(63),
    root_64 = root_present(64),
}
assert(phase6.poll_runs == 3,
    "advancing three intervals must run the poll three times, got: "
        .. tostring(phase6.poll_runs))
assert(phase6.messages == 0, "repeated polls must not re-prompt anyone")
assert(phase6.removals == 0, "repeated polls must not churn any menu")
assert(phase6.next_due == 140 and phase6.next_rep == RECON_POLL_IN_SECONDS,
    "the poll task must keep rescheduling itself")
assert(phase6.root_63 and phase6.root_64, "repeated polls keep occupied roots in place")

-- Emit everything ----------------------------------------------------------------------

local result = {
    phase0 = phase0,
    phase1 = phase1,
    phase2 = phase2,
    phase3 = phase3,
    phase4 = phase4,
    phase4b = phase4b,
    phase4c = phase4c,
    phase4d = phase4d,
    phase4e = phase4e,
    phase4f = phase4f,
    phase4g = phase4g,
    phase5 = phase5,
    phase6 = phase6,
    callbacks = callbacks,
}
print(json:encode(result))
