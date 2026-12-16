-- Standalone unit tests for the dynamic survivor spawn rules in
-- resources/plugins/opscsar/OpsCSAR.lua, in the same style as
-- opscsar_multiclient_test.lua: drive the real plugin functions under stubbed
-- DCS globals and a minimal but contract-faithful MOOSE CSAR stand-in.
--
-- Covers: the group table Ops.CSAR hands to DCS when it spawns a dynamic
-- survivor is visible on the F10 map and the MFD (hidden=false,
-- hiddenOnMFD=false), even though the pilot template it is spawned from is
-- deliberately hidden -- and the template itself is left hidden after the
-- spawn, so nothing but the spawned survivor changes.
--
-- Run with lupa from the repository root:
--   python -c "from lupa import LuaRuntime; LuaRuntime(unpack_returned_tuples=True).execute(open('tests/missiongenerator/opscsar_dynamic_survivor_test.lua').read())"
-- or directly: lua tests/missiongenerator/opscsar_dynamic_survivor_test.lua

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
local rescued
local scheduler
local next_unit_id
-- Every group table the (stubbed) spawn chain handed to DCS, with the
-- position it was spawned at.
local spawned_tables
local next_alias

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

-- Registers the world stubs and loads the plugin. `heli_names` become live
-- helicopter units in the world registry.
local function setup(heli_names)
    clock = 0
    event_handlers = {}
    csar_instances = {}
    rescued = {}
    scheduler = {}
    spawned_tables = {}
    next_unit_id = 100
    next_alias = 1

    local units_by_name = {}
    for _, name in ipairs(heli_names or {}) do
        units_by_name[name] = {
            id = next_unit_id,
            name = name,
            isExist = function(self)
                return true
            end,
            getLife = function(self)
                return 1
            end,
            getName = function(self)
                return self.name
            end,
            getPoint = function(self)
                return { x = 0, y = 0, z = 0 }
            end,
        }
        next_unit_id = next_unit_id + 1
    end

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
        NewFromVec3 = function(vec3)
            return { x = vec3.x, y = vec3.y, z = vec3.z }
        end,
    }

    -- The mission's pilot template group, exactly as CsarGenerator places it:
    -- late-activated, hidden from the map and the MFD so the never-activated
    -- template stays out of the way.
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

    -- Minimal MOOSE CSAR stand-in. _SpawnPilotInField mimics MOOSE's SPAWN
    -- chain: it deep-copies the template from _DATABASE, renames the copy, and
    -- hands that group table to DCS -- captured here in spawned_tables so the
    -- tests can inspect what would actually be spawned.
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
                copy.name = string.format("Pilot %.2fkHz-%d", frequency / 1000, next_alias)
                next_alias = next_alias + 1
                spawned_tables[#spawned_tables + 1] = {
                    group_table = copy,
                    at = { x = point.x, y = point.y, z = point.z },
                }
                local group = {
                    name = copy.name,
                    isExist = function()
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
                -- The tail of MOOSE's _AddCsar that matters here: spawn the
                -- survivor and track it under the aircraft's identity.
                local group, alias =
                    self:_SpawnPilotInField(_country, point, freq, false)
                self.downedPilots[self.downedpilotcounter] = {
                    name = alias,
                    originalUnit = unitName or "",
                    player = playerName or "",
                    typename = _typeName or "",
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
    } }
    csar_rescued = rescued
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

function test_dynamic_survivor_spawns_visible_on_map_and_mfd()
    setup()
    local inst = csar_instances[1]

    -- What MOOSE does on an ejection: spawn a survivor from the template.
    inst:_SpawnPilotInField(2, { x = 100, y = 0, z = 200 }, 333000, false)

    check(#spawned_tables == 1, "the spawn handed exactly one group table to DCS")
    local group_table = spawned_tables[1].group_table
    check(group_table.hidden == false, "the spawned survivor is visible on the F10 map")
    check(
        group_table.hiddenOnMFD == false,
        "the spawned survivor is visible on the MFD"
    )
    check(
        group_table.hiddenOnPlanner == true,
        "the spawned survivor still stays out of the mission planner"
    )
end

function test_pilot_template_stays_hidden_after_the_spawn()
    setup()
    local inst = csar_instances[1]
    local template = _DATABASE.Templates.Groups["Template 1"].Template

    inst:_SpawnPilotInField(2, { x = 100, y = 0, z = 200 }, 333000, false)

    check(template.hidden == true, "the template is hidden again after the spawn")
    check(
        template.hiddenOnMFD == true,
        "the template is hidden on the MFD again after the spawn"
    )
    check(#spawned_tables == 1, "the template flip spawned nothing extra")
end

function test_wet_feet_spawns_are_visible_too()
    setup()
    local inst = csar_instances[1]

    -- Survivors in the water spawn through the same template (via
    -- _AddCsar's wet-feet branch), so they must be visible as well.
    inst:_AddCsar("blue", 2, { x = 0, y = 0, z = 0 }, "F/A-18C", "Hornet 1-1", nil, 333000, false, "none")

    check(#spawned_tables == 1, "the survivor was spawned")
    check(
        spawned_tables[1].group_table.hidden == false
            and spawned_tables[1].group_table.hiddenOnMFD == false,
        "the water survivor is visible on the map and the MFD"
    )
end

local function main()
    test_dynamic_survivor_spawns_visible_on_map_and_mfd()
    test_pilot_template_stays_hidden_after_the_spawn()
    test_wet_feet_spawns_are_visible_too()
    print("opscsar_dynamic_survivor_test: " .. passed .. " checks passed")
end

main()
