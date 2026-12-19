-- Stub-DCS harness for resources/plugins/base/kicas.lua.
--
-- Drives two KICAS flights through report -> UNSAFE/Safe -> attack -> recall,
-- occupancy loss, and target-death/Winchester termination. Asserts mission-flow
-- invariants directly so an empty DCS task queue can never masquerade as
-- success. Usage: lua kicas_harness.lua <kicas.lua>

local script_path = arg[1] or error("usage: kicas_harness.lua <kicas.lua>")

STUB_TIME = 100
local unit_registry = {}
local user_flags = {}
local messages = {}
local menu_commands = {}
local task_pushes = {}
local recon_callbacks = nil
local audio_phrases = {}
recon_kicas_audio = {
    exchange = function(first, second)
        audio_phrases[#audio_phrases + 1] = { first = first, second = second }
        return true
    end,
    clearance_lines = function(aircraft_callsign, affirmative)
        return { role = "aircraft", fragments = { aircraft_callsign, affirmative and "affirmative" or "negative" } },
            { role = "warden", fragments = { "warden", "dash" } }
    end,
    destruction_lines = function(aircraft_callsign, flight_callsign)
        local aircraft_fragment = aircraft_callsign == "Slot Two Callsign"
            and aircraft_callsign or "targets_destroyed_resuming_search"
        local warden_fragment = aircraft_callsign == "Slot Two Callsign"
            and flight_callsign or "warden"
        return { role = "aircraft", fragments = { aircraft_fragment } },
            { role = "warden", fragments = { warden_fragment, "dash", "copy_good_work" } }
    end,
    collateral_lines = function(flight_callsign, aircraft_callsign)
        return { role = "aircraft", fragments = { flight_callsign, "dash", "abort_collateral_damage_incurred" } },
            { role = "warden", fragments = { aircraft_callsign, "dash", "copy_aborting_targets" } }
    end,
}

local function make_unit(name, id, player)
    local unit = {
        _name = name,
        _id = id,
        _player = player,
        _exists = true,
        _ammo = {},
        _controller = { _tasks = {}, _has_task = false },
    }
    function unit:isExist() return self._exists end
    function unit:getName() return self._name end
    function unit:getID() return self._id end
    function unit:getPlayerName() return self._player end
    function unit:getController() return self._controller end
    function unit:getAmmo() return self._ammo end
    function unit._controller:pushTask(task)
        self._tasks[#self._tasks + 1] = task
        task_pushes[#task_pushes + 1] = { unit = name, task = task }
        self._has_task = true
    end
    function unit._controller:getHasTask() return self._has_task end
    unit_registry[name] = unit
    return unit
end

local human1 = make_unit("KICAS 1-1", 1, "Pilot One")
local ai1 = make_unit("KICAS 1-2", 2, nil)
local human2 = make_unit("KICAS 2-1", 3, "Pilot Two")
local ai2 = make_unit("KICAS 2-2", 4, nil)
local aaa = make_unit("AAA target", 101, nil)
local aaa_sibling = make_unit("AAA unseen sibling", 105, nil)
local aaa_unknown = make_unit("AAA unidentified", 106, nil)
local sam = make_unit("SAM target", 102, nil)
local armor = make_unit("Armor target", 103, nil)
local building = make_unit("Building", 104, nil)
local identity_slot1 = make_unit("KICAS identity 1-1", 5, nil)
local identity_slot2 = make_unit("KICAS identity 1-2", 6, "Slot Two Pilot")
local identity_ai = make_unit("KICAS identity 1-3", 7, nil)
local identity_target = make_unit("Identity target", 107, nil)
local identity_target_two = make_unit("Identity target two", 108, nil)

Unit = { getByName = function(name) return unit_registry[name] end }
Weapon = {
    Category = { SHELL = 1, ROCKET = 2, BOMB = 3, MISSILE = 4 },
    MissileCategory = { AAM = 10, AGM = 11 },
}
trigger = { action = { setUserFlag = function(name, value)
    user_flags[name] = value
end } }
missionCommands = {
    addSubMenuForGroup = function(group_id, label)
        return "root-" .. tostring(group_id) .. "-" .. label
    end,
    addCommandForGroup = function(group_id, label, _root, fn)
        local token = "cmd-" .. tostring(group_id) .. "-" .. label .. "-" .. tostring(#menu_commands + 1)
        menu_commands[token] = { group = group_id, label = label, fn = fn }
        return token
    end,
    removeItemForGroup = function(group_id, _token)
        for token, item in pairs(menu_commands) do
            if item.group == group_id then menu_commands[token] = nil end
        end
    end,
}
mist = {
    Logger = { new = function() return { info = function() end, warn = function() end } end },
    message = { add = function(message) messages[#messages + 1] = message end },
}
timer = { getTime = function() return STUB_TIME end }
recon_reporting = {
    register_callbacks = function(callbacks) recon_callbacks = callbacks end,
}

dead_events = {}
crash_events = {}
unit_lost_events = {}
kill_events = {}

dcsRetribution = {
    ReconReporting = {
        Sites = {
            { uuid = "site-aaa", units = {
                { name = "AAA target", id = "101", type = "ZSU", threatClass = "aaa" },
                { name = "AAA unseen sibling", id = "105", type = "ZSU", threatClass = "aaa" },
                { name = "AAA unidentified", id = "106", type = "ZSU", threatClass = "aaa" },
                { name = "Building", id = "104", type = "Building", threatClass = "other" },
            } },
            { uuid = "site-sam", units = {
                { name = "SAM target", id = "102", type = "SA-8", threatClass = "sam" },
                { name = "Armor target", id = "103", type = "T-72", threatClass = "armor" },
            } },
            { uuid = "site-identity", units = {
                { name = "Identity target", id = "107", unitId = "107", type = "SA-8", threatClass = "sam" },
            } },
            { uuid = "site-identity-two", units = {
                { name = "Identity target two", id = "108", unitId = "108", type = "SA-8", threatClass = "sam" },
            } },
        },
        Flights = {
            { groupId = "41", name = "KICAS 1", role = "KICAS", units = {
                { name = "KICAS 1-1", client = "true", callsign = "Red One" },
                { name = "KICAS 1-2", client = "false" },
            } },
            { groupId = "42", name = "KICAS 2", role = "KICAS", units = {
                { name = "KICAS 2-1", client = "true" },
                { name = "KICAS 2-2", client = "false" },
            } },
            { groupId = "44", name = "KICAS Identity Flight", aircraftCallsign = "Flight Callsign", role = "KICAS", units = {
                { name = "KICAS identity 1-1", client = "true", callsign = "Slot One Callsign" },
                { name = "KICAS identity 1-2", client = "true", callsign = "Slot Two Callsign" },
                { name = "KICAS identity 1-3", client = "false" },
            } },
            { groupId = "43", name = "Recon 1", role = "Recon", units = {
                { name = "KICAS 2-1", client = "true" },
            } },
        },
    },
}

dofile(script_path)
assert(type(kicas) == "table", "KICAS runtime not loaded")
assert(type(recon_callbacks) == "table", "report callbacks not registered")
assert(kicas._audio == recon_kicas_audio.exchange, "audio callback not registered")
assert(kicas._flights[41] ~= nil and kicas._flights[42] ~= nil)
assert(kicas._flights[43] == nil, "Recon role must not get KICAS state")

-- A report in group 41 creates a clearance prompt only for that flight.
recon_callbacks.on_report_submitted(41, "KICAS 1", "site-aaa",
    { ["AAA target"] = true, ["AAA unidentified"] = true },
    { ["AAA target"] = true })
assert(kicas._unit_sites["AAA target"] == "site-aaa")
assert(kicas._unit_sites["AAA unseen sibling"] == "site-aaa")
assert(kicas._unit_sites["AAA unidentified"] == "site-aaa")
assert(kicas._unit_sites["Building"] == nil)
assert(kicas._flights[41].clearances["site-aaa"] == "unanswered")
assert(kicas._flights[42].clearances["site-aaa"] == nil, "cross-group clearance leak")
assert(#audio_phrases == 0, "report combat callback must not duplicate ID04 audio")

-- An unidentified-only report gets no clearance prompt or target menu.
recon_callbacks.on_report_submitted(42, "KICAS 2", "site-aaa",
    { ["AAA unidentified"] = true }, {})
assert(kicas._flights[42].clearances["site-aaa"] == "unanswered")
-- No legacy report-only HUD chatter: state and menu assertions below are authoritative.
for _, command in pairs(menu_commands) do
    assert(command.group ~= 42, "unidentified-only report created target menu")
end

local function task_flag_for(unit_name, occurrence)
    local seen = 0
    for _, pushed in ipairs(task_pushes) do
        if pushed.unit == unit_name then
            seen = seen + 1
            if seen == occurrence then
                return pushed.task.params.stopCondition.userFlag
            end
        end
    end
    error("no pushed task for " .. unit_name .. " occurrence " .. tostring(occurrence))
end

local function find_command(group, text)
    for _, command in pairs(menu_commands) do
        if command.group == group and string.find(command.label, text, 1, true) then
            return command
        end
    end
    return nil
end

local unsafe = find_command(41, "UNSAFE")
assert(unsafe, "UNSAFE option missing")
unsafe.fn()
assert(kicas._flights[41].clearances["site-aaa"] == "unsafe")
assert(#task_pushes == 0, "UNSAFE must not task wingmen")
local audio_after_unsafe = #audio_phrases
unsafe.fn()
assert(#audio_phrases == audio_after_unsafe, "repeated UNSAFE must not replay audio")

local safe = find_command(41, "SAFE - cleared")
assert(safe, "SAFE reassessment option missing")
safe.fn()
assert(kicas._flights[41].clearances["site-aaa"] == "safe")
assert(#task_pushes == 0, "SAFE judgment alone must not task wingmen")
local audio_after_safe = #audio_phrases
safe.fn()
assert(#audio_phrases == audio_after_safe, "repeated SAFE must not replay audio")
assert(find_command(41, "Engage AAA (ZSU)") ~= nil, "reported identified threat missing")
assert(find_command(41, "AAA unidentified") == nil, "unknown label leaked into target menu")
assert(find_command(41, "AAA unseen sibling") == nil, "unseen sibling leaked into menu")
kicas.on_engage_pressed(41, "site-aaa", "AAA unseen sibling")
assert(#task_pushes == 0, "forged order tasked an unseen sibling")

-- If the only AI member has become human, no attack is issued to that unit.
ai1._player = "Rejoined Pilot"
assert(kicas.on_engage_pressed(41, "site-aaa", "AAA target") == nil)
assert(#task_pushes == 0, "human-controlled member was tasked")
ai1._player = nil

-- Exact mapped target and participating flight's AI only.
local engage = find_command(41, "Engage AAA")
assert(engage, "eligible AAA engage option missing")
local stale_engage = engage.fn
engage.fn()
assert(#task_pushes == 1, "expected one AI wingman task")
assert(task_pushes[1].unit == "KICAS 1-2", "wrong flight/member was tasked")
local wrapped = task_pushes[1].task
assert(wrapped.id == "ControlledTask")
assert(wrapped.params.task.id == "AttackUnit")
assert(wrapped.params.task.params.unitId == 101)
assert(type(wrapped.params.stopCondition.userFlag) == "string")
assert(wrapped.params.stopCondition.userFlagValue == true)
local attack_flag = task_flag_for("KICAS 1-2", 1)
assert(attack_flag == wrapped.params.stopCondition.userFlag)
assert(recon_callbacks.should_skip_ai_detection("KICAS 1-2") == true)
assert(recon_callbacks.should_skip_ai_detection("KICAS 1-1") == false)
assert(recon_callbacks.should_skip_ai_detection("KICAS 2-2") == false)
assert(kicas._flights[42].attack == nil, "cross-group attack leak")

-- If the only tasked member becomes human-controlled, stop its own task and
-- end the attack rather than allowing scripted authority to persist.
local human_change_flag = wrapped.params.stopCondition.userFlag
ai1._player = "Pilot takes control"
kicas.tick()
assert(user_flags[human_change_flag] == true, "human-converted unit task was not stopped")
assert(kicas._flights[41].attack == nil, "attack persisted with no AI wingmen")
assert(recon_callbacks.should_skip_ai_detection("KICAS 1-2") == false)
ai1._player = nil
kicas.on_engage_pressed(41, "site-aaa", "AAA target")
assert(#task_pushes == 2, "fresh engage after AI return was not accepted")
local reengage_flag = task_flag_for("KICAS 1-2", 2)

-- Remember an unrelated native task / queue state. KICAS cancellation may set
-- only its own stop flag and must never pop/reset the unrelated task.
ai1._controller._has_task = true
local recall = find_command(41, "Recall wingmen")
assert(recall, "recall option missing")
recall.fn()
assert(user_flags[reengage_flag] == true, "recall did not set own task stop flag")
assert(ai1._controller._has_task == true, "task liveness was mutated")
assert(#ai1._controller._tasks == 2, "script must not pop/reset task stack")
assert(kicas._flights[41].attack == nil)
assert(kicas._flights[41].clearances["site-aaa"] == "unanswered")
-- Old engage callback is stale after recall and cannot replay the attack.
stale_engage()
assert(#task_pushes == 2, "stale menu callback replayed a recalled attack")

-- Reassess + engage again, then flight abandonment must only cancel this flight.
kicas.on_safe_pressed(41, "site-aaa")
kicas.on_engage_pressed(41, "site-aaa", "AAA target")
local second_flag = task_flag_for("KICAS 1-2", 3)
recon_callbacks.on_flight_abandoned(41, "KICAS 1")
assert(user_flags[second_flag] == true, "abandon did not set own flag")
assert(kicas._flights[41].attack == nil and kicas._flights[41].clearances["site-aaa"] == "unanswered")
assert(kicas._flights[42].attack == nil, "abandon affected another flight")
recon_callbacks.on_flight_resumed(41, "KICAS 1")
assert(kicas._flights[41].attack == nil, "rejoin replayed canceled attack")
assert(kicas._flights[41].clearances["site-aaa"] == "unanswered", "rejoin must require fresh clearance")

-- An empty task queue is NOT completion. The target is alive, so tick must not
-- set the stop flag or claim success; getHasTask is not consulted.
recon_callbacks.on_report_submitted(42, "KICAS 2", "site-sam",
    { ["SAM target"] = true, ["Armor target"] = true },
    { ["SAM target"] = true, ["Armor target"] = true })
kicas.on_safe_pressed(42, "site-sam")
ai2._ammo = { { count = 2, desc = { category = Weapon.Category.ROCKET } } }
kicas.on_engage_pressed(42, "site-sam", "SAM target")
local third_flag = task_flag_for("KICAS 2-2", 1)
ai2._controller._has_task = false
kicas.tick()
assert(kicas._flights[42].attack ~= nil, "empty queue falsely completed attack")
assert(user_flags[third_flag] ~= true, "empty queue set completion flag")

-- Exact target death evidence ends the bounded attack and sets its flag.
local messages_before_first_death = #messages
dead_events[#dead_events + 1] = "SAM target"
kicas.tick()
assert(kicas._flights[42].attack == nil, "target death did not end attack")
assert(user_flags[third_flag] == true, "target death did not set task flag")
assert(user_flags[second_flag] == true, "other flight own flag changed unexpectedly")
assert(audio_phrases[#audio_phrases].first.fragments[1] == "targets_destroyed_resuming_search", "successful completion should play destruction audio")
assert(#messages == messages_before_first_death, "attack completion must not add HUD chatter")

-- A distinct later attack on the same flight emits exactly one additional ID11.
local audio_count_after_first_death = #audio_phrases
auto_target = "Armor target"
kicas.on_engage_pressed(42, "site-sam", auto_target)
assert(kicas._flights[42].attack ~= nil, "second distinct attack was not accepted")
dead_events[#dead_events + 1] = auto_target
kicas.tick()
assert(kicas._flights[42].attack == nil, "second target death did not end attack")
assert(#audio_phrases == audio_count_after_first_death + 1, "second target death must add exactly one ID11")
kicas.tick()
assert(#audio_phrases == audio_count_after_first_death + 1, "idle poll duplicated ID11")

-- All eligible threat options disappear when their targets die; non-threat
-- building metadata was excluded from the attackable map from the start.
dead_events[#dead_events + 1] = "AAA target"
dead_events[#dead_events + 1] = "Armor target"
kicas.tick()
assert(kicas._unit_sites["Building"] == nil, "non-threat building became attackable")
assert(find_command(41, "Engage AAA") == nil)
assert(find_command(42, "Engage ARMOR") == nil)

-- Winchester classification excludes guns/shells and AAMs while retaining
-- rockets, bombs and non-AAM missiles as relevant ground stores.
local classify = kicas._test_relevant_ground_stores
assert(type(classify) == "function", "test seam for store classification missing")
local ammo_unit = make_unit("Ammo tester", 900, nil)
ammo_unit._ammo = {
    { count = 200, desc = { category = Weapon.Category.SHELL } },
    { count = 2, desc = { category = Weapon.Category.MISSILE, missileCategory = Weapon.MissileCategory.AAM } },
    { count = 3, desc = { category = Weapon.Category.ROCKET } },
    { count = 1, desc = { category = Weapon.Category.MISSILE, missileCategory = Weapon.MissileCategory.AGM } },
    { count = 0, desc = { category = Weapon.Category.BOMB } },
}
assert(classify(ammo_unit) == 4, "store filter must count rockets + non-AAM missiles only")
ammo_unit._ammo = {
    { count = 100, desc = { category = Weapon.Category.SHELL } },
    { count = 4, desc = { category = Weapon.Category.MISSILE, missileCategory = Weapon.MissileCategory.AAM } },
}
assert(classify(ammo_unit) == 0, "guns/AAMs must not prevent Winchester")

-- Focused multi-client identity scenario: slot 1 starts empty and slot 2 is
-- occupied. All transitions use the production callback/handler wiring; this
-- harness deliberately does not call an audio or menu builder directly.
recon_callbacks.on_report_submitted(44, "KICAS Identity Flight", "site-identity",
    { ["Identity target"] = true }, { ["Identity target"] = true })
kicas.on_safe_pressed(44, "site-identity")
kicas.on_engage_pressed(44, "site-identity", "Identity target")
assert(kicas._flights[44].attack ~= nil, "identity attack was not created")
assert(kicas._flights[44].attack.aircraft_callsign == "Slot Two Callsign",
    "new attack did not capture slot 2 callsign")

-- While the attack is active, ID15 uses the current first occupied serialized
-- client slot and the flight callsign, and repeated callback delivery is once.
local identity_audio_before_collateral = #audio_phrases
kicas.on_collateral(44)
assert(#audio_phrases == identity_audio_before_collateral + 1,
    "active collateral notification was not emitted once")
local collateral_audio = audio_phrases[#audio_phrases]
assert(collateral_audio.first.fragments[1] == "KICAS Identity Flight",
    "ID15 did not use the flight callsign: " .. tostring(collateral_audio.first.fragments[1]))
assert(collateral_audio.second.fragments[1] == "Slot Two Callsign",
    "ID15 did not use current occupied slot 2 callsign: " .. tostring(collateral_audio.second.fragments[1]))
kicas.on_collateral(44)
assert(#audio_phrases == identity_audio_before_collateral + 1,
    "duplicate ID15 callback emitted another exchange")

-- Completion must use the callsign captured at attack creation, even after
-- occupancy changes, and must emit ID11 once.
identity_slot2._player = nil
identity_slot1._player = "Slot One Pilot"
local identity_audio_before_completion = #audio_phrases
dead_events[#dead_events + 1] = "Identity target"
kicas.tick()
assert(kicas._flights[44].attack == nil, "identity attack did not complete")
assert(#audio_phrases == identity_audio_before_completion + 1,
    "ID11 completion exchange was not emitted once")
local completion_audio = audio_phrases[#audio_phrases]
assert(completion_audio.first.fragments[1] == "Slot Two Callsign",
    "ID11 did not retain the captured slot 2 callsign: " .. tostring(completion_audio.first.fragments[1]))
assert(completion_audio.second.fragments[1] == "KICAS Identity Flight",
    "ID11 did not use the flight callsign")
kicas.tick()
assert(#audio_phrases == identity_audio_before_completion + 1,
    "idle tick duplicated ID11")

-- With both client slots occupied, serialized slot 1 is the first occupied
-- identity used by the production clearance callback.
identity_slot2._player = "Slot Two Pilot Again"
recon_callbacks.on_report_submitted(44, "KICAS Identity Flight", "site-identity-two",
    { ["Identity target two"] = true }, { ["Identity target two"] = true })
local identity_audio_before_both_occupied = #audio_phrases
kicas.on_safe_pressed(44, "site-identity-two")
assert(#audio_phrases == identity_audio_before_both_occupied + 1,
    "both-occupied clearance exchange was not emitted")
local both_occupied_audio = audio_phrases[#audio_phrases]
assert(both_occupied_audio.first.fragments[1] == "Slot One Callsign",
    "both-occupied selection did not use serialized slot 1 callsign")
assert(both_occupied_audio.first.fragments[2] == "affirmative",
    "clearance exchange aircraft line missing")
assert(both_occupied_audio.second.fragments[1] == "warden",
    "clearance exchange warden line missing")

print("KICAS-HARNESS-OK")
