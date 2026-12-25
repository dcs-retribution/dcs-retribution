-- Standalone unit tests for the multi-client helicopter rules in
-- resources/plugins/opscsar/OpsCSAR.lua, in the same style as
-- opscsar_rescue_evidence_test.lua (which lives on the integration side):
-- drive the real plugin functions under stubbed DCS globals and a minimal but
-- contract-faithful MOOSE CSAR stand-in.
--
-- Covers: a helicopter replaced under the same name starts with an empty cabin
-- (the passengers recorded aboard the original airframe went down with it and
-- are neither inherited nor delivered by the replacement), while an unchanged
-- helicopter delivers its own passengers as before.
--
-- Run with lupa from the repository root:
--   python -c "from lupa import LuaRuntime; LuaRuntime(unpack_returned_tuples=True).execute(open('tests/missiongenerator/opscsar_multiclient_test.lua').read())"
-- or directly: lua tests/missiongenerator/opscsar_multiclient_test.lua

local SCRIPT = os.getenv("OPSCSAR_SCRIPT")
    or "resources/plugins/opscsar/OpsCSAR.lua"

local world_events = {
    S_EVENT_BIRTH = 1,
    S_EVENT_LAND = 2,
    S_EVENT_TAKEOFF = 3,
}

local clock = 0
local event_handlers -- every handler the script registered
local csar_instances
local rescued
local scheduled_poll
local scheduler
local next_unit_id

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

-- Registers the world stubs and loads the plugin. `heli_names` become live
-- helicopter units in the world registry.
local function setup(heli_names)
    clock = 0
    event_handlers = {}
    csar_instances = {}
    rescued = {}
    scheduled_poll = nil
    scheduler = {}
    next_unit_id = 100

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
            scheduled_poll = fn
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

    -- Minimal MOOSE CSAR stand-in: the plugin wraps _PickupUnit/_RescuePilots
    -- and attaches OnAfterBoarded/OnAfterRescued, which is all these tests
    -- exercise.
    CSAR = {
        New = function(_, side, template, alias)
            local inst = {
                lid = "",
                inTransitGroups = {},
                max_units = 99,
            }
            function inst:__Start(_delay) end
            function inst:__Boarded(delay, heli_name, wounded_group_name)
                schedule(delay, function()
                    if inst.OnAfterBoarded ~= nil then
                        inst:OnAfterBoarded(nil, nil, nil, heli_name, wounded_group_name)
                    end
                end)
            end
            function inst:__Rescued(delay, heli_unit, heli_name, pilots_saved)
                schedule(math.abs(delay), function()
                    if inst.OnAfterRescued ~= nil then
                        inst:OnAfterRescued(
                            nil,
                            nil,
                            nil,
                            heli_unit,
                            heli_name,
                            pilots_saved
                        )
                    end
                end)
            end
            function inst:_PickupUnit(_heli_unit, _pilot_name, _wounded_group, name)
                return nil
            end
            function inst:_RescuePilots(_heli_unit)
                return nil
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
        downedPilots = {
            {
                id = "11111111-1111-1111-1111-111111111111",
                groupName = "CSAR Pilot 11111111",
                unitName = "Survivor 1",
                coalition = "blue",
            },
        },
    } }
    csar_rescued = rescued
    csar_rescued_details = {}
    ejectees_by_unit = {}
    dirty_state = false

    assert(loadfile(SCRIPT))()
end

local function fire_birth(name)
    local event = {
        id = world_events.S_EVENT_BIRTH,
        initiator = {
            getName = function()
                return name
            end,
            getGroup = function()
                return {
                    getCategory = function()
                        return Group.Category.HELICOPTER
                    end,
                }
            end,
        },
    }
    for _, handler in ipairs(event_handlers) do
        handler:onEvent(event)
    end
end

local passed = 0
local function check(ok, message)
    if not ok then
        error("FAILED: " .. message, 2)
    end
    passed = passed + 1
end

local function heli_unit(name)
    return {
        getName = function(self)
            return self.name
        end,
        name = name,
    }
end

-- The birth handler lives on one of the registered handlers; deliver a birth
-- and see which one consumed it is unnecessary -- every handler in this plugin
-- tolerates foreign events, so broadcast.

function test_replacement_helicopter_starts_with_an_empty_cabin()
    setup({ "Huey #1", "Huey #2" })
    local inst = csar_instances[1]

    -- A survivor boards Huey #2.
    inst:OnAfterBoarded(nil, nil, nil, "Huey #2", "CSAR Pilot 11111111")
    check(#rescued == 0, "boarding alone does not yet report a rescue")

    -- Huey #2 is lost and a same-name replacement spawns: a birth is observed.
    fire_birth("Huey #2")

    -- The replacement later delivers... nothing. It must not credit the
    -- passengers recorded aboard the lost airframe.
    inst:OnAfterRescued(nil, nil, nil, heli_unit("Huey #2"), "Huey #2", 1)
    check(
        #rescued == 0,
        "a replacement helicopter must not deliver its predecessor's passengers"
    )
end

function test_unchanged_helicopter_still_delivers_its_passengers()
    setup({ "Huey #1", "Huey #2" })
    local inst = csar_instances[1]

    inst:OnAfterBoarded(nil, nil, nil, "Huey #2", "CSAR Pilot 11111111")
    check(#rescued == 0, "boarding alone does not yet report a rescue")

    -- No replacement: an unrelated birth elsewhere must not clear the cabin.
    fire_birth("Huey #1")

    inst:OnAfterRescued(nil, nil, nil, heli_unit("Huey #2"), "Huey #2", 1)
    check(
        #rescued == 1 and rescued[1] == "11111111-1111-1111-1111-111111111111",
        "delivery credits the survivor to the helicopter that carried them"
    )
end

local function main()
    test_replacement_helicopter_starts_with_an_empty_cabin()
    test_unchanged_helicopter_still_delivers_its_passengers()
    print("opscsar_multiclient_test: " .. passed .. " checks passed")
end

main()
