-- Standalone unit tests for the readable pilot identity in
-- resources/plugins/opscsar/OpsCSAR.lua, in the same style as
-- opscsar_dynamic_survivor_test.lua: drive the real plugin functions under
-- stubbed DCS globals and a minimal but contract-faithful MOOSE CSAR stand-in.
--
-- Covers: mid-mission AI ejectees are announced by the campaign pilot identity
-- mission generation supplied (cfg.aiPilots, keyed by DCS unit name) -- in the
-- mayday identity and the F10 active-rescue list description -- while the
-- tracking key (originalUnit) and the human player-name path are untouched.
-- Also covers two aircraft sharing a package target (unit names differ only in
-- their slot suffix) and the fallback for aircraft with no known pilot.
--
-- Run with lupa from the repository root:
--   python -c "from lupa import LuaRuntime; LuaRuntime(unpack_returned_tuples=True).execute(open('tests/missiongenerator/opscsar_pilot_identity_test.lua').read())"
-- or directly: lua tests/missiongenerator/opscsar_pilot_identity_test.lua

local SCRIPT = os.getenv("OPSCSAR_SCRIPT")
    or "resources/plugins/opscsar/OpsCSAR.lua"

local world_events = {
    S_EVENT_BIRTH = 1,
    S_EVENT_LAND = 2,
    S_EVENT_TAKEOFF = 3,
    S_EVENT_EJECTION = 4,
    S_EVENT_LANDING_AFTER_EJECTION = 5,
}

local clock = 0
local event_handlers -- every handler the script registered
local csar_instances
local scheduler

local function schedule(delay, fn)
    scheduler[#scheduler + 1] = { at = clock + math.abs(delay), fn = fn }
end

local function advance(seconds)
    clock = clock + seconds
    while true do
        local best
        for i, job in ipairs(scheduler) do
            if job.at <= clock and (best == nil or job.at < scheduler[best].at) then
                best = i
            end
        end
        if best == nil then
            return
        end
        local job = table.remove(scheduler, best)
        job.fn()
    end
end

local function deepcopy(value)
    if type(value) ~= "table" then
        return value
    end
    local copy = {}
    for key, item in pairs(value) do
        copy[key] = deepcopy(item)
    end
    return copy
end

-- Registers the world stubs and loads the plugin.
local function setup(ai_pilots)
    clock = 0
    event_handlers = {}
    csar_instances = {}
    scheduler = {}

    local units_by_name = {}
    Unit = {
        getByName = function(name)
            return units_by_name[name]
        end,
        Category = { HELICOPTER = "helicopter" },
    }
    Group = { Category = { HELICOPTER = "helicopter" } }
    GROUP = {
        FindByName = function(_, name)
            return { name = name }
        end,
    }
    coalition = {
        side = { BLUE = "blue", RED = "red" },
        getGroups = function(_side, _category)
            return {}
        end,
    }
    world = {
        event = world_events,
        addEventHandler = function(handler)
            event_handlers[#event_handlers + 1] = handler
        end,
    }
    timer = {
        getTime = function()
            return clock
        end,
        scheduleFunction = function(fn)
            -- The plugin's poll loop; tests drive time with advance().
            schedule(5, fn)
        end,
    }
    land = { getHeight = function()
        return 0
    end }
    env = { info = function() end, warning = function() end, error = function() end }
    trigger = {
        action = { outText = function() end, smoke = function() end },
        smokeColor = { Red = 1, Blue = 2 },
    }
    COORDINATE = {
        NewFromVec3 = function(_, vec3)
            return { x = vec3.x, y = vec3.y, z = vec3.z }
        end,
    }

    -- The mission's pilot template group, as CsarGenerator places it.
    _DATABASE = {
        Templates = {
            Groups = {
                ["Template 1"] = {
                    Template = {
                        name = "Template 1",
                        hidden = true,
                        hiddenOnMFD = true,
                        hiddenOnPlanner = true,
                        lateActivation = true,
                        units = { { name = "Survivor 1" } },
                    },
                },
            },
        },
    }

    -- Minimal MOOSE CSAR stand-in. Records exactly what OpsCSAR.lua hands to
    -- _AddCsar: typename is what the mayday announces, desc is what the F10
    -- active-rescue list shows, originalUnit stays the tracking identity.
    CSAR = {
        New = function(_, side, template, alias)
            local inst = {
                lid = "",
                inTransitGroups = {},
                max_units = 99,
                downedPilots = {},
                downedpilotcounter = 1,
                template = template,
                wetfeettemplate = nil,
                usewetfeet = false,
                suppressmessages = false,
                coalition = side,
            }
            function inst:__Start(_delay) end
            function inst:_GenerateADFFrequency()
                return 333000
            end
            function inst:_SpawnPilotInField(country, point, frequency, wetfeet)
                local entry = _DATABASE.Templates.Groups[self.template]
                assert(entry ~= nil, "no template entry for " .. tostring(self.template))
                local copy = deepcopy(entry.Template)
                copy.name = string.format("Pilot %.2fkHz-%d", frequency / 1000, self.downedpilotcounter)
                local group = {
                    name = copy.name,
                    -- A MOOSE GROUP: it has no isExist, unlike a DCS group.
                    IsAlive = function()
                        return true
                    end,
                    Destroy = function() end,
                }
                return group, copy.name
            end
            function inst:_AddCsar(
                _coalition,
                _country,
                point,
                _typeName,
                unitName,
                playerName,
                freq,
                _noMessage,
                _description,
                _forcedesc
            )
                local group, alias = self:_SpawnPilotInField(_country, point, freq, false)
                self.downedPilots[self.downedpilotcounter] = {
                    name = alias,
                    originalUnit = unitName or "",
                    player = playerName or "",
                    typename = _typeName or "",
                    desc = _forcedesc and _description or "",
                    group = group,
                    alive = true,
                    at = { x = point.x, y = point.y, z = point.z },
                }
                self.downedpilotcounter = self.downedpilotcounter + 1
                return group, alias
            end
            function inst:_RemoveNameFromDownedPilots(name)
                for _, pilot in pairs(self.downedPilots) do
                    if pilot.name == name then
                        pilot.alive = false
                    end
                end
            end
            csar_instances[#csar_instances + 1] = inst
            return inst
        end,
    }

    dcsRetribution = { CSAR = {
        blueEnabled = "true",
        redEnabled = "false",
        blueTemplate = "Template 1",
        redTemplate = "",
        rescueAI = "true",
        requireOpenDoors = "false",
        playerHoverHeight = "20",
        playerHoverDistance = "10",
        hoverExtraction = "false",
        hoverDurationSeconds = "30",
        hoverAltitudeMeters = "30",
        clusterRadius = "0",
        embarkZoneRadius = "300",
        blueCountry = "2",
        redCountry = "6",
        downedPilots = {},
        aiPilots = ai_pilots,
    } }
    csar_rescued = {}
    csar_rescued_details = {}
    ejectees_by_unit = {}
    dirty_state = false

    assert(loadfile(SCRIPT))()
end

local passed = 0
local function check(ok, message)
    if not ok then
        error("FAILED: " .. message, 2)
    end
    passed = passed + 1
end

-- Broadcasts a raw DCS event to every handler the plugin registered.
local function fire_event(event)
    for _, handler in ipairs(event_handlers) do
        handler:onEvent(event)
    end
end

-- A raw S_EVENT_EJECTION for the named aircraft at (x, z).
local function ejection_event(name, x, z, opts)
    opts = opts or {}
    return {
        id = world_events.S_EVENT_EJECTION,
        initiator = {
            name = name,
            inAir = function()
                return true
            end,
            getName = function(self)
                return self.name
            end,
            getGroup = function()
                return { getCoalition = function()
                    return coalition.side.BLUE
                end }
            end,
            getPoint = function()
                return { x = x, y = 0, z = z }
            end,
            getTypeName = function()
                return opts.typename or "F-15C Eagle"
            end,
            getCountry = function()
                return 2
            end,
        },
    }
end

-- A raw S_EVENT_LANDING_AFTER_EJECTION: the parachutist's touchdown.
local function landing_event(x, z)
    return {
        id = world_events.S_EVENT_LANDING_AFTER_EJECTION,
        initiator = {
            getPoint = function()
                return { x = x, y = 0, z = z }
            end,
        },
    }
end

-- Simulates MOOSE's own ejection-path spawn: it calls _AddCsar with the
-- aircraft's identity at the ejection point.
local function moose_spawns_survivor(inst, name, x, z, typename)
    return inst:_AddCsar(
        coalition.side.BLUE,
        2,
        { x = x, y = 0, z = z },
        typename or "F-15C Eagle",
        name,
        nil,
        333000,
        false,
        "none"
    )
end

-- The one tracked survivor that came from the given aircraft.
local function survivor_of(inst, aircraft_name)
    for _, pilot in pairs(inst.downedPilots) do
        if pilot.originalUnit == aircraft_name and pilot.alive ~= false then
            return pilot
        end
    end
    return nil
end

-- The mayday announces the typename; the F10 active list shows the desc.
function test_ai_ejectee_is_announced_by_campaign_pilot_identity()
    setup({
        { unitName = "Downed pilot: O'Brien's Barn|F-15C| Pilot #1", pilot = "Frank O'Brien" },
    })
    local inst = csar_instances[1]
    local unit_name = "Downed pilot: O'Brien's Barn|F-15C| Pilot #1"

    fire_event(ejection_event(unit_name, 0, 0))
    moose_spawns_survivor(inst, unit_name, 0, 0)

    local survivor = survivor_of(inst, unit_name)
    check(survivor ~= nil, "the ejectee was tracked under their aircraft")
    check(
        survivor.typename == "Frank O'Brien",
        "the mayday announces the campaign pilot, not the raw DCS type"
    )
    check(
        survivor.desc == "Frank O'Brien",
        "the active-rescue list shows the campaign pilot"
    )
end

function test_two_aircraft_sharing_a_package_target_keep_their_own_pilots()
    setup({
        { unitName = "Downed pilot: Barracks|F-15C| Pilot #1", pilot = "Frank O'Brien" },
        { unitName = "Downed pilot: Barracks|F-15C| Pilot #2", pilot = "Lou Andrews" },
    })
    local inst = csar_instances[1]
    local lead = "Downed pilot: Barracks|F-15C| Pilot #1"
    local wingman = "Downed pilot: Barracks|F-15C| Pilot #2"

    fire_event(ejection_event(lead, 0, 0))
    moose_spawns_survivor(inst, lead, 0, 0)
    fire_event(ejection_event(wingman, 50, 50))
    moose_spawns_survivor(inst, wingman, 50, 50)

    local lead_survivor = survivor_of(inst, lead)
    local wingman_survivor = survivor_of(inst, wingman)
    check(lead_survivor ~= nil and wingman_survivor ~= nil, "both ejectees were tracked")
    check(lead_survivor.typename == "Frank O'Brien", "the lead keeps their own pilot")
    check(wingman_survivor.typename == "Lou Andrews", "the wingman keeps their own pilot")
end

function test_human_ejectee_keeps_player_identification()
    setup({
        { unitName = "UH-60A Player #1", pilot = "Some AI Pilot" },
    })
    local inst = csar_instances[1]

    -- A human ejectee reaches _AddCsar with the player's own name, which MOOSE
    -- already turns into readable identification. The mission data must not
    -- override it, so the wrapper passes everything through untouched.
    inst:_AddCsar(
        coalition.side.BLUE,
        2,
        { x = 0, y = 0, z = 0 },
        "UH-60A",
        "UH-60A Player #1",
        "Player-1",
        333000,
        false,
        "none"
    )

    local survivor = nil
    for _, pilot in pairs(inst.downedPilots) do
        if pilot.originalUnit == "UH-60A Player #1" then
            survivor = pilot
        end
    end
    check(survivor ~= nil, "the human ejectee was tracked")
    check(survivor.player == "Player-1", "the player's own name is kept")
    check(survivor.typename == "UH-60A", "the mayday identity is MOOSE's own")
    check(survivor.desc == "", "the description is left to MOOSE's player path")
end

function test_unknown_aircraft_falls_back_to_moose_identification()
    setup({
        { unitName = "Known 1-1", pilot = "Frank O'Brien" },
    })
    local inst = csar_instances[1]

    -- An aircraft the mission data does not know (or a mission generated by an
    -- older build) is listed by its unit name instead of a wrong pilot.
    moose_spawns_survivor(inst, "Unknown 2-2", 0, 0)

    local survivor = survivor_of(inst, "Unknown 2-2")
    check(survivor ~= nil, "the unknown ejectee was tracked")
    check(survivor.typename == "F-15C Eagle", "the mayday identity is the raw type")
    check(
        survivor.desc == "AI Pilot of Unknown 2-2",
        "the active-rescue list shows the aircraft"
    )
end

function test_identity_survives_the_touchdown_move()
    setup({
        { unitName = "Eagle 1-1", pilot = "Frank O'Brien" },
    })
    local inst = csar_instances[1]

    fire_event(ejection_event("Eagle 1-1", 0, 0))
    moose_spawns_survivor(inst, "Eagle 1-1", 0, 0)
    fire_event(landing_event(3000, 800))
    advance(30)

    -- The touchdown replacement re-registers a new survivor through the same
    -- wrapped _AddCsar, still announcing the campaign pilot and still keyed by
    -- the original aircraft.
    local moved = survivor_of(inst, "Eagle 1-1")
    check(moved ~= nil, "a survivor is still tracked for the aircraft")
    check(moved.typename == "Frank O'Brien", "the replacement keeps the pilot identity")
    check(moved.desc == "Frank O'Brien", "the replacement keeps the list identity")
end

local tests = {
    test_ai_ejectee_is_announced_by_campaign_pilot_identity,
    test_two_aircraft_sharing_a_package_target_keep_their_own_pilots,
    test_human_ejectee_keeps_player_identification,
    test_unknown_aircraft_falls_back_to_moose_identification,
    test_identity_survives_the_touchdown_move,
}

for _, test in ipairs(tests) do
    local ok, err = pcall(test)
    if not ok then
        io.stderr:write(tostring(err) .. "\n")
        os.exit(1)
    end
end
print("opscsar_pilot_identity_test: " .. passed .. " checks passed")
