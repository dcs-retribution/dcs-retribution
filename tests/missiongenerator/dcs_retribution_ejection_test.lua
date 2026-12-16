-- Standalone unit tests for the ejection bookkeeping in
-- resources/plugins/base/dcs_retribution.lua: the real onEvent handler under
-- stubbed DCS globals, in the same style as opscsar_dynamic_survivor_test.lua.
--
-- Covers: a parachute touchdown refines its own ejection's recorded position
-- (initial ejection point -> final touchdown), and unrelated concurrent
-- ejections are not cross-attributed no matter which chute lands first -- the
-- touchdown goes to the un-landed ejection it is closest to. A touchdown with
-- nothing left to attribute changes nothing, so the survivor stays usable at
-- the recorded ejection position.
--
-- Run with lupa from the repository root:
--   python -c "from lupa import LuaRuntime; LuaRuntime(unpack_returned_tuples=True).execute(open('tests/missiongenerator/dcs_retribution_ejection_test.lua').read())"
-- or directly: lua tests/missiongenerator/dcs_retribution_ejection_test.lua

local SCRIPT = os.getenv("DCS_RETRIBUTION_SCRIPT")
    or "resources/plugins/base/dcs_retribution.lua"

-- Mission time handed to the script through the timer stub, driven by hand so
-- expiry behaviour can be tested.
local clock = 0

local world_events = {
    S_EVENT_CRASH = 1,
    S_EVENT_DEAD = 2,
    S_EVENT_EJECTION = 3,
    S_EVENT_KILL = 4,
    S_EVENT_LANDING_AFTER_EJECTION = 5,
    S_EVENT_MISSION_END = 6,
    S_EVENT_UNIT_LOST = 7,
}

-- The handler dcs_retribution.lua registers with mist, and the scheduled
-- write ticks (driven by hand so nothing runs on its own).
local state_handler
local scheduled

local function setup()
    clock = 0
    state_handler = nil
    scheduled = {}

    mist = {
        Logger = {
            new = function()
                return {
                    info = function() end,
                    error = function() end,
                    warn = function() end,
                }
            end,
        },
        message = { add = function() end },
        scheduleFunction = function(fn, args, at)
            scheduled[#scheduled + 1] = { fn = fn, at = at }
        end,
        addEventHandler = function(handler)
            state_handler = handler
        end,
        getHeading = function()
            return 0
        end,
        DBs = { groupsById = {} },
    }
    -- write_state calls json:encode(game_state); the content is irrelevant.
    json = {
        encode = function(_, _state)
            return "{}"
        end,
    }
    timer = {
        getTime = function()
            return clock
        end,
        scheduleFunction = function(fn, args, at)
            scheduled[#scheduled + 1] = { fn = fn, at = at }
        end,
    }
    world = { event = world_events }
    land = { getHeight = function()
        return 0
    end }
    env = { info = function() end, warning = function() end, error = function() end }
    trigger = { action = { outText = function() end, smoke = function() end } }
    -- No disk writes: every io.open gets a fake file handle.
    local fake_file = {
        write = function() end,
        close = function() end,
        flush = function() end,
    }
    io = {
        open = function()
            return fake_file
        end,
    }

    assert(loadfile(SCRIPT))()
    assert(state_handler ~= nil, "dcs_retribution.lua registered no event handler")
end

local function fire(event)
    -- dcs_retribution.lua registers a bare onEvent function with mist.
    state_handler(event)
end

-- S_EVENT_EJECTION: initiator is the aircraft; only its name and position at
-- the moment of ejection are observable.
local function ejection_event(name, x, z, coalition)
    return {
        id = world_events.S_EVENT_EJECTION,
        initiator = {
            name = name,
            getName = function(self)
                return self.name
            end,
            getPosition = function()
                return { p = { x = x, y = 0, z = z } }
            end,
            getCoalition = function()
                return coalition
            end,
        },
    }
end

-- S_EVENT_LANDING_AFTER_EJECTION: initiator is the parachutist; its point is
-- where the chute touched down.
local function landing_event(x, z, coalition)
    return {
        id = world_events.S_EVENT_LANDING_AFTER_EJECTION,
        initiator = {
            getPoint = function()
                return { x = x, y = 0, z = z }
            end,
            getCoalition = function()
                return coalition
            end,
        },
    }
end

local passed = 0
local function check(ok, message)
    if not ok then
        error("FAILED: " .. message, 2)
    end
    passed = passed + 1
end

local function record_of(name)
    for _, record in ipairs(ejection_events) do
        if record.unit == name then
            return record
        end
    end
    return nil
end

function test_touchdown_refines_the_ejection_position()
    setup()

    fire(ejection_event("Eagle 1-1", 0, 0))
    fire(landing_event(3000, 800))

    local record = record_of("Eagle 1-1")
    check(record ~= nil, "the ejection was recorded")
    check(
        record.x == 3000 and record.z == 800,
        "the touchdown replaces the ejection point as the survivor's position"
    )
    check(record.landed == true, "the ejection is marked as landed")
end

function test_concurrent_ejections_are_not_cross_attributed()
    for _, order in ipairs({ { "A", "B" }, { "B", "A" } }) do
        setup()

        fire(ejection_event("Eagle 1-1", 0, 0))
        fire(ejection_event("Viper 2-1", 40000, 0))

        if order[1] == "A" then
            fire(landing_event(2500, 400))
            fire(landing_event(41500, -200))
        else
            fire(landing_event(41500, -200))
            fire(landing_event(2500, 400))
        end

        local eagle = record_of("Eagle 1-1")
        local viper = record_of("Viper 2-1")
        check(
            eagle.x == 2500 and eagle.z == 400,
            "Eagle keeps its own touchdown (landed " .. order[1] .. " first)"
        )
        check(
            viper.x == 41500 and viper.z == -200,
            "Viper keeps its own touchdown (landed " .. order[1] .. " first)"
        )
    end
end

function test_touchdown_with_nothing_to_attribute_changes_nothing()
    setup()

    -- No ejections at all: the landing is a no-op.
    fire(landing_event(1000, 1000))
    check(#ejection_events == 0, "a landing with no ejection records nothing")

    -- Two ejections, both already landed: a third landing must not move
    -- either record, so both survivors stay usable where they came down.
    fire(ejection_event("Eagle 1-1", 0, 0))
    fire(landing_event(1000, 0))
    fire(ejection_event("Viper 2-1", 40000, 0))
    fire(landing_event(41000, 0))
    fire(landing_event(20000, 20000))

    check(
        record_of("Eagle 1-1").x == 1000,
        "Eagle's landed record is left alone"
    )
    check(
        record_of("Viper 2-1").x == 41000,
        "Viper's landed record is left alone"
    )
end

function test_a_landing_never_claims_an_already_landed_ejection()
    setup()

    -- One aircraft ejects and its chute lands; another aircraft's landing
    -- event (a second crew member, or a duplicate delivery of the same event)
    -- must not steal the position of the already-settled record. Viper's own
    -- touchdown is kept within a plausible parachute drift of its ejection.
    fire(ejection_event("Eagle 1-1", 0, 0))
    fire(ejection_event("Viper 2-1", 6000, 0))
    fire(landing_event(2000, 0)) -- Eagle's chute
    fire(landing_event(2100, 100)) -- Viper's chute lands near Eagle's

    local eagle = record_of("Eagle 1-1")
    local viper = record_of("Viper 2-1")
    check(eagle.x == 2000 and eagle.z == 0, "Eagle's touchdown stays on Eagle")
    check(
        viper.x == 2100 and viper.z == 100,
        "Viper's touchdown lands on Viper, the closest un-landed ejection"
    )
end

function test_an_opposing_coalition_touchdown_does_not_move_a_friendly_record()
    setup()

    -- A friendly pilot ejects; an enemy parachute comes down right beside the
    -- ejection point. It must not move the friendly record, which stays usable
    -- at its ejection position, and the friendly pilot's own chute must still
    -- refine it afterwards.
    fire(ejection_event("Eagle 1-1", 0, 0, 2))
    fire(landing_event(500, 0, 1))

    local eagle = record_of("Eagle 1-1")
    check(eagle.x == 0 and eagle.z == 0, "the enemy touchdown leaves Eagle's record alone")
    check(eagle.landed == nil, "Eagle's record is still un-landed")

    fire(landing_event(1000, 0, 2))
    check(
        record_of("Eagle 1-1").x == 1000,
        "Eagle's own chute still refines the record afterwards"
    )
end

function test_a_touchdown_beyond_the_drift_radius_changes_nothing()
    setup()

    -- No parachute drifts kilometres past its ejection point; a touchdown
    -- beyond the plausible drift radius is unrelated and must leave the
    -- survivor at the ejection point, with no duplicate or resurrection.
    fire(ejection_event("Eagle 1-1", 0, 0, 2))
    fire(landing_event(6000, 0, 2))

    local eagle = record_of("Eagle 1-1")
    check(
        eagle.x == 0 and eagle.z == 0,
        "a touchdown beyond the drift radius keeps the ejection position"
    )
    check(eagle.landed == nil, "the record is still un-landed after a far touchdown")

    fire(landing_event(1000, 0, 2))
    check(
        record_of("Eagle 1-1").x == 1000,
        "a later close touchdown still refines the record"
    )
end

function test_an_expired_ejection_does_not_steal_a_later_touchdown()
    setup()

    -- A descent older than the maximum is over even if its touchdown was never
    -- seen: the expired record must keep its ejection position and must not
    -- claim a later, unrelated touchdown near its ejection point.
    fire(ejection_event("Eagle 1-1", 0, 0, 2))
    clock = 16 * 60
    fire(ejection_event("Viper 2-1", 5000, 0, 2))
    fire(landing_event(100, 0, 2))

    check(
        record_of("Viper 2-1").x == 100,
        "the touchdown goes to the fresh ejection, not the expired one"
    )
    check(
        record_of("Eagle 1-1").x == 0 and record_of("Eagle 1-1").z == 0,
        "the expired record keeps its ejection position"
    )
end

local function main()
    test_touchdown_refines_the_ejection_position()
    test_concurrent_ejections_are_not_cross_attributed()
    test_touchdown_with_nothing_to_attribute_changes_nothing()
    test_a_landing_never_claims_an_already_landed_ejection()
    test_an_opposing_coalition_touchdown_does_not_move_a_friendly_record()
    test_a_touchdown_beyond_the_drift_radius_changes_nothing()
    test_an_expired_ejection_does_not_steal_a_later_touchdown()
    print("dcs_retribution_ejection_test: " .. passed .. " checks passed")
end

main()
