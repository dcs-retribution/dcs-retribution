-- End-to-end ordering regression for the base state writer and recon runtime.
-- Usage: lua harness.lua <base.lua> <recon_reporting.lua> <json.lua> <output-dir>
local base_path = assert(arg[1])
local reporting_path = assert(arg[2])
local json_path = assert(arg[3])
local output_dir = assert(arg[4])

dofile(json_path)
local native_open = io.open
io.open = function(path, mode)
    -- The production DCS path discovery uses Windows separators. Translate only
    -- at this filesystem boundary so the real writer can run on POSIX too.
    return native_open((path:gsub("\\", "/")), mode)
end
local native_getenv = os.getenv
os.getenv = function(name)
    if name == "RETRIBUTION_EXPORT_DIR" then return output_dir end
    if name == "RETRIBUTION_EXPORT_STAMPED_STATE" then return nil end
    return native_getenv(name)
end

local SITE = "11111111-1111-1111-1111-111111111111"
local units = {}
local function unit(name, x)
    local value = {
        _name = name,
        _life = 100,
        _life0 = 100,
        _point = { x = x or 1000, y = 0, z = 1000 },
        _player = nil,
        _in_air = false,
    }
    function value:isExist() return true end
    function value:getName() return self._name end
    function value:getPoint() return self._point end
    function value:getLife() return self._life end
    function value:getLife0() return self._life0 end
    function value:getPlayerName() return self._player end
    function value:inAir() return self._in_air end
    units[name] = value
    return value
end

local recon_player = unit("Recon 1-1")
local recon_wingman = unit("Recon 1-2", 1100)
local radar = unit("SAM radar A")
local launcher = unit("SAM launcher A", 1200)
-- Assigned to this site, but too far from the reporting flight to be spotted.
unit("SAM unseen A", 20000)
recon_player._player = "Pilot"

Unit = { getByName = function(name) return units[name] end }
local handlers = {}
world = {
    event = {
        S_EVENT_TAKEOFF = 3,
        S_EVENT_CRASH = 5,
        S_EVENT_DEAD = 8,
        S_EVENT_KILL = 28,
        S_EVENT_UNIT_LOST = 31,
        S_EVENT_MISSION_END = 9,
    },
    addEventHandler = function(handler) handlers[#handlers + 1] = handler end,
}
land = { isVisible = function() return true end }
timer = {
    getTime = function() return 100 end,
    scheduleFunction = function() end,
}
local report_command
missionCommands = {
    addSubMenuForGroup = function(group, label) return "root-" .. group .. label end,
    addCommandForGroup = function(group, label, _, callback)
        local command = { group = group, label = label, callback = callback }
        if string.find(label, "Report contact", 1, true) then
            report_command = command
        end
        return command
    end,
    removeItemForGroup = function() end,
}
local messages = {}
local logger = { info = function() end, warn = function() end, error = function() end }
mist = {
    addEventHandler = function(handler) handlers[#handlers + 1] = handler end,
    Logger = { new = function() return logger end },
    scheduleFunction = function() end,
    getHeading = function() return 0 end,
    message = { add = function(message) messages[#messages + 1] = message end },
}

crash_events, dead_events, unit_lost_events, kill_events = {}, {}, {}, {}
mission_ended = false
dcsRetribution = {
    installPath = output_dir,
    ReconReporting = {
        Sites = {{
            uuid = SITE, x = "1000", z = "1000", units = {
                { name = "SAM radar A", id = "101", type = "SA-10", sam = "true" },
                { name = "SAM launcher A", id = "102", type = "SA-10 TEL", sam = "false" },
                { name = "SAM unseen A", id = "103", type = "SA-10 TEL", sam = "false" },
            },
        }},
        Flights = {{
            groupId = "42", name = "Recon 1", target = SITE,
            units = {
                { name = "Recon 1-1", client = "true" },
                { name = "Recon 1-2", client = "false" },
            },
        }},
        TargetedFlights = {},
    },
}

-- Load reporting first, then the real base script and its existing writer.
dofile(reporting_path)
dofile(base_path)
assert(type(recon_reporting) == "table", "reporting runtime did not load")

local function send(event)
    for _, handler in ipairs(handlers) do
        if type(handler) == "function" then
            handler(event)
        else
            handler:onEvent(event)
        end
    end
end

-- This real event marks the targeted reporting flight as executed.
recon_player._in_air = true
send({ id = world.event.S_EVENT_TAKEOFF, initiator = recon_player })
recon_reporting.poll()
assert(report_command, "report menu command was not offered")
-- The alternate scenario preserves the spotted identity even when the DCS
-- object vanishes before the player acknowledges the contact.
if arg[5] == "disappeared" then
    units[radar._name] = nil
end
report_command.callback()

-- End-state changes happen after submission, with no intervening runtime poll.
radar._life = 31
local dead_event_unit = launcher
send({
    id = world.event.S_EVENT_DEAD,
    initiator = {
        getName = function() return dead_event_unit._name end,
        getPosition = function() return { p = { x = 1, y = 2, z = 3 } } end,
        getTypeName = function() return "SA-10 TEL" end,
    },
})

-- Exercise the actual base event-handler-to-write_state path synchronously.
send({ id = world.event.S_EVENT_MISSION_END })
local state_file = assert(native_open(output_dir .. "/state.json", "r"))
local state_text = state_file:read("*a")
state_file:close()
print(state_text)
