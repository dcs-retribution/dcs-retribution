-- KICAS runtime clearance and scripted wingman attacks (tk dr-vcrn).
--
-- Runtime half of the KICAS combat slice. Loads after recon_reporting.lua in
-- the base plugin work orders and consumes its callbacks; it never touches
-- reporting state, menus, or the shared event arrays' producers. Campaign-side
-- consequences (collateral attribution, income forfeiture, reprimands) are
-- owned by the Python results processing, not here.
--
-- Metadata injected by mission generation (reportingmetadata.py owner) under
-- dcsRetribution.Kicas:
--
--   Flights = { { groupId = "<dcs group id>", role = "KICAS",
--                 name = "<callsign>",
--                 units = { { name = "<dcs unit name>", client = "true"|"false" } } }, ... }
--   Sites   = { { uuid = "<tgo uuid>",
--                 units = { { name = "<dcs unit name>", id = "<theater unit id>",
--                             type = "<dcs type id>", threatClass = "AAA"|"SAM"|"ARMOR" } } }, ... }
--
-- Only flights whose role is exactly "KICAS" receive clearance menus; Recon
-- flights report but are never offered attack orders. Only site units whose
-- threatClass is one of the eligible classes below ("AAA", "SAM", "ARMOR")
-- are attackable; everything else at the location is never tasked.
--
-- State machine per KICAS flight and reported site:
--   report submitted -> prompt (SAFE/UNSAFE) -> UNSAFE (hold; either command
--   stays available so the player can reassess) -> SAFE -> per-threat engage
--   commands for surviving eligible threats. One active scripted attack per
--   flight at a time; further engage commands are withheld until it ends.
--   The attack ends by target-death evidence, Winchester (no usable relevant
--   ground stores across the wingmen), wingmen loss, or player recall.
--
-- Tasking contract (tk dr-vcrn reviewed delta):
--   - Only currently-AI unit controllers of the participating flight are
--     tasked: each flight member whose Unit.getPlayerName() is nil gets its
--     own controller:pushTask of a ControlledTask wrapping AttackUnit.
--     Humans, client slots, and the group controller are never tasked, and
--     player weapon-release behavior is never touched (no ROE or weapons
--     option changes anywhere in this script).
--   - Every pushed attack carries a fresh string userFlag with
--     userFlagValue = true in its stopCondition. Recall, abandonment,
--     Winchester, and target-death completion each set ONLY this script's own
--     flag for the attack being ended (trigger.action.setUserFlag), letting
--     DCS end the bounded task so the original task stack - route and
--     formation behavior - resumes natively.
--   - This script NEVER calls popTask, resetTask, or setTask, and never
--     infers the controller's current task identity. Task-queue emptiness
--     (getHasTask) is never treated as success: completion requires target
--     death evidence (the shared death event arrays or the target object no
--     longer existing).
--   - Same-flight formation restoration after an ended task is DCS-native
--     behavior; it is accepted in-DCS, not asserted here.
--
-- Recall and rejoin never replay anything automatically: both reset the
-- site's clearance to unanswered, so a fresh SAFE answer and a fresh engage
-- order are required. Winchester/completion keep the SAFE answer - further
-- orders still need explicit engage clicks while any eligible threat survives.
-- Once every eligible threat of a site is gone, its engage (and prompt)
-- options are removed entirely.
--
-- Attack-induced knowledge must not become independent reconnaissance: the
-- reporting runtime asks should_skip_ai_detection(unit_name) for each AI unit,
-- and this script returns true only for a unit currently tasked by KICAS.
--
-- Tick: this script schedules nothing of its own. It registers kicas.tick as
-- the reporting runtime's on_tick callback, using the existing 10 s poll;
-- duplicate polling is deliberately not created. Menus and orders work without
-- the tick; Winchester and target-death checks need it.
--
-- Audio: text messages always go out to the reporting flight's humans. The
-- audio module is loaded before this script, but registration happens only
-- after kicas.register_audio is defined below.

if not dcsRetribution or type(dcsRetribution.ReconReporting) ~= "table" then
    if mist and mist.Logger then
        mist.Logger:new("DCSRetribution", "info"):info(
            "Recon reporting metadata absent; KICAS clearance/attack feature idle this mission")
    end
    return
end

KICAS_ELIGIBLE_THREAT_CLASSES = { AAA = true, SAM = true, ARMOR = true }

-- Threat categories are supplied by ReportingMetadataGenerator as lowercase
-- aaa/sam/armor/other in ReconReporting.Sites; map only the approved targets.

-- Phrase keys handed to the registered audio callback (placeholder wiring
-- point; the text message always accompanies the phrase).
KICAS_AUDIO_PHRASES = {
    clearance_prompt = true,
    clearance_safe = true,
    clearance_unsafe = true,
    attack_ordered = true,
    recall = true,
    attack_complete = true,
    winchester = true,
    wingmen_lost = true,
}

kicas = {
    _flights = {},    -- group id -> KICAS flight state
    _site_index = {}, -- site uuid -> metadata entry
    _unit_sites = {}, -- eligible threat dcs unit name -> site uuid
    _unit_threat = {}, -- dcs unit name -> eligible threat class
    _unit_ids = {},    -- dcs unit name -> runtime DCS unit id for AttackUnit
    _unit_metadata = {}, -- dcs unit name -> shared site metadata entry
    _dead_seen = { dead_events = 0, crash_events = 0, unit_lost_events = 0, kill_events = 0 },
    _dead_names = {}, -- dcs unit name -> true, from the base script's event arrays
    _audio = nil,     -- placeholder callback registered by the audio owner
    _flag_counter = 0,
}

local state = kicas

-- Lua 5.1 (DCS / LuaJIT) provides global `unpack`; 5.2+ moved it to table.unpack.
local unpack_args = table.unpack or unpack

-- Metadata indexing ------------------------------------------------------------
-- LuaData-injected values are Lua strings; numeric fields are converted
-- explicitly (same convention as recon_reporting.lua).

local category_to_threat_class = {
    aaa = "AAA",
    sam = "SAM",
    armor = "ARMOR",
}

for _, site in pairs(dcsRetribution.ReconReporting.Sites or {}) do
    if type(site) == "table" and type(site.uuid) == "string" then
        state._site_index[site.uuid] = site
        for _, unit in pairs(site.units or {}) do
            local threat_class = type(unit) == "table"
                and category_to_threat_class[unit.threatClass]
            if type(unit) == "table" and type(unit.name) == "string" then
                state._unit_metadata[unit.name] = unit
                if threat_class then
                    state._unit_sites[unit.name] = site.uuid
                    state._unit_threat[unit.name] = threat_class
                    -- AttackUnit.params.unitId is the DCS runtime unit ID,
                    -- not the campaign theater-unit ID emitted as `id`.
                    state._unit_ids[unit.name] = tonumber(unit.unitId)
                end
            end
        end
    end
end

for _, flight_meta in ipairs(dcsRetribution.ReconReporting.Flights or {}) do
    if type(flight_meta) == "table"
        and type(flight_meta.groupId) == "string" and tonumber(flight_meta.groupId)
        and flight_meta.role == "KICAS" then
        local group_id = tonumber(flight_meta.groupId)
        local members = {}
        local has_client = false
        for _, unit in ipairs(flight_meta.units or {}) do
            if type(unit) == "table" and type(unit.name) == "string" then
                members[#members + 1] = {
                    name = unit.name,
                    client = unit.client == "true",
                    callsign = unit.callsign,
                }
                if unit.client == "true" then
                    has_client = true
                end
            end
        end
        -- Clearance combat only exists for flights with a player slot (AI-only
        -- KICAS flights are rejected at planning and never registered here).
        if has_client then
            state._flights[group_id] = {
                group_id = group_id,
                name = flight_meta.name or tostring(group_id),
                aircraft_callsign = flight_meta.aircraftCallsign or flight_meta.name or tostring(group_id),
                units = members,
                clearances = {}, -- site uuid -> "unanswered" | "safe" | "unsafe"
                reported_units = {}, -- site uuid -> observed unit names
                attack = nil,    -- active scripted attack record (see below)
            }
        end
    end
end

-- DCS helpers ------------------------------------------------------------------

local function unit_by_name(name)
    local ok, unit = pcall(Unit.getByName, name)
    if ok and unit and type(unit.isExist) == "function" and unit:isExist() then
        return unit
    end
    return nil
end

local function player_name_of(unit)
    local ok, name = pcall(function() return unit:getPlayerName() end)
    if ok then
        return name
    end
    return nil
end

-- Death evidence ---------------------------------------------------------------

-- Consume new entries of the base script's event arrays (global, shared
-- additively, produced by dcs_retribution.lua; this script never writes them).
local event_arrays = { "dead_events", "crash_events", "unit_lost_events", "kill_events" }

local function refresh_dead_names()
    for _, array_name in ipairs(event_arrays) do
        local events = rawget(_G, array_name)
        if type(events) == "table" then
            local seen = state._dead_seen[array_name]
            for i = seen + 1, #events do
                local name = events[i]
                if type(name) == "string" then
                    state._dead_names[name] = true
                end
            end
            state._dead_seen[array_name] = #events
        end
    end
end

-- Target death evidence: exact stable name in the death events, or the unit
-- object no longer existing. No nearest-guess and no life heuristics.
local function target_is_dead(target_name)
    if state._dead_names[target_name] then
        return true
    end
    return unit_by_name(target_name) == nil
end

-- Winchester classification ------------------------------------------------------

-- Relevant usable ground-attack stores: rockets, bombs, and any missile that
-- is not an air-to-air missile. Guns (shell/cannon) and AAMs deliberately do
-- not count. Returns nil when classification is not possible (weapon enums or
-- ammo sampling unavailable) so Winchester can never be declared from missing
-- evidence.
local weapon_enums = nil
local function resolve_weapon_enums()
    if weapon_enums ~= nil then
        return weapon_enums
    end
    local ok = pcall(function()
        weapon_enums = {
            rocket = Weapon.Category.ROCKET,
            bomb = Weapon.Category.BOMB,
            missile = Weapon.Category.MISSILE,
            aam = Weapon.MissileCategory.AAM,
        }
    end)
    if not ok then
        weapon_enums = false
    end
    return weapon_enums
end

local function relevant_ground_stores(unit)
    local enums = resolve_weapon_enums()
    if not enums then
        return nil
    end
    local ok, ammo = pcall(function() return unit:getAmmo() end)
    if not ok or type(ammo) ~= "table" then
        return nil
    end
    local total = 0
    for _, entry in pairs(ammo) do
        if type(entry) == "table" and type(entry.desc) == "table" then
            local count = tonumber(entry.count) or 0
            if count > 0 then
                local category = entry.desc.category
                if category == enums.rocket or category == enums.bomb then
                    total = total + count
                elseif category == enums.missile
                    and entry.desc.missileCategory ~= enums.aam then
                    total = total + count
                end
            end
        end
    end
    return total
end

-- Narrow test seam used only by the stub-DCS fixture; production behavior is
-- exclusively through kicas.tick().
kicas._test_relevant_ground_stores = relevant_ground_stores

-- Messages and audio placeholder --------------------------------------------------

local function flight_player_units(flight)
    local names = {}
    for _, member in pairs(flight.units) do
        if member.client then
            local unit = unit_by_name(member.name)
            if unit and player_name_of(unit) ~= nil then
                names[#names + 1] = member.name
            end
        end
    end
    return names
end

-- Audio is supplied by structured exchange data; text is still sent independently.
local function play_audio(first, second)
    if type(state._audio) == "function" and first and second then
        pcall(state._audio, first, second)
    end
end

local function audio_lines(builder, ...)
    if type(recon_kicas_audio) ~= "table" or type(recon_kicas_audio[builder]) ~= "function" then
        return nil, nil
    end
    return recon_kicas_audio[builder](...)
end

function kicas.register_audio(fn)
    if type(fn) == "function" then
        state._audio = fn
    end
end

local notify

function kicas.reprimand(group_id)
    local flight = state._flights[group_id]
    if flight then
        local player_units = flight_player_units(flight)
        if #player_units > 0 and mist and mist.message and mist.message.add then
            pcall(mist.message.add, {
                text = "Your coalition forfeits all income for this turn.",
                displayTime = 10,
                msgFor = { units = player_units },
            })
        end
    end
end

notify = function(flight, text, phrase)
    play_audio(phrase)
    if not (mist and mist.message and mist.message.add) then
        return
    end
    local player_units = flight_player_units(flight)
    if #player_units > 0 then
        pcall(mist.message.add, {
            text = text,
            displayTime = 10,
            msgFor = { units = player_units },
        })
    end
end

-- Stable short site tag for menu labels (exact identity suffix, no guessing).
local function site_tag(site_uuid)
    return string.sub(site_uuid, -6)
end

-- Threat survival ----------------------------------------------------------------

-- Type label from the site metadata for one unit, or nil.
local function site_unit_type(site_uuid, unit_name)
    local site = state._site_index[site_uuid]
    if not site then
        return nil
    end
    for _, unit in pairs(site.units or {}) do
        if type(unit) == "table" and unit.name == unit_name then
            return unit.type
        end
    end
    return nil
end

-- Surviving eligible threat unit names of a site: metadata-mapped units with
-- an eligible class that have neither death evidence nor a missing object.
local function surviving_threats(site_uuid)
    local survivors = {}
    for unit_name, mapped_site in pairs(state._unit_sites) do
        if mapped_site == site_uuid and not target_is_dead(unit_name) then
            survivors[#survivors + 1] = {
                name = unit_name,
                class = state._unit_threat[unit_name],
                type = site_unit_type(site_uuid, unit_name),
            }
        end
    end
    table.sort(survivors, function(a, b) return a.name < b.name end)
    return survivors
end

local function surviving_reported_threats(flight, site_uuid)
    local threats = {}
    for _, threat in ipairs(surviving_threats(site_uuid)) do
        if flight.reported_units[site_uuid]
            and flight.reported_units[site_uuid][threat.name] then
            threats[#threats + 1] = threat
        end
    end
    return threats
end

-- Menus --------------------------------------------------------------------------

local menu_roots = {}      -- group id -> root menu token
local menu_signatures = {} -- group id -> signature of the currently built menu

local function remove_flight_menu(group_id)
    local root = menu_roots[group_id]
    if root ~= nil then
        pcall(missionCommands.removeItemForGroup, group_id, root)
        menu_roots[group_id] = nil
        menu_signatures[group_id] = nil
    end
end

-- Menu entry set for a flight: prompt/hold entries per site awaiting or
-- holding clearance, engage entries per surviving threat of SAFE sites, and a
-- recall entry while a scripted attack is active.
local function menu_entries(flight)
    local entries = {}
    for site_uuid, clearance in pairs(flight.clearances) do
        local threats = surviving_reported_threats(flight, site_uuid)
        if #threats == 0 then
            -- Nothing strike-eligible survives: no prompt, no engage options.
        elseif clearance == "safe" and flight.attack == nil then
            for _, threat in ipairs(threats) do
                local label = "Engage " .. threat.class
                if threat.type then
                    label = label .. " (" .. threat.type .. ")"
                end
                entries[#entries + 1] = {
                    key = "engage:" .. threat.name,
                    label = label .. " .." .. site_tag(site_uuid),
                    handler = kicas.on_engage_pressed,
                    args = { flight.group_id, site_uuid, threat.name },
                }
            end
            entries[#entries + 1] = {
                key = "unsafe:" .. site_uuid,
                label = "UNSAFE - hold fire .." .. site_tag(site_uuid),
                handler = kicas.on_unsafe_pressed,
                args = { flight.group_id, site_uuid },
            }
        elseif clearance ~= "safe" and flight.attack == nil then
            entries[#entries + 1] = {
                key = "safe:" .. site_uuid,
                label = "SAFE - cleared to attack .." .. site_tag(site_uuid),
                handler = kicas.on_safe_pressed,
                args = { flight.group_id, site_uuid },
            }
            entries[#entries + 1] = {
                key = "unsafe:" .. site_uuid,
                label = "UNSAFE - hold fire .." .. site_tag(site_uuid),
                handler = kicas.on_unsafe_pressed,
                args = { flight.group_id, site_uuid },
            }
        end
    end
    if flight.attack ~= nil then
        entries[#entries + 1] = {
            key = "recall",
            label = "Recall wingmen",
            handler = kicas.on_recall_pressed,
            args = { flight.group_id },
        }
    end
    table.sort(entries, function(a, b) return a.key < b.key end)
    return entries
end

local function menu_signature(entries)
    local parts = {}
    for _, entry in ipairs(entries) do
        parts[#parts + 1] = entry.key
    end
    return table.concat(parts, "|")
end

local function rebuild_flight_menu(flight)
    local entries = menu_entries(flight)
    local signature = menu_signature(entries)
    if menu_signatures[flight.group_id] == signature
        and menu_roots[flight.group_id] ~= nil then
        return
    end
    remove_flight_menu(flight.group_id)
    if #entries == 0 then
        return
    end
    local ok_root, root = pcall(missionCommands.addSubMenuForGroup,
        flight.group_id, "Overlord Strike")
    if not ok_root or root == nil then
        return
    end
    menu_roots[flight.group_id] = root
    for _, entry in ipairs(entries) do
        local captured = entry
        pcall(missionCommands.addCommandForGroup, flight.group_id,
            captured.label, root, function()
                captured.handler(unpack_args(captured.args))
            end)
    end
    menu_signatures[flight.group_id] = signature
end

-- Attack tasking ------------------------------------------------------------------

-- Fresh string flag per pushed attack (timer precision + counter).
local function fresh_flag(group_id)
    state._flag_counter = state._flag_counter + 1
    return "Kicas" .. tostring(group_id)
        .. "_" .. tostring(math.floor(timer.getTime() * 100))
        .. "_" .. tostring(state._flag_counter)
end

-- Task an AI flight member against one exact target unit. The task is an
-- individual ControlledTask wrapping AttackUnit with a fresh stopCondition
-- userFlag; it is pushed (never set), so DCS resumes the original task stack
-- when the flag fires. Returns the pushed flag or nil.
local function push_attack_task(unit, target_unit, target_name, group_id)
    local player = player_name_of(unit)
    if player ~= nil then
        return nil -- never task a human
    end
    local ok_controller, controller = pcall(function() return unit:getController() end)
    if not ok_controller or not controller then
        return nil
    end
    local target_id = state._unit_ids[target_name]
    if type(target_id) ~= "number" then
        local ok_id, live_id = pcall(function() return target_unit:getID() end)
        if not ok_id or type(live_id) ~= "number" then
            return nil
        end
        target_id = live_id
    end
    local flag = fresh_flag(group_id)
    local task = {
        id = "ControlledTask",
        params = {
            task = {
                id = "AttackUnit",
                params = {
                    unitId = target_id,
                    groupAttack = false,
                    expend = "Auto",
                    weaponType = 1073741822, -- AUTO
                },
            },
            stopCondition = {
                userFlag = flag,
                userFlagValue = true,
            },
        },
    }
    local ok_push = pcall(function() controller:pushTask(task) end)
    if not ok_push then
        return nil
    end
    return flag, target_id
end

local function occupied_aircraft_callsign(flight)
    for _, member in ipairs(flight.units) do
        if member.client then
            local unit = unit_by_name(member.name)
            if unit and player_name_of(unit) ~= nil then
                return member.callsign or flight.aircraft_callsign
            end
        end
    end
    return flight.aircraft_callsign
end

-- Attack order for one exact threat unit of a SAFE-cleared site. Handlers read
-- current state at invocation time: a stale menu click after recall/rejoin is
-- a validated no-op, never a replay.
function kicas.on_engage_pressed(group_id, site_uuid, target_name)
    local flight = state._flights[group_id]
    if not flight
        or flight.clearances[site_uuid] ~= "safe"
        or flight.attack ~= nil
        or flight.clearances[site_uuid] == nil
        or not flight.reported_units[site_uuid]
        or not flight.reported_units[site_uuid][target_name]
        or state._unit_sites[target_name] ~= site_uuid then
        return
    end
    local target_unit = unit_by_name(target_name)
    if not target_unit or target_is_dead(target_name) then
        return
    end

    local attack = {
        site = site_uuid,
        target_name = target_name,
        target_id = nil,
        flags = {},      -- stopCondition flags of pushed attack tasks
        pushed = {},     -- AI unit name -> true
        unit_flags = {}, -- AI unit name -> its own stopCondition flag
        aircraft_callsign = occupied_aircraft_callsign(flight),
    }
    local pushed_any = false
    for _, member in pairs(flight.units) do
        local unit = unit_by_name(member.name)
        if unit then
            local pushed_flag, target_id = push_attack_task(
                unit, target_unit, target_name, group_id)
            if pushed_flag then
                attack.pushed[member.name] = true
                attack.flags[#attack.flags + 1] = pushed_flag
                attack.unit_flags[member.name] = pushed_flag
                pushed_any = true
                attack.target_id = target_id
            end
        end
    end
    if not pushed_any then
        -- Nothing was tasked (no AI wingmen available); do not enter the
        -- attack state or arm an unused stop flag.
        return
    end

    flight.attack = attack
    local threat_class = state._unit_threat[target_name] or "threat"
    rebuild_flight_menu(flight)
end

-- Player clearance answers ---------------------------------------------------------

function kicas.on_safe_pressed(group_id, site_uuid)
    local flight = state._flights[group_id]
    if not flight or flight.clearances[site_uuid] == nil
        or flight.clearances[site_uuid] == "safe"
        or not flight.reported_units[site_uuid] or flight.attack ~= nil then
        return
    end
    flight.clearances[site_uuid] = "safe"
    local first, second = audio_lines("clearance_lines", occupied_aircraft_callsign(flight), true)
    play_audio(first, second)
    -- SAFE is a player judgment recorded here; it must not touch any player's
    -- weapons or ROE, and it does not itself order an attack.
    local player_units = flight_player_units(flight)
    if #player_units > 0 and mist and mist.message and mist.message.add then
        pcall(mist.message.add, {
            text = "Attack commands are now available for this contact.",
            displayTime = 10,
            msgFor = { units = player_units },
        })
    end
    rebuild_flight_menu(flight)
end

function kicas.on_unsafe_pressed(group_id, site_uuid)
    local flight = state._flights[group_id]
    if not flight or flight.clearances[site_uuid] == nil
        or flight.clearances[site_uuid] == "unsafe"
        or not flight.reported_units[site_uuid] or flight.attack ~= nil then
        return
    end
    flight.clearances[site_uuid] = "unsafe"
    local first, second = audio_lines("clearance_lines", occupied_aircraft_callsign(flight), false)
    play_audio(first, second)
    rebuild_flight_menu(flight)
end

-- Recall: end this script's still-active attack by setting ONLY the
-- stopCondition flags of the tasks it pushed. Never popTask/resetTask; never
-- touch newer user or native tasks. Released weapons cannot be recalled, and
-- the message must not imply otherwise. Clearance resets to unanswered: a
-- fresh SAFE answer and a fresh engage order are required.
function kicas.on_recall_pressed(group_id)
    local flight = state._flights[group_id]
    if not flight or flight.attack == nil then
        return
    end
    for _, flag in ipairs(flight.attack.flags) do
        pcall(trigger.action.setUserFlag, flag, true)
    end
    flight.clearances[flight.attack.site] = "unanswered"
    flight.attack = nil
    rebuild_flight_menu(flight)
end

-- Reporting callbacks ----------------------------------------------------------------

local function end_attack(flight, reason_text, phrase)
    local attack = flight.attack
    for _, flag in ipairs(attack.flags) do
        pcall(trigger.action.setUserFlag, flag, true)
    end
    flight.attack = nil
    if phrase == "attack_complete" then
        local first, second = audio_lines("destruction_lines",
            attack.aircraft_callsign, flight.name)
        play_audio(first, second)
    end
end

function kicas.on_collateral(group_id)
    local flight = state._flights[tonumber(group_id)]
    if not flight or flight.collateral_reported then return end
    flight.collateral_reported = true
    local first, second = audio_lines("collateral_lines", flight.name, occupied_aircraft_callsign(flight))
    play_audio(first, second)
end

local function on_report_submitted(group_id, flight_name, site_uuid,
        observed_units, identified_units)
    local flight = state._flights[group_id]
    if not flight or flight.clearances[site_uuid] ~= nil then
        return
    end
    local reported = {}
    for unit_name in pairs(observed_units or {}) do
        if identified_units and identified_units[unit_name]
            and state._unit_sites[unit_name] == site_uuid then
            reported[unit_name] = true
        end
    end
    flight.reported_units[site_uuid] = reported
    flight.clearances[site_uuid] = "unanswered"
    local threats = surviving_reported_threats(flight, site_uuid)
    -- ID04 report audio is emitted by recon_reporting.submit_report, which owns
    -- the actual radio history. Do not duplicate it from this combat callback.
    rebuild_flight_menu(flight)
    return #threats > 0
end

-- Occupancy loss: cancel this flight's script-owned combat only (own flag),
-- reset clearance so a rejoin requires fresh assessment and a fresh attack
-- order, and remove the menu. Never touches other flights.
local function on_flight_abandoned(group_id, _flight_name)
    local flight = state._flights[group_id]
    if not flight then
        return
    end
    if flight.attack ~= nil then
        for _, flag in ipairs(flight.attack.flags) do
            pcall(trigger.action.setUserFlag, flag, true)
        end
        flight.attack = nil
    end
    for site_uuid in pairs(flight.clearances) do
        flight.clearances[site_uuid] = "unanswered"
    end
    remove_flight_menu(flight.group_id)
end

-- Rejoin: menus rebuilt with fresh clearance prompts; no attack is replayed
-- and no task is pushed here.
local function on_flight_resumed(group_id, _flight_name)
    local flight = state._flights[group_id]
    if not flight then
        return
    end
    rebuild_flight_menu(flight)
end

-- Periodic tick ---------------------------------------------------------------------

-- Returns true when every pushed attack unit still exists as AI. Also drops
-- dead/missing members from the pushed set.
local function attack_wingmen_alive(flight)
    local any_alive = false
    for unit_name in pairs(flight.attack.pushed) do
        local unit = unit_by_name(unit_name)
        if not unit or target_is_dead(unit_name) or player_name_of(unit) ~= nil then
            local own_flag = flight.attack.unit_flags[unit_name]
            if own_flag then
                pcall(trigger.action.setUserFlag, own_flag, true)
            end
            flight.attack.pushed[unit_name] = nil
            flight.attack.unit_flags[unit_name] = nil
        else
            any_alive = true
        end
    end
    return any_alive
end

-- Winchester: only when every pushed wingman could be sampled and all are out
-- of relevant ground stores (guns/AAM excluded). Unsampleable evidence never
-- declares Winchester.
local function attack_is_winchester(flight)
    local sampled_any = false
    for unit_name in pairs(flight.attack.pushed) do
        local unit = unit_by_name(unit_name)
        if not unit then
            return false
        end
        local stores = relevant_ground_stores(unit)
        if stores == nil then
            return false
        end
        if stores > 0 then
            return false
        end
        sampled_any = true
    end
    return sampled_any
end

-- One poll step. Registered with the reporting runtime's existing 10 s poll
-- via recon_reporting.register_tick when available; never a duplicate poll.
function kicas.tick()
    if next(state._flights) == nil then
        return
    end
    refresh_dead_names()

    for _, flight in pairs(state._flights) do
        local attack = flight.attack
        if attack ~= nil then
            -- Completion requires target death evidence; task-queue state is
            -- never consulted (liveness is not success).
            if target_is_dead(attack.target_name) then
                end_attack(flight,
                    "Wingmen: target destroyed, rejoining formation.",
                    "attack_complete")
                rebuild_flight_menu(flight)
            elseif not attack_wingmen_alive(flight) then
                end_attack(flight,
                    "Overlord: attack wingmen are gone. Attack ended.",
                    "wingmen_lost")
                rebuild_flight_menu(flight)
            elseif attack_is_winchester(flight) then
                end_attack(flight,
                    "Wingmen: Winchester on relevant ground stores, rejoining formation.",
                    "winchester")
                rebuild_flight_menu(flight)
            end
        end

        -- Drop clearance for sites whose eligible threats are all gone; the
        -- next rebuild removes their attack (and prompt) options.
        for site_uuid in pairs(flight.clearances) do
            if #surviving_threats(site_uuid) == 0 then
                flight.clearances[site_uuid] = nil
            end
        end
        rebuild_flight_menu(flight)
    end
end

local function should_skip_ai_detection(unit_name)
    if type(unit_name) ~= "string" then
        return false
    end
    for _, flight in pairs(state._flights) do
        if flight.attack ~= nil and flight.attack.pushed[unit_name] then
            return true
        end
    end
    return false
end

-- Reporting runtime wiring -------------------------------------------------------------

if type(recon_reporting) == "table" then
    if type(recon_reporting.register_callbacks) == "function" then
        recon_reporting.register_callbacks({
            on_report_submitted = on_report_submitted,
            on_flight_abandoned = on_flight_abandoned,
            on_flight_resumed = on_flight_resumed,
            on_tick = kicas.tick,
            should_skip_ai_detection = should_skip_ai_detection,
            on_collateral = kicas.on_collateral,
        })
    end
end

if type(recon_kicas_audio) == "table"
    and type(recon_kicas_audio.exchange) == "function" then
    kicas.register_audio(recon_kicas_audio.exchange)
end
