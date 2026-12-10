-- Deterministic policy and registered-event checks for collateral.lua.
local script_path = arg[1] or error("usage: collateral_harness.lua <collateral.lua>")
world = {
    event = { S_EVENT_HIT = 1, S_EVENT_KILL = 2, S_EVENT_DEAD = 3 },
    addEventHandler = function(handler) world.handler = handler end,
}
local now = 0
timer = { getTime = function() return now end }
local function object(name, id, attributes)
    return {
        getName = function() return name end,
        getID = function() return id end,
        getDesc = function() return { attributes = attributes or {} } end,
    }
end
local building = object("Terrain building", 100, { Buildings = true })
local fence = object("Fence", 101, { Fences = true })
local vegetation = object("Tree", 104, { Trees = true })
local enemy_building = object("Enemy selected scenery", 102, { Buildings = true })
local neutral_building = object("Neutral asset", 103, {})
local kicas = object("KICAS actor", 10)
local kicas2 = object("KICAS actor 2", 12)
local strike = object("Strike actor", 11)
dofile(script_path)
local metadata = {
    flightRoleByUnit = {
        { name = "KICAS actor", role = "KICAS", groupId = "55" },
        { name = "KICAS actor 2", role = "KICAS", groupId = "56" },
    },
    neutralAssets = { "Neutral asset" },
    opposingScenery = { "Enemy selected scenery" },
}
assert(collateral.initialize(metadata), "initializer did not register")
assert(world.handler == collateral and type(world.handler.onEvent) == "function",
    "registered DCS handler lacks onEvent")
local reprimands = {}
local function event(id, target, actor, time)
    return { id = id, target = target, initiator = actor, time = time }
end
local function dispatch(id, target, actor, time)
    world.handler:onEvent(event(id, target, actor, time))
end

-- Actual registered dispatch, DEAD.initiator victim, latest-hit inference at
-- exactly 120 seconds, and evidence fields consumed by Python.
now = 121
dispatch(1, building, kicas, 1)
dispatch(3, nil, building, 121)
local row = collateral.writer().results[1]
assert(row.victim_id == "100" and row.attribution == "inferred")
assert(row.hits[1].occurred_at == 1 and row.hits[1].flight_role == "KICAS")
assert(#reprimands == 0, "writer issued a premature reprimand")
collateral.poll()
row = collateral.writer().results[1]
assert(row.attribution == "inferred" and row.actor == "KICAS actor")
assert(row.group_id == "55")

-- An unknown later hit is preserved as latest evidence and prevents inference.
local unknown_building = object("Unknown actor building", 105, { Buildings = true })
dispatch(1, unknown_building, kicas, 200)
dispatch(1, unknown_building, nil, 219)
dispatch(3, nil, unknown_building, 220)
collateral.poll()
row = collateral.writer().results[2]
assert(row.attribution == "unattributed" and #row.hits == 2)
assert(row.hits[2].actor == nil and row.hits[2].flight_role == nil)

-- Tied distinct actors are conflicting. A later known non-KICAS KILL overrides
-- earlier KICAS evidence directly.
local tied = object("Tied building", 106, { Buildings = true })
dispatch(1, tied, kicas, 300)
dispatch(1, tied, kicas2, 300)
dispatch(3, nil, tied, 301)
collateral.poll()
assert(collateral.writer().results[3].attribution == "unattributed")
local override = object("Override building", 107, { Buildings = true })
dispatch(1, override, kicas, 400)
dispatch(2, override, strike, 401)
collateral.poll()
row = collateral.writer().results[4]
assert(row.attribution == "unattributed" and row.direct_killer == "Strike actor")
assert(row.direct_killer_role == nil)

-- Evidence older than 120 seconds expires; exact opposing names exclude only
-- selected opposing scenery, not everything in a zone. Non-buildings are ignored.
local expired = object("Expired building", 108, { Buildings = true })
dispatch(1, expired, kicas, 500)
dispatch(3, nil, expired, 620.001)
collateral.poll()
assert(collateral.writer().results[5].attribution == "unattributed")
dispatch(1, fence, kicas, 700)
dispatch(2, vegetation, kicas, 701)
dispatch(2, enemy_building, kicas, 702)
assert(#collateral.writer().results == 5)

-- Explicit neutral campaign asset takes precedence over terrain metadata.
local reprimands = {}
collateral.set_reprimand_handler(function(group_id, report)
    reprimands[#reprimands + 1] = { group_id, report.victim_id }
end)
dispatch(2, neutral_building, kicas, 710)
collateral.poll()
assert(#reprimands == 1 and reprimands[1][1] == "55")
collateral.poll()
assert(#reprimands == 1, "poll repeated the reprimand")

print("COLLATERAL-HARNESS-OK")
