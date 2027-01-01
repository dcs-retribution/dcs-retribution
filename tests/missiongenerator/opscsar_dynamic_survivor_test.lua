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
-- Names of the group stubs destroyed by the code under test.
local destroyed_groups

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
    destroyed_groups = {}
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
        NewFromVec3 = function(_, vec3)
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
                    -- A MOOSE GROUP: it has no isExist, unlike a DCS group.
                    IsAlive = function()
                        return true
                    end,
                    Destroy = function()
                        destroyed_groups[#destroyed_groups + 1] = copy.name
                    end,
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

-- Broadcasts a raw DCS event to every handler the plugin registered.
local function fire_event(event)
    for _, handler in ipairs(event_handlers) do
        handler:onEvent(event)
    end
end

-- A raw S_EVENT_EJECTION for the named aircraft at (x, z). opts.grounded
-- models walking out of a parked aircraft (inAir() false).
local function ejection_event(name, x, z, opts)
    opts = opts or {}
    return {
        id = world_events.S_EVENT_EJECTION,
        initiator = {
            name = name,
            inAir = function()
                return opts.grounded ~= true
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

-- A raw S_EVENT_LANDING_AFTER_EJECTION: the initiator is the parachutist, and
-- only its touchdown position is observable. opts.coalition models an
-- opposing side's chute coming down.
local function landing_event(x, z, opts)
    opts = opts or {}
    return {
        id = world_events.S_EVENT_LANDING_AFTER_EJECTION,
        initiator = {
            getPoint = function()
                return { x = x, y = 0, z = z }
            end,
            getCoalition = function()
                return opts.coalition or coalition.side.BLUE
            end,
        },
    }
end

-- Simulates MOOSE's own ejection-path spawn: it calls _AddCsar with the
-- aircraft's identity at the ejection point, which tracks the survivor.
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

local function alive_survivor_count(inst, aircraft_name)
    local count = 0
    for _, pilot in pairs(inst.downedPilots) do
        if pilot.originalUnit == aircraft_name and pilot.alive ~= false then
            count = count + 1
        end
    end
    return count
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

function test_survivor_moves_to_its_touchdown()
    setup()
    local inst = csar_instances[1]

    fire_event(ejection_event("Eagle 1-1", 0, 0))
    moose_spawns_survivor(inst, "Eagle 1-1", 0, 0)
    local initial = survivor_of(inst, "Eagle 1-1")
    check(initial ~= nil and initial.at.x == 0 and initial.at.z == 0,
        "the survivor starts at the ejection point")

    -- The parachute drifts and touches down kilometres away.
    fire_event(landing_event(3000, 800))

    local moved = survivor_of(inst, "Eagle 1-1")
    check(moved ~= nil, "the survivor still exists after the touchdown")
    check(
        moved.at.x == 3000 and moved.at.z == 800,
        "the survivor now stands at the parachute touchdown"
    )
    check(
        moved.typename == "F-15C Eagle" and moved.originalUnit == "Eagle 1-1",
        "the moved survivor keeps the original aircraft's identity"
    )
    check(
        alive_survivor_count(inst, "Eagle 1-1") == 1,
        "the move replaces the survivor instead of duplicating it"
    )
    check(#destroyed_groups == 1 and destroyed_groups[1] == initial.name,
        "the ejection-point survivor was destroyed")
end

function test_landing_order_does_not_cross_attribute()
    for _, order in ipairs({ { "A", "B" }, { "B", "A" } }) do
        setup()
        local inst = csar_instances[1]

        fire_event(ejection_event("Eagle 1-1", 0, 0))
        moose_spawns_survivor(inst, "Eagle 1-1", 0, 0)
        advance(30)
        fire_event(ejection_event("Viper 2-1", 40000, 0, { typename = "F-16C" }))
        moose_spawns_survivor(inst, "Viper 2-1", 40000, 0, "F-16C")
        advance(30)

        local first, second = order[1], order[2]
        if first == "A" then
            fire_event(landing_event(2500, 400))
            fire_event(landing_event(41500, -200))
        else
            fire_event(landing_event(41500, -200))
            fire_event(landing_event(2500, 400))
        end

        local eagle = survivor_of(inst, "Eagle 1-1")
        local viper = survivor_of(inst, "Viper 2-1")
        check(
            eagle ~= nil and eagle.at.x == 2500 and eagle.at.z == 400,
            "Eagle's survivor moved to Eagle's touchdown (landed "
                .. first .. " first)"
        )
        check(
            viper ~= nil and viper.at.x == 41500 and viper.at.z == -200,
            "Viper's survivor moved to Viper's touchdown (landed "
                .. first .. " first)"
        )
        check(
            viper.originalUnit == "Viper 2-1" and viper.typename == "F-16C",
            "Viper's moved survivor keeps Viper's identity"
        )
    end
end

function test_unattributed_touchdown_keeps_the_survivor_usable()
    setup()
    local inst = csar_instances[1]

    -- A landing with no recorded ejection: nothing to align with, nothing to
    -- move or spawn.
    fire_event(landing_event(1000, 1000))
    check(#spawned_tables == 0, "an unattributed touchdown spawns nothing")
    check(#destroyed_groups == 0, "an unattributed touchdown destroys nothing")

    -- A recorded ejection whose survivor MOOSE never spawned (pilot limit,
    -- AI rescues disabled): the touchdown must not create a duplicate either,
    -- and its record is consumed, so it cannot steal a later touchdown.
    fire_event(ejection_event("Eagle 1-1", 0, 0))
    fire_event(landing_event(2000, 500))
    check(#spawned_tables == 0, "no survivor is invented for an unspawned ejection")
    check(#destroyed_groups == 0, "nothing was destroyed either")
    -- A later ejection from a different aircraft near the same spot still
    -- owns its own touchdown despite the stale record's position.
    fire_event(ejection_event("Hornet 3-1", 500, 500, { typename = "F/A-18C" }))
    moose_spawns_survivor(inst, "Hornet 3-1", 500, 500)
    fire_event(landing_event(100, 0))
    local hornet = survivor_of(inst, "Hornet 3-1")
    check(
        hornet ~= nil and hornet.at.x == 100 and hornet.at.z == 0,
        "a consumed record does not steal a later nearby touchdown"
    )

    -- A survivor that was already moved: a later landing event must not
    -- spawn another one for the same ejection.
    local destroyed_before = #destroyed_groups
    moose_spawns_survivor(inst, "Viper 2-1", 50000, 0)
    fire_event(ejection_event("Viper 2-1", 50000, 0))
    fire_event(landing_event(51000, 0))
    fire_event(landing_event(52000, 0))
    check(
        alive_survivor_count(inst, "Viper 2-1") == 1,
        "the claimed ejection is not claimed again by a later landing"
    )
    check(
        #destroyed_groups - destroyed_before == 1,
        "exactly one replacement happened"
    )
end

function test_grounded_walkout_survivor_is_not_moved()
    setup()
    local inst = csar_instances[1]

    -- Walking out of a parked aircraft fires an ejection event too; MOOSE
    -- spawns that survivor at the aircraft itself and it must stay there.
    fire_event(ejection_event("Ground 1-1", 500, 500, { grounded = true }))
    moose_spawns_survivor(inst, "Ground 1-1", 500, 500)
    fire_event(landing_event(600, 600))

    local pilot = survivor_of(inst, "Ground 1-1")
    check(
        pilot ~= nil and pilot.at.x == 500 and pilot.at.z == 500,
        "the grounded walkout survivor stays at the aircraft"
    )
    check(#destroyed_groups == 0, "the grounded walkout survivor was not replaced")
end

function test_same_aircraft_double_ejection_is_recorded_once()
    setup()
    local inst = csar_instances[1]

    -- PilotDead followed by Ejection for the same crew: only one record, so a
    -- single landing can claim it exactly once.
    fire_event(ejection_event("Eagle 1-1", 0, 0))
    advance(2)
    fire_event(ejection_event("Eagle 1-1", 0, 0))
    moose_spawns_survivor(inst, "Eagle 1-1", 0, 0)
    fire_event(landing_event(3000, 0))

    check(
        alive_survivor_count(inst, "Eagle 1-1") == 1,
        "a duplicate ejection record does not duplicate the survivor"
    )
end

function test_opposing_coalition_touchdown_leaves_the_survivor_usable()
    setup()
    local inst = csar_instances[1]

    -- A friendly pilot ejects; an enemy parachute comes down beside the
    -- ejection point. It must not move the friendly survivor, which stays
    -- usable where it was ejected, and the friendly pilot's own chute must
    -- still move them afterwards.
    fire_event(ejection_event("Eagle 1-1", 0, 0))
    moose_spawns_survivor(inst, "Eagle 1-1", 0, 0)
    fire_event(landing_event(500, 0, { coalition = coalition.side.RED }))

    local pilot = survivor_of(inst, "Eagle 1-1")
    check(
        pilot ~= nil and pilot.at.x == 0 and pilot.at.z == 0,
        "the enemy touchdown leaves the survivor at its ejection point"
    )
    check(alive_survivor_count(inst, "Eagle 1-1") == 1, "no duplicate survivor is spawned")
    check(#spawned_tables == 1, "the enemy touchdown spawns nothing new")
    check(#destroyed_groups == 0, "the ejection-point survivor is not destroyed")

    fire_event(landing_event(1000, 0))
    pilot = survivor_of(inst, "Eagle 1-1")
    check(
        pilot ~= nil and pilot.at.x == 1000 and pilot.at.z == 0,
        "the friendly pilot's own chute still moves them"
    )
end

function test_touchdown_beyond_the_drift_radius_keeps_the_survivor_usable()
    setup()
    local inst = csar_instances[1]

    -- No parachute drifts kilometres past its ejection point; a touchdown
    -- beyond the plausible drift radius is unrelated and must leave the
    -- survivor at the ejection point with no duplicate and no resurrection.
    fire_event(ejection_event("Eagle 1-1", 0, 0))
    moose_spawns_survivor(inst, "Eagle 1-1", 0, 0)
    fire_event(landing_event(6000, 0))

    local pilot = survivor_of(inst, "Eagle 1-1")
    check(
        pilot ~= nil and pilot.at.x == 0 and pilot.at.z == 0,
        "the far touchdown leaves the survivor at its ejection point"
    )
    check(alive_survivor_count(inst, "Eagle 1-1") == 1, "no duplicate survivor is spawned")
    check(#destroyed_groups == 0, "the ejection-point survivor is not destroyed")

    fire_event(landing_event(1000, 0))
    pilot = survivor_of(inst, "Eagle 1-1")
    check(
        pilot ~= nil and pilot.at.x == 1000 and pilot.at.z == 0,
        "a later close touchdown still moves the survivor"
    )
end

function test_an_expired_ejection_does_not_steal_a_later_touchdown()
    setup()
    local inst = csar_instances[1]

    -- A descent older than the maximum is over even if its touchdown was never
    -- seen: the expired record must keep its survivor at the ejection point
    -- and must not claim a later, unrelated touchdown near it.
    fire_event(ejection_event("Eagle 1-1", 0, 0))
    moose_spawns_survivor(inst, "Eagle 1-1", 0, 0)
    clock = 16 * 60
    fire_event(ejection_event("Viper 2-1", 5000, 0, { typename = "F-16C" }))
    moose_spawns_survivor(inst, "Viper 2-1", 5000, 0, "F-16C")
    fire_event(landing_event(100, 0))

    local viper = survivor_of(inst, "Viper 2-1")
    check(
        viper ~= nil and viper.at.x == 100 and viper.at.z == 0,
        "the touchdown goes to the fresh ejection, not the expired one"
    )
    local eagle = survivor_of(inst, "Eagle 1-1")
    check(
        eagle ~= nil and eagle.at.x == 0 and eagle.at.z == 0,
        "the expired ejection's survivor stays at its ejection point"
    )
    check(#destroyed_groups == 1, "only the fresh ejection's survivor was replaced")
end

local function main()
    test_dynamic_survivor_spawns_visible_on_map_and_mfd()
    test_pilot_template_stays_hidden_after_the_spawn()
    test_wet_feet_spawns_are_visible_too()
    test_survivor_moves_to_its_touchdown()
    test_landing_order_does_not_cross_attribute()
    test_unattributed_touchdown_keeps_the_survivor_usable()
    test_grounded_walkout_survivor_is_not_moved()
    test_same_aircraft_double_ejection_is_recorded_once()
    test_opposing_coalition_touchdown_leaves_the_survivor_usable()
    test_touchdown_beyond_the_drift_radius_keeps_the_survivor_usable()
    test_an_expired_ejection_does_not_steal_a_later_touchdown()
    print("opscsar_dynamic_survivor_test: " .. passed .. " checks passed")
end

main()
