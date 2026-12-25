-- Standalone unit tests for the per-aircraft F10 menu creation in
-- resources/plugins/base/Moose.lua (CSAR:_AddMedevacMenuItem), in the same
-- style as opscsar_multiclient_test.lua: drive the real function under
-- stubbed MOOSE menu globals.
--
-- Loading the whole Moose.lua is impractical (it is the full MOOSE framework,
-- ~80k lines, and pulls in DCS at load time), so the harness reads the source,
-- extracts exactly the CSAR:_AddMedevacMenuItem function text, and compiles it
-- against a minimal CSAR stand-in plus MENU_GROUP / MENU_GROUP_COMMAND stubs
-- that record every command they are asked to create.
--
-- Covers: a client who joins a shared flight after the first scan (Huey #2
-- crewed first, #1 later) still gets their own labelled commands, already
-- crewed aircraft are not duplicated, a re-slot into a previously uncrewed
-- aircraft gets commands, and the per-unit command variables stay local.
--
-- Run with lupa from the repository root:
--   python -c "from lupa import LuaRuntime; LuaRuntime(unpack_returned_tuples=True).execute(open('tests/missiongenerator/moose_csar_menu_test.lua').read())"
-- or directly: lua tests/missiongenerator/moose_csar_menu_test.lua

local MOOSE_SCRIPT = os.getenv("MOOSE_SCRIPT")
    or "resources/plugins/base/Moose.lua"

local moose_source
do
    local file = assert(io.open(MOOSE_SCRIPT, "r"))
    moose_source = file:read("*a")
    file:close()
end

-- Extract exactly the CSAR:_AddMedevacMenuItem function, bounded by the next
-- CSAR method definition in the source.
local fn_start = assert(
    moose_source:find("function CSAR:_AddMedevacMenuItem()", 1, true),
    "CSAR:_AddMedevacMenuItem not found in Moose.lua"
)
local fn_end = assert(
    moose_source:find("\nfunction CSAR:_GetDistance(", fn_start, true),
    "end of CSAR:_AddMedevacMenuItem not found in Moose.lua"
)
local fn_source = moose_source:sub(fn_start, fn_end - 1)
assert(fn_source:sub(-3) == "end", "extracted function does not end cleanly")

-- Stubbed MOOSE menu surface: record every root menu and command.
local root_menus = {} -- { {group=, name=} }
local commands = {} -- { {group=, label=, path=, unit=, refreshed=} }

MENU_GROUP = {
    New = function(_, group, name)
        local path = { group = group, name = name }
        root_menus[#root_menus + 1] = path
        return path
    end,
}

MENU_GROUP_COMMAND = {
    New = function(_, group, label, path, handler, holder, unit_name)
        local command = {
            group = group,
            label = label,
            path = path,
            unit = unit_name,
            handler = handler,
        }
        function command:Refresh()
            self.refreshed = true
        end
        commands[#commands + 1] = command
        return command
    end,
}

local callsigns_by_name = {}
local groups_by_name = {}
local units_by_name = {}
local flight_group

GROUP = {
    FindByName = function(_, name)
        return groups_by_name[name]
    end,
}

-- Minimal but contract-faithful CSAR stand-in, then the extracted function
-- compiled on top of it (the extraction is `function CSAR:...`, which binds
-- to this table).
CSAR = {
    lid = "",
    coalition = 2,
    topmenuname = "CSAR",
    AllowIRStrobe = false,
    addedTo = {},
    csarUnits = {},
    allheligroupset = {},
    _DisplayActiveSAR = function() end,
    _CheckOnboard = function() end,
    _SignalFlare = function() end,
    _Reqsmoke = function() end,
    _ReqIRStrobe = function() end,
    T = function() end,
    E = function() end,
    _GetSARHeli = function(_, unit_name)
        return units_by_name[unit_name]
    end,
    _GetCustomCallSign = function(_, unit_name)
        return callsigns_by_name[unit_name] or unit_name
    end,
}

local function compile_menu_function()
    local loader = loadstring or load
    assert(loader(fn_source))()
end

-- Group/unit stubs. A group is one DCS flight; each unit is a helicopter in
-- it, crewed or not.
local function make_unit(name, group)
    local unit = {
        name = name,
        group = group,
        alive = true,
        player = false,
    }
    function unit:IsAlive()
        return self.alive
    end
    function unit:IsPlayer()
        return self.player
    end
    function unit:GetName()
        return self.name
    end
    function unit:GetGroup()
        return self.group
    end
    return unit
end

local function make_group(name, unit_list)
    local group = { name = name, units = unit_list }
    function group:GetName()
        return self.name
    end
    function group:GetUnits()
        return self.units
    end
    return group
end

local function setup_flight(units)
    CSAR.addedTo = {}
    CSAR.csarUnits = {}
    CSAR.allheligroupset = { GetSetObjects = function()
        return { flight_group }
    end }
    flight_group = make_group("Huey flight", units)
    for _, unit in ipairs(units) do
        units_by_name[unit:GetName()] = unit
        unit.group = flight_group
    end
    CSAR.allheligroupset.GetSetObjects = function()
        return { flight_group }
    end
    groups_by_name = { ["Huey flight"] = flight_group }
end

local failures = 0

local function check(condition, message)
    if condition then
        print("ok - " .. message)
    else
        failures = failures + 1
        print("FAIL - " .. message)
    end
end

local function commands_for(unit_name)
    local found = 0
    for _, command in ipairs(commands) do
        if command.unit == unit_name then
            found = found + 1
        end
    end
    return found
end

local function labels_for(unit_name)
    local labels = {}
    for _, command in ipairs(commands) do
        if command.unit == unit_name then
            labels[#labels + 1] = command.label
        end
    end
    return labels
end

local function run_scan()
    commands = {}
    root_menus = {}
    CSAR:_AddMedevacMenuItem()
end

-- Case 1: Huey #2 is crewed on the first scan, #1 joins later. #1 must get
-- its own labelled commands on the later scan and #2 must not be duplicated.
do
    callsigns_by_name = {}
    units_by_name = {}
    local huey2 = make_unit("Huey 2", nil)
    local huey1 = make_unit("Huey 1", nil)
    huey2.player = true
    setup_flight({ huey2, huey1 })

    compile_menu_function()

    run_scan()
    check(commands_for("Huey 2") == 4, "first scan gives crewed Huey 2 its four commands")
    check(commands_for("Huey 1") == 0, "first scan gives uncrewed Huey 1 nothing")

    huey1.player = true
    run_scan()
    check(
        commands_for("Huey 1") == 4,
        "later scan gives the late joiner Huey 1 its own four labelled commands"
    )
    for _, label in ipairs(labels_for("Huey 1")) do
        check(
            label:find("(Huey 1)", 1, true) ~= nil,
            "Huey 1's commands are labelled with its aircraft: " .. label
        )
    end
    check(commands_for("Huey 2") == 0, "later scan does not duplicate Huey 2's commands")
end

-- Case 2: a re-slot into a previously uncrewed aircraft gets commands too.
do
    callsigns_by_name = {}
    units_by_name = {}
    local huey2 = make_unit("Huey 2", nil)
    local huey3 = make_unit("Huey 3", nil)
    huey2.player = true
    setup_flight({ huey2, huey3 })

    compile_menu_function()

    run_scan()
    check(commands_for("Huey 3") == 0, "uncrewed Huey 3 gets nothing on the first scan")

    huey3.player = true
    run_scan()
    check(
        commands_for("Huey 3") == 4,
        "re-slotting into the previously uncrewed Huey 3 builds its commands"
    )
end

-- Case 3: each aircraft's commands are bound to that aircraft's unit, and the
-- per-unit command variables stay local (no globals leak into _G).
do
    callsigns_by_name = {}
    units_by_name = {}
    local huey2 = make_unit("Huey 2", nil)
    local huey1 = make_unit("Huey 1", nil)
    huey2.player = true
    setup_flight({ huey2, huey1 })

    compile_menu_function()

    run_scan()
    local bound_first = {}
    for _, command in ipairs(commands) do
        bound_first[command.unit] = (bound_first[command.unit] or 0) + 1
    end
    check(bound_first["Huey 2"] == 4, "Huey 2's commands are bound to the Huey 2 unit")

    huey1.player = true
    run_scan()
    local bound_second = {}
    for _, command in ipairs(commands) do
        bound_second[command.unit] = (bound_second[command.unit] or 0) + 1
    end
    check(bound_second["Huey 1"] == 4, "Huey 1's commands are bound to the Huey 1 unit")

    check(
        _G._rootMenu1 == nil and _G._rootMenu2 == nil
            and _G._rootMenu3 == nil and _G._rootMenu4 == nil,
        "per-unit command variables stay local instead of leaking as globals"
    )
end

if failures > 0 then
    error(failures .. " check(s) failed")
end
print("moose_csar_menu_test: all checks passed")
