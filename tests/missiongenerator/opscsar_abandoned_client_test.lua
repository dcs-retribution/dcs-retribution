-- Standalone unit tests for the abandoned-client rejection in
-- resources/plugins/opscsar/OpsCSAR.lua, in the same style as
-- opscsar_multiclient_test.lua: drive the real plugin functions under stubbed
-- DCS globals and a minimal but contract-faithful MOOSE CSAR stand-in.
--
-- Covers the logged ground-walkout scenario: a client pilot lands, walks out,
-- and their parked aircraft -- plus any other empty client aircraft of the
-- flight -- sits inside the survivors' embark zone. An empty client must never
-- be credited with a pickup or used for signal smoke, whether the survivor is
-- the pilot who just walked out (self) or somebody unrelated nearby, while a
-- genuine AI rescue flight is still credited and a crewed aircraft still
-- rescues through Ops.CSAR.
--
-- Run with lupa from the repository root:
--   python -c "from lupa import LuaRuntime; LuaRuntime(unpack_returned_tuples=True).execute(open('tests/missiongenerator/opscsar_abandoned_client_test.lua').read())"
-- or directly: lua tests/missiongenerator/opscsar_abandoned_client_test.lua

local SCRIPT = os.getenv("OPSCSAR_SCRIPT")
    or "resources/plugins/opscsar/OpsCSAR.lua"

local world_events = {
    S_EVENT_BIRTH = 1,
    S_EVENT_LAND = 2,
    S_EVENT_TAKEOFF = 3,
}

local SELF_UUID = "11111111-1111-1111-1111-111111111111"
local OTHER_UUID = "22222222-2222-2222-2222-222222222222"

local clock = 0
local event_handlers
local csar_instances
local rescued
local rescued_details
local scheduler
local units_by_name
local smoke_pops

local function schedule(delay, fn)
    scheduler[#scheduler + 1] = { at = clock + math.abs(delay), fn = fn }
end

-- Runs everything scheduled at or before the new time. The plugin's pickup
-- poll returns the time of its next run, which the real scheduler honours and
-- so does this.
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
        local next_at = job.fn()
        if type(next_at) == "number" and next_at > clock then
            schedule(next_at - clock, job.fn)
        end
    end
end

-- A helicopter group in the world registry. `players` gives one
-- getPlayerName() per unit: nil for an empty slot, a string when crewed.
local function make_heli_group(spec)
    local units = {}
    for i, unit_spec in ipairs(spec.units) do
        local unit = {
            name = unit_spec.name,
            player = unit_spec.player,
            x = unit_spec.x,
            alive = true,
            isExist = function(self)
                return self.alive
            end,
            getLife = function(self)
                return 1
            end,
            getName = function(self)
                return self.name
            end,
            getPlayerName = function(self)
                return self.player
            end,
            getPoint = function(self)
                return { x = self.x, y = 0, z = 0 }
            end,
            getCoalition = function(self)
                return "blue"
            end,
        }
        units[i] = unit
        units_by_name[unit_spec.name] = unit
    end
    local group = {
        name = spec.name,
        client = spec.client,
        units = units,
        isExist = function(self)
            return true
        end,
        getName = function(self)
            return self.name
        end,
        getCategory = function(self)
            return Group.Category.HELICOPTER
        end,
        getUnits = function(self)
            return self.units
        end,
    }
    for _, unit in ipairs(units) do
        unit.getGroup = function()
            return group
        end
    end
    return group
end

local function make_survivor_unit(name, x)
    return {
        name = name,
        x = x,
        isExist = function(self)
            return self.alive ~= false
        end,
        getLife = function(self)
            return 1
        end,
        getPoint = function(self)
            return { x = self.x, y = 0, z = 0 }
        end,
    }
end

-- Registers the world stubs and loads the plugin. `groups` become live
-- helicopter groups in the world; both survivors start standing in it.
local function setup(groups, cluster_radius)
    clock = 0
    event_handlers = {}
    csar_instances = {}
    rescued = {}
    rescued_details = {}
    scheduler = {}
    units_by_name = {}
    smoke_pops = 0

    local world_groups = {}
    for _, spec in ipairs(groups or {}) do
        world_groups[#world_groups + 1] = make_heli_group(spec)
    end

    units_by_name["Walkout Pilot #1"] = make_survivor_unit("Walkout Pilot #1", 5)
    units_by_name["Other Survivor #1"] = make_survivor_unit("Other Survivor #1", 60)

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
            return world_groups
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
        scheduleFunction = function(fn, _param, at)
            schedule(at - clock, function()
                return fn()
            end)
        end,
    }
    land = { getHeight = function()
        return 0
    end }
    env = { info = function() end, warning = function() end, error = function() end }
    trigger = {
        action = {
            outText = function() end,
            smoke = function()
                smoke_pops = smoke_pops + 1
            end,
        },
        smokeColor = { Red = 1, Blue = 2 },
    }

    -- Minimal MOOSE CSAR stand-in: the plugin wraps _PickupUnit/_RescuePilots
    -- and attaches OnAfterBoarded/OnAfterRescued, which is all these tests
    -- exercise. The _-prefixed registration helpers are no-ops so a survivor
    -- registration genuinely succeeds.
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
            function inst:_GenerateADFFrequency()
                return 333000
            end
            function inst:_AddBeaconToGroup() end
            function inst:_AddSpecialOptions() end
            function inst:_CreateDownedPilotTrack() end
            function inst:_InitSARForPilot() end
            function inst:_RemoveNameFromDownedPilots() end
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
        clusterRadius = cluster_radius or "0",
        embarkZoneRadius = "300",
        blueCountry = "2",
        redCountry = "6",
        clientFlights = {},
        downedPilots = {
            {
                -- The pilot who walked out of the parked aircraft.
                id = SELF_UUID,
                groupName = "CSAR Walkout Pilot",
                unitName = "Walkout Pilot #1",
                coalition = "blue",
                x = "5",
                z = "0",
            },
            {
                -- Somebody unrelated who came down nearby.
                id = OTHER_UUID,
                groupName = "CSAR Other Survivor",
                unitName = "Other Survivor #1",
                coalition = "blue",
                x = "60",
                z = "0",
            },
        },
    } }
    for _, spec in ipairs(groups or {}) do
        if spec.client then
            local flights = dcsRetribution.CSAR.clientFlights
            flights[#flights + 1] = { groupName = spec.name }
        end
    end
    csar_rescued = rescued
    csar_rescued_details = rescued_details
    ejectees_by_unit = {}
    dirty_state = false

    assert(loadfile(SCRIPT))()
end

local function fire_event(id, unit, place)
    local event = { id = id, initiator = unit, place = place }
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

function test_walked_out_pilot_is_not_credited_to_their_parked_aircraft()
    -- The pilot has left the aircraft: the slot is empty, but the flight was
    -- generated with client slots and Retribution says so.
    setup({
        { name = "Walkout Flight", client = true, units = {
            { name = "Huey #1", x = 0 },
            { name = "Huey #2", x = 40 },
        } },
    })

    -- Let the pickup poll see the parked empty clients inside the zone.
    advance(10)
    check(smoke_pops == 0, "an empty client aircraft gets no signal smoke")

    -- The walked-out pilot leaves the map: nobody flew them anywhere.
    units_by_name["Walkout Pilot #1"] = nil
    advance(10)
    check(#rescued == 0, "the walked-out pilot is not credited to their own parked aircraft")

    -- The unrelated survivor nearby, same parked aircrafts, same rejection.
    units_by_name["Other Survivor #1"] = nil
    advance(10)
    check(#rescued == 0, "an unrelated survivor is not credited to a parked empty client")
end

function test_another_occupied_aircraft_still_recovers_them()
    -- Same abandoned walkout, but a crewed aircraft from another flight is
    -- also in the zone. Its crew rescues through Ops.CSAR, which reports on
    -- delivery; the vanish must stay uncredited meanwhile.
    setup({
        { name = "Walkout Flight", client = true, units = {
            { name = "Huey #1", x = 0 },
        } },
        { name = "Other Flight", client = true, units = {
            { name = "Huey #3", x = 30, player = "Player One" },
        } },
    })
    advance(10)
    check(smoke_pops == 0, "a crewed aircraft gets no automatic signal smoke either")

    units_by_name["Other Survivor #1"] = nil
    advance(10)
    check(#rescued == 0, "a crewed pickup is not reported at vanish time")

    -- The crew boards the survivor and delivers them: credited once.
    local inst = csar_instances[1]
    inst:OnAfterBoarded(nil, nil, nil, "Huey #3", "CSAR Other Survivor")
    inst:OnAfterRescued(nil, nil, nil, { name = "Huey #3" }, "Huey #3", 1)
    check(
        #rescued == 1 and rescued[1] == OTHER_UUID,
        "the occupied aircraft's rescue is credited on delivery"
    )
end

function test_genuine_ai_rescue_is_still_credited()
    -- A flight with no client slots at all is a real AI rescue flight.
    setup({
        { name = "AI Rescue Flight", client = false, units = {
            { name = "AI Huey", x = 0 },
        } },
    })
    advance(10)
    check(smoke_pops > 0, "an AI rescue helicopter still gets the survivor smoke")

    units_by_name["Walkout Pilot #1"] = nil
    advance(10)
    check(
        #rescued == 1 and rescued[1] == SELF_UUID,
        "the AI rescue is credited when the survivor goes from the map"
    )
end

function test_empty_client_landing_and_takeoff_do_not_credit_a_rescue()
    setup({
        { name = "Walkout Flight", client = true, units = {
            { name = "Huey #1", x = 5 },
        } },
    })
    local parked = units_by_name["Huey #1"]

    -- An empty client touching down on the LZ records nothing, and lifting
    -- again later credits nobody.
    fire_event(world_events.S_EVENT_LAND, parked, nil)
    advance(30)
    fire_event(world_events.S_EVENT_TAKEOFF, parked, nil)
    check(#rescued == 0, "an empty client's LZ landing/takeoff credits no rescue")
    check(smoke_pops == 0, "an empty client's LZ landing pops no smoke")

    -- The vanish path still rejects them afterwards.
    units_by_name["Walkout Pilot #1"] = nil
    advance(10)
    check(#rescued == 0, "the survivor's vanish stays uncredited")
end

function test_ai_lz_pickup_is_still_credited()
    setup({
        { name = "AI Rescue Flight", client = false, units = {
            { name = "AI Huey", x = 5 },
        } },
    })
    local ai_helo = units_by_name["AI Huey"]

    fire_event(world_events.S_EVENT_LAND, ai_helo, nil)
    advance(30) -- longer than EMBARK_MIN_GROUND_TIME: the walk could happen
    fire_event(world_events.S_EVENT_TAKEOFF, ai_helo, nil)
    check(#rescued == 1, "an AI helicopter's LZ pickup is credited on takeoff")
end

-- In DCS 2.9.34 a survivor who has boarded still exists, where they boarded.
function test_clustered_survivors_are_credited_if_they_boarded()
    local function pickup(self_x, other_x)
        setup({
            { name = "AI Rescue Flight", client = false, units = {
                { name = "AI Huey", x = 150 },
            } },
        }, "1000")
        advance(10)
        local forgotten = {}
        csar_instances[1]._RemoveNameFromDownedPilots = function(_, name)
            forgotten[name] = true
        end
        local helo = units_by_name["AI Huey"]
        fire_event(world_events.S_EVENT_LAND, helo, nil)
        units_by_name["Walkout Pilot #1"].x = self_x
        units_by_name["Other Survivor #1"].x = other_x
        advance(60)
        fire_event(world_events.S_EVENT_TAKEOFF, helo, nil)
        helo.x = 9000
        advance(600)
        table.sort(rescued)
        return table.concat(rescued, " "), forgotten
    end
    local both, forgotten = pickup(148, 152)
    check(both == SELF_UUID .. " " .. OTHER_UUID, "both boarded")
    check(
        forgotten["CSAR Walkout Pilot"] and forgotten["CSAR Other Survivor"],
        "Ops.CSAR stops looking for them"
    )
    check(pickup(148, 60) == SELF_UUID, "the one left behind isn't credited")
    check(pickup(5, 152) == OTHER_UUID, "whichever of them it is")
end

-- Rescue flights have two helicopters unless the settings say otherwise.
function test_survivors_are_credited_to_both_helicopters_of_a_flight()
    local function pickup(self_x, other_x, first, second)
        setup({
            { name = "AI Rescue Flight", client = false, units = {
                { name = "Lead", x = 150 },
                { name = "Wingman", x = 200 },
            } },
        }, "1000")
        advance(10)
        fire_event(world_events.S_EVENT_LAND, units_by_name["Lead"], nil)
        advance(15)
        fire_event(world_events.S_EVENT_LAND, units_by_name["Wingman"], nil)
        units_by_name["Walkout Pilot #1"].x = self_x
        units_by_name["Other Survivor #1"].x = other_x
        advance(60)
        for _, name in ipairs({ first, second }) do
            fire_event(world_events.S_EVENT_TAKEOFF, units_by_name[name], nil)
            units_by_name[name].x = 9000
            advance(10)
        end
        table.sort(rescued)
        return table.concat(rescued, " ")
    end
    local both = SELF_UUID .. " " .. OTHER_UUID
    for _, order in ipairs({ { "Lead", "Wingman" }, { "Wingman", "Lead" } }) do
        local first, second = order[1], order[2]
        check(pickup(148, 152, first, second) == both, "both with the lead")
        check(pickup(148, 202, first, second) == both, "one with each")
        check(pickup(148, 60, first, second) == SELF_UUID, "one left behind")
        check(pickup(60, 148, first, second) == OTHER_UUID, "the other one, with the lead")
        check(pickup(60, 198, first, second) == OTHER_UUID, "or with the wingman")
        check(pickup(60, 60, first, second) == SELF_UUID, "nobody was seen aboard")
    end
end

function test_a_pickup_counts_when_the_wingman_does_not_stay()
    for _, fate in ipairs({ "leaves", "destroyed" }) do
        setup({
            { name = "AI Rescue Flight", client = false, units = {
                { name = "Lead", x = 150 },
                { name = "Wingman", x = 200 },
            } },
        }, "1000")
        advance(10)
        local lead, wingman = units_by_name["Lead"], units_by_name["Wingman"]
        fire_event(world_events.S_EVENT_LAND, lead, nil)
        advance(80)
        units_by_name["Walkout Pilot #1"].x = 110
        fire_event(world_events.S_EVENT_LAND, wingman, nil)
        advance(10)
        fire_event(world_events.S_EVENT_TAKEOFF, lead, nil)
        check(#rescued == 0, "the wingman may have them")
        if fate == "leaves" then
            fire_event(world_events.S_EVENT_TAKEOFF, wingman, nil)
        else
            wingman.alive = false
        end
        advance(20)
        check(#rescued == 1 and rescued[1] == SELF_UUID, "credited: " .. fate)
    end
end

function test_a_survivor_who_crosses_the_cluster_on_foot_is_not_credited_yet()
    setup({
        { name = "AI Rescue Flight", client = false, units = {
            { name = "AI Huey", x = 500 },
        } },
    }, "1000")
    advance(10)
    units_by_name["Walkout Pilot #1"].x = 400
    advance(10)
    check(#rescued == 0, "still walking")
end

local function main()
    test_clustered_survivors_are_credited_if_they_boarded()
    test_survivors_are_credited_to_both_helicopters_of_a_flight()
    test_a_pickup_counts_when_the_wingman_does_not_stay()
    test_a_survivor_who_crosses_the_cluster_on_foot_is_not_credited_yet()
    test_walked_out_pilot_is_not_credited_to_their_parked_aircraft()
    test_another_occupied_aircraft_still_recovers_them()
    test_genuine_ai_rescue_is_still_credited()
    test_empty_client_landing_and_takeoff_do_not_credit_a_rescue()
    test_ai_lz_pickup_is_still_credited()
    print("opscsar_abandoned_client_test: " .. passed .. " checks passed")
end

main()
