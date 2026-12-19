-- Recon/KICAS runtime contact spotting and explicit Overlord reporting.
--
-- Part of tk dr-vcrn (shared Recon/KICAS reporting). This script only runs the
-- *runtime* half of the system: spotting, per-flight F10 menus, explicit report
-- submission, and the additive payload carried by the existing dcs_retribution
-- state writer ("recon_reporting" key). Campaign-side intelligence is owned by
-- the Python results processor via game/intel.
--
-- Metadata injected by mission generation (game/missiongenerator/
-- reportingmetadata.py) under dcsRetribution.ReconReporting:
--
--   Sites = { { uuid = "<tgo uuid>", x = <num>, z = <num>,
--               units = { { name = "<dcs unit name>", id = <theater unit id>,
--                           type = "<dcs type id>", sam = true|false } } }, ... }
--   Flights = { { groupId = <dcs group id>, name = "<callsign>",
--                 target = "<site uuid>"|nil,           -- package target if a site TGO
--                 waypoint2X = <num>|nil, waypoint2Z = <num>|nil,
--                                                     -- cockpit waypoint 2
--                 units = { { name = "<dcs unit name>", client = true|false } } } }
--
-- The first occupied player aircraft within 3 NM horizontally of cockpit
-- waypoint 2 prompts the flight once to check in. The F10 command stays
-- available until acknowledged, and is shared by the whole flight.
--
-- Menus are rebuilt only when their entry set or labels change (signature
-- compare, same pattern as kicas.lua); polls that observe nothing new never
-- touch the F10 tree, so commands stay selectable across unchanged polls.
--
-- Only player-coalition Recon/KICAS flights with at least one client slot are
-- listed; only occupied flights are ever eligible (Unit.getPlayerName polling
-- each tick). Eligible contacts appear only in that flight's F10 menu.
--
-- Spotting rules (tk dr-vcrn; no other spotting path exists on purpose):
--   1. Scripted visual: a player-occupied unit within 10 NM with terrain line
--      of sight (land.isVisible; terrain-only per the DCS API - buildings do
--      not block).
--   2. SAM tracking: an enemy SAM's Unit.getRadar() returns a tracked object
--      that belongs to the flight. Radar merely on (tracked object nil) or
--      tracking something else is NOT a contact.
--   3. Independent AI wingman detection: the flight's AI aircraft controllers
--      queried with VISUAL/OPTIC/RADAR/IRST filters only (RWR/datalink are
--      deliberately excluded, so tasking-induced knowledge can never produce a
--      report). Position knowledge is taken from the documented `distance`
--      flag (DetectedTarget has no separate position flag); a target whose
--      `type` flag is false is reported as "unknown", never as its exact type.
--
-- There is deliberately no threat-radius fallback: if none of the three rules
-- sees a unit, it is not a contact.
--
-- Identification is knowledge-respecting. A unit's exact type is recorded only
-- when it was identified by rule 1, rule 2, or rule 3 with the `type` flag;
-- otherwise the report carries "unknown" and the results processor keeps the
-- previously reported type if one exists.
--
-- Dedup: reports are keyed by the stable site UUID. After a flight submits a
-- report its menu option is removed and never recreated for that site this
-- mission (re-detections of the same site are not a new discovery; a later
-- mission starts with fresh runtime state and may re-report). Two flights
-- reporting the same site merge into one keyed report. Duplicate state writes
-- cannot duplicate anything because the payload is keyed state, not events.
--
-- Occupancy: losing all players removes the menu, stops discovery/credit, and
-- fires the on_flight_abandoned hook (later KICAS code cancels script-owned
-- combat there). Reports already submitted are retained; a mid-mission rejoin
-- rebuilds the menu without re-offering submitted sites and never replays
-- anything.
--
-- Callbacks for later KICAS work (clearance prompts, attack orders, collateral,
-- audio): recon_reporting.register_callbacks({ ... }). Keys and signatures:
--   on_report_submitted(group_id, flight_name, site_uuid)
--   on_flight_abandoned(group_id, flight_name)
--   on_flight_resumed(group_id, flight_name)
--   on_tick() -- once per poll tick (10 s), after detection and menus; compose
--     clearance prompts and attack tasking here instead of a second scheduler.
--   should_skip_ai_detection(unit_name) -> boolean -- suppress rule 3 for one AI
--     unit this tick; task-injected detection is never fresh intel.
-- Registration replaces keys individually; wrap a previously registered
-- callback before registering to compose. Nothing in this script tasks units or
-- attacks anything; those behaviors belong to the later KICAS slice behind
-- these hooks, which should issue ControlledTask AttackUnit orders with a fresh
-- stopCondition userFlag per engagement and never pop or reset that condition.
-- For targeting eligibility, the injected Sites metadata carries each unit's
-- DCS runtime id and a coarse category (aaa/sam/armor/other), and Flights carry
-- the flight role (Recon/KICAS).
--
-- Tick: 10 s. The world state writer runs every 15 s (transport cadence); this
-- poll keeps spotting and menus timely while staying proportionate, and report
-- state is persisted by the next scheduled write.

if not dcsRetribution or type(dcsRetribution.ReconReporting) ~= "table" then
    if mist and mist.Logger then
        mist.Logger:new("DCSRetribution", "info"):info(
            "Recon reporting metadata absent; feature idle this mission")
    end
    return
end

RECON_POLL_IN_SECONDS = 10
RECON_VISUAL_RANGE_IN_METERS = 10 * 1852 -- 10 NM
RECON_WAYPOINT2_PROMPT_RADIUS_IN_METERS = 3 * 1852 -- 3 NM

recon_reporting = {
    _flights = {},        -- group id -> reporting flight state
    _target_flights = {}, -- group id -> targeted-sortie flight state (no menus)
    _flights_by_name = {}, -- callsign -> flight state (report identification merge)
    _site_index = {},     -- site uuid -> metadata entry
    _unit_sites = {},     -- dcs unit name -> site uuid (exact mapping, no guessing)
    _unit_sam = {},       -- dcs unit name -> true for SAM-flagged site units
    _dead_seen = { dead_events = 0, crash_events = 0, unit_lost_events = 0, kill_events = 0 },
    _dead_names = {},     -- dcs unit name -> true, from the base script's event arrays
    _reports = {},        -- site uuid -> report record (stable-key dedup)
    _sorties = nil,       -- targeted-sortie participation, finalized at mission end
    _finalized = false,
    _callbacks = {},
}

local state = recon_reporting

-- Lua 5.1 (DCS / LuaJIT) provides global `unpack`; 5.2+ moved it to
-- table.unpack.
local unpack_args = table.unpack or unpack

-- Metadata indexing ------------------------------------------------------------
-- LuaData-injected values are Lua strings; numeric fields are converted
-- explicitly (same convention as the escort leash's tonumber conversions).

local warden_radio_available = false
if recon_kicas_audio and type(recon_kicas_audio.configure) == "function" then
    local metadata = dcsRetribution.ReconReporting
    local frequency = tonumber(metadata.audioFrequency)
    local sender = metadata.audioUnitName
    if frequency and type(sender) == "string" then
        local ok, configured = pcall(recon_kicas_audio.configure, frequency, sender)
        warden_radio_available = ok and configured == true
    end
end

for _, site in pairs(dcsRetribution.ReconReporting.Sites or {}) do
    if type(site) == "table" and type(site.uuid) == "string"
        and type(site.x) == "string" and type(site.z) == "string"
        and tonumber(site.x) and tonumber(site.z) then
        site.x = tonumber(site.x)
        site.z = tonumber(site.z)
        state._site_index[site.uuid] = site
        for _, unit in pairs(site.units or {}) do
            if type(unit) == "table" and type(unit.name) == "string" then
                unit.id = tonumber(unit.id)
                state._unit_sites[unit.name] = site.uuid
                if unit.sam == "true" then
                    state._unit_sam[unit.name] = true
                end
            end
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

local function unit_point(unit)
    local ok, point = pcall(function() return unit:getPoint() end)
    if ok and type(point) == "table" then
        return point
    end
    return nil
end

local function distance_in_meters(a, b)
    local dx = a.x - b.x
    local dz = a.z - b.z
    return math.sqrt(dx * dx + dz * dz)
end

-- Slightly lift the LOS endpoints: object origins sit at ground level and can
-- start clipped inside the terrain, which would make land.isVisible always
-- false (see the DCS land.isVisible notes).
local function los_between(from_point, to_point)
    local from = { x = from_point.x, y = (from_point.y or 0) + 2, z = from_point.z }
    local to = { x = to_point.x, y = (to_point.y or 0) + 2.5, z = to_point.z }
    local ok, visible = pcall(land.isVisible, from, to)
    if ok then
        return visible == true
    end
    return false
end

local function player_name_of(unit)
    local ok, name = pcall(function() return unit:getPlayerName() end)
    if ok then
        return name
    end
    return nil
end

-- Player occupancy of a flight's client slots: a slot whose unit has no player
-- (an AI-flown vacated slot in multiplayer) is not occupied, even though the
-- aircraft still exists.
local function occupied_units(flight)
    local occupied = {}
    for _, member in ipairs(flight.units) do
        if member.client then
            local unit = unit_by_name(member.name)
            if unit then
                local player = player_name_of(unit)
                if player ~= nil then
                    occupied[#occupied + 1] = unit
                end
            end
        end
    end
    return occupied
end

-- Health sampling. Normalized available health in [0, 1]; nil when not
-- sampleable. Nothing here fabricates a value: dead or unsampleable units stay
-- unknown rather than reporting 100%.
local function health_fraction_of(unit)
    local ok_life, life = pcall(function() return unit:getLife() end)
    local ok_life0, life0 = pcall(function() return unit:getLife0() end)
    if not ok_life or not ok_life0 then
        return nil
    end
    if type(life) ~= "number" or type(life0) ~= "number" or life0 <= 0 then
        return nil
    end
    local fraction = life / life0
    if fraction < 0 then
        return 0
    elseif fraction > 1 then
        return 1
    end
    return fraction
end

-- Death evidence ---------------------------------------------------------------

-- Consume new entries of the base script's event arrays. The arrays are global
-- in dcs_retribution.lua and shared additively; this script never writes them.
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

-- Contact detection ------------------------------------------------------------

-- Rule 1: player-occupied flight unit within 10 NM with terrain LOS. Every
-- mapped unit in range with LOS is a contact of its exact site; returning the
-- first would starve any second site the flight can see whenever hash order
-- keeps the first site ahead of it.
local function visual_contacts(player_unit, flight, found)
    local point = unit_point(player_unit)
    if not point then
        return
    end
    for unit_name, site_uuid in pairs(state._unit_sites) do
        if not state._dead_names[unit_name] then
            local contact = unit_by_name(unit_name)
            if contact then
                local contact_point = unit_point(contact)
                if contact_point
                    and distance_in_meters(point, contact_point)
                        <= RECON_VISUAL_RANGE_IN_METERS
                    and los_between(point, contact_point) then
                    flight.identified[unit_name] = true
                    found[site_uuid] = found[site_uuid] or {}
                    found[site_uuid][unit_name] = true
                end
            end
        end
    end
end

-- Rule 2: an enemy SAM whose getRadar() tracked object is a member of the
-- flight. Radar merely being on is not a contact. Every tracking SAM is a
-- contact of its own site (same starvation reasoning as rule 1).
local function sam_tracking_contacts(flight_unit_names, flight, found)
    for unit_name, _ in pairs(state._unit_sam) do
        if not state._dead_names[unit_name] then
            local sam = unit_by_name(unit_name)
            if sam then
                local ok, _radar_on, tracked = pcall(function()
                    return sam:getRadar()
                end)
                if ok and tracked ~= nil and type(tracked) == "table" then
                    local ok_name, tracked_name = pcall(function()
                        return tracked:getName()
                    end)
                    if ok_name and flight_unit_names[tracked_name] then
                        flight.identified[unit_name] = true
                        local site_uuid = state._unit_sites[unit_name]
                        found[site_uuid] = found[site_uuid] or {}
                        found[site_uuid][unit_name] = true
                    end
                end
            end
        end
    end
end

-- Rule 3: independent AI wingman detection with VISUAL/OPTIC/RADAR/IRST only.
-- RWR and datalink are excluded so knowledge injected by attack tasking can
-- never generate a report. getDetectedTargets' documented return is a table of
-- DetectedTarget entries; its exact envelope has varied across DCS versions, so
-- both the bare array and any table-of-tables shape are handled by filtering
-- entries that carry an `object` field.
--
-- Once later KICAS code tasks a flight against a reported site, its AI
-- detection is task-injected, not independent, and can never create new
-- contacts: recon_reporting.suspend_ai_detection(group_id) turns this rule off
-- for a whole flight, and should_skip_ai_detection(unit_name) suppresses single
-- units while their injected attack task is live.
local function skip_ai_detection(unit_name)
    local callback = state._callbacks.should_skip_ai_detection
    if not callback then
        return false
    end
    local ok, skip = pcall(callback, unit_name)
    return ok and skip == true
end

local function ai_detection_contacts(flight, found)
    if flight.ai_detection_suspended then
        return
    end
    for _, member in pairs(flight.units) do
        if not member.client then
            local ai_unit = unit_by_name(member.name)
            if ai_unit and not skip_ai_detection(member.name) then
                local ok_controller, controller = pcall(function()
                    return ai_unit:getController()
                end)
                if ok_controller and controller then
                    local ok_targets, targets = pcall(function()
                        return controller:getDetectedTargets(
                            Controller.Detection.VISUAL,
                            Controller.Detection.OPTIC,
                            Controller.Detection.RADAR,
                            Controller.Detection.IRST)
                    end)
                    if ok_targets and type(targets) == "table" then
                        for _, target in pairs(targets) do
                            if type(target) == "table" and target.object ~= nil then
                                local ok_obj_name, object_name = pcall(function()
                                    return target.object:getName()
                                end)
                                local site_uuid = ok_obj_name
                                    and state._unit_sites[object_name]
                                if site_uuid and target.distance then
                                    if target.type then
                                        flight.identified[object_name] = true
                                    end
                                    found[site_uuid] = found[site_uuid] or {}
                                    found[site_uuid][object_name] = true
                                end
                            end
                        end
                    end
                end
            end
        end
    end
end

-- Menus ------------------------------------------------------------------------

local menu_roots = {} -- group id -> root menu path token
local menu_commands = {} -- group id -> array of command path tokens under the root
local occupied_aircraft_callsign

local function remove_flight_commands(group_id)
    for _, token in ipairs(menu_commands[group_id] or {}) do
        pcall(missionCommands.removeItemForGroup, group_id, token)
    end
    menu_commands[group_id] = nil
end

local function remove_flight_menu(group_id)
    local root = menu_roots[group_id]
    if root ~= nil then
        pcall(missionCommands.removeItemForGroup, group_id, root)
        menu_roots[group_id] = nil
    end
    menu_commands[group_id] = nil
end

-- Knowledge is per flight: the label reflects only what THIS flight's
-- spotting rules identified, never what other flights saw.
local function contact_label(site_uuid, flight)
    local site = state._site_index[site_uuid]
    local known = {}
    local unknown_count = 0
    for unit_name in pairs(flight.contacts[site_uuid] or {}) do
        local unit = unit_by_name(unit_name)
        local metadata
        for _, candidate in pairs(site and site.units or {}) do
            if type(candidate) == "table" and candidate.name == unit_name then
                metadata = candidate
                break
            end
        end
        if state._unit_sites[unit_name] == site_uuid and unit then
            if flight.identified[unit_name] and metadata then
                known[metadata.type] = true
            else
                unknown_count = unknown_count + 1
            end
        end
    end
    local parts = {}
    for type_name, _ in pairs(known) do
        parts[#parts + 1] = type_name
    end
    if unknown_count > 0 then
        parts[#parts + 1] = tostring(unknown_count) .. " unknown"
    end
    if #parts == 0 then
        return "Report contact"
    end
    return "Report contact: " .. table.concat(parts, ", ")
end

-- Menu entry set for a flight: the one-time Warden check-in command once the
-- flight has been prompted at waypoint 2 (or already sees contacts), and one
-- report command per observed, unreported site.
local function menu_entries(flight)
    local entries = {}
    local unreported = false
    for site_uuid in pairs(flight.contacts) do
        if not flight.submitted[site_uuid] then
            unreported = true
            entries[#entries + 1] = {
                key = "report:" .. site_uuid,
                label = contact_label(site_uuid, flight),
                handler = recon_reporting.submit_report,
                args = { flight.group_id, site_uuid },
            }
        end
    end
    if warden_radio_available and not flight.checked_in and (flight.prompted or unreported) then
        table.insert(entries, 1, {
            key = "checkin",
            label = "Check in with Warden",
            handler = recon_reporting.check_in,
            args = { flight.group_id },
        })
    end
    return entries
end

-- Signature of the currently built menu: keys plus labels, so a label change
-- from newly identified knowledge also rebuilds. Menus are rebuilt only when
-- this changes; unchanged polls never touch the player's F10 tree.
local function menu_signature(entries)
    local parts = {}
    for _, entry in ipairs(entries) do
        parts[#parts + 1] = entry.key .. "#" .. entry.label
    end
    return table.concat(parts, "|")
end

local function rebuild_flight_menu(flight)
    local entries = menu_entries(flight)
    local signature = menu_signature(entries)
    if #entries == 0 then
        -- An occupied flight keeps its persistent root even when it has nothing
        -- to offer right now (just checked in with no reports, or submitted its
        -- last report): the stale commands are removed individually while the
        -- root stays, so the menu never disappears and reappears under the
        -- player's F10 tree. Only abandonment removes the root itself.
        if menu_roots[flight.group_id] ~= nil then
            remove_flight_commands(flight.group_id)
        end
        flight.menu_signature = signature
        return
    end
    if flight.menu_signature == signature and menu_roots[flight.group_id] ~= nil then
        return
    end
    remove_flight_menu(flight.group_id)
    local ok_root, root = pcall(missionCommands.addSubMenuForGroup,
        flight.group_id, "Warden Intel")
    if not ok_root or root == nil then
        -- Keep the stale signature unset so the next poll retries the build.
        flight.menu_signature = nil
        return
    end
    menu_roots[flight.group_id] = root
    menu_commands[flight.group_id] = {}
    for _, entry in ipairs(entries) do
        local captured = entry
        local ok_command, token = pcall(missionCommands.addCommandForGroup,
            flight.group_id, captured.label, root, function()
                captured.handler(unpack_args(captured.args))
            end)
        if ok_command and token ~= nil then
            menu_commands[flight.group_id][#menu_commands[flight.group_id] + 1] = token
        end
    end
    flight.menu_signature = signature
end

-- Check-in acknowledgement. Idempotent: the command exists only until the
-- first acknowledgement, and repeated callbacks (stale menu entries, double
-- clicks, multiplayer races) never duplicate anything.
function recon_reporting.check_in(group_id)
    local flight = state._flights[group_id]
    if not flight or flight.checked_in or not warden_radio_available then
        return
    end

    if recon_kicas_audio and type(recon_kicas_audio.exchange) == "function" then
        local sector = flight.target or ""
        if flight.search_center_x and flight.search_center_z and COORDINATE
            and type(COORDINATE.NewFromVec2) == "function" then
            local ok, coordinate = pcall(COORDINATE.NewFromVec2, COORDINATE,
                { x = flight.search_center_x, y = flight.search_center_z })
            if ok and coordinate and type(coordinate.ToStringMGRS) == "function" then
                local ok_mgrs, text = pcall(coordinate.ToStringMGRS, coordinate, { MGRS_Accuracy = 5 })
                if ok_mgrs and type(text) == "string" then
                    local _, square = string.match(text, "MGRS%s+(%S+)%s+(%S+)")
                    sector = square or sector
                end
            end
        end
        local first, second = recon_kicas_audio.checkin_lines(
            occupied_aircraft_callsign(flight), flight.name, sector)
        local ok, accepted = pcall(recon_kicas_audio.exchange, first, second)
        if not ok or accepted ~= true then
            return
        end
    else
        return
    end

    flight.checked_in = true
    rebuild_flight_menu(flight)
end

-- First presence within 3 NM of cockpit waypoint 2 prompts once per flight.
-- Presence is based on horizontal position and does not require the aircraft to
-- be airborne. The assigned radio frequency is included in the approved prompt.
local function prompt_check_in(flight)
    if not warden_radio_available or flight.prompted or flight.checked_in then
        return
    end
    flight.prompted = true
    local player_units = {}
    for _, member in pairs(flight.units) do
        if member.client then
            player_units[#player_units + 1] = member.name
        end
    end
    if #player_units > 0 and mist and mist.message and mist.message.add then
        pcall(mist.message.add, {
            text = "Tune your radio to Warden on " .. flight.frequency
                .. " MHz AM. To check in, select F10 → Warden Intel → Check in with Warden.",
            displayTime = 20,
            msgFor = { units = player_units },
        })
    end
end

local function update_waypoint2_presence(flight)
    if flight.waypoint2_x == nil or flight.waypoint2_z == nil
        or flight.prompted or flight.checked_in then
        return
    end
    for _, unit in pairs(occupied_units(flight)) do
        local point = unit_point(unit)
        if point and distance_in_meters(point,
            { x = flight.waypoint2_x, z = flight.waypoint2_z })
            <= RECON_WAYPOINT2_PROMPT_RADIUS_IN_METERS then
            prompt_check_in(flight)
            return
        end
    end
end

-- Reporting --------------------------------------------------------------------

occupied_aircraft_callsign = function(flight)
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

local function site_position(site_uuid, fallback)
    local site = state._site_index[site_uuid]
    if site and type(site.x) == "number" and type(site.z) == "number" then
        return site.x, site.z
    end
    return fallback.x, fallback.z
end

local function mgrs_fields(point)
    if not point or not COORDINATE or type(COORDINATE.NewFromVec2) ~= "function" then
        return nil
    end
    local ok, coordinate = pcall(COORDINATE.NewFromVec2, COORDINATE,
        { x = point.x, y = point.z })
    if not ok or not coordinate or type(coordinate.ToStringMGRS) ~= "function" then
        return nil
    end
    local ok_mgrs, text = pcall(coordinate.ToStringMGRS, coordinate, { MGRS_Accuracy = 5 })
    if not ok_mgrs or type(text) ~= "string" then
        return nil
    end
    local zone, square, easting = string.match(text, "MGRS%s+(%S+)%s+(%S+)%s+(%d+)")
    if not square or not easting then
        return nil
    end
    return square, string.sub(easting .. "00", 1, 2), zone
end

local function observed_report_text(flight, site_uuid, observed, identified)
    local site = state._site_index[site_uuid]
    local report_unit
    for _, unit in ipairs(site and site.units or {}) do
        if observed[unit.name] and identified[unit.name] then
            report_unit = unit
            break
        end
    end
    if not report_unit then
        for _, unit in ipairs(site and site.units or {}) do
            if observed[unit.name] then
                report_unit = unit
                break
            end
        end
    end
    local observed_name = report_unit and report_unit.name or "unidentified unit"
    local sector_x, sector_z = site_position(site_uuid,
        flight.last_position or { x = 0, z = 0 })
    local sector = mgrs_fields({ x = sector_x, z = sector_z })
    local sector_square = sector or ""
    local observed_position = report_unit and flight.contact_positions[site_uuid]
        and flight.contact_positions[site_uuid][report_unit.name]
    local location_square, easting = mgrs_fields(observed_position)
    local location = location_square and (location_square .. easting) or ""
    return "Warden – " .. flight.aircraft_callsign .. " – Contact " .. observed_name .. " at " .. location .. ".",
        sector_square, observed_name, location
end

-- Snapshot every assigned unit of the site: alive from live sampling or death
-- evidence, health from getLife/getLife0, unknown (nil) when neither is
-- available. Types reflect the identified-set passed in: "unknown" until a
-- flight that reported the site identified the unit by an eligible rule.
local function snapshot_site_units(site_uuid, identified, observed)
    local site = state._site_index[site_uuid]
    local units = {}
    for _, unit in pairs(site and site.units or {}) do
        if type(unit) == "table" and type(unit.name) == "string"
            and (observed == nil or observed[unit.name]) then
            local entry = {
                name = unit.name,
                id = unit.id,
                type = identified[unit.name] and unit.type or "unknown",
            }
            if state._dead_names[unit.name] then
                entry.alive = false
            else
                local live = unit_by_name(unit.name)
                if live then
                    entry.alive = true
                    entry.health = health_fraction_of(live)
                end
                -- Neither death evidence nor a live object: alive stays absent
                -- (unknown) in the payload rather than being guessed.
            end
            units[#units + 1] = entry
        end
    end
    return units
end

-- Identification knowledge of a site report: the union over the flights that
-- reported it. Knowledge one reporting flight gained is part of the reported
-- collective observation; flights that detected but never reported do not
-- contribute.
local function union_identified(report)
    local identified = {}
    for flight_name, _ in pairs(report.flights) do
        local flight = state._flights_by_name[flight_name]
        if flight then
            for unit_name in pairs(flight.identified) do
                identified[unit_name] = true
            end
        end
    end
    return identified
end

function recon_reporting.submit_report(group_id, site_uuid)
    local flight = state._flights[group_id]
    if not flight or flight.submitted[site_uuid] then
        return
    end
    flight.submitted[site_uuid] = true
    -- Drop the submitted site from the menu immediately; the signature change
    -- makes the rebuild happen without touching unrelated commands.
    rebuild_flight_menu(flight)

    local first = state._reports[site_uuid]
    local x, z = site_position(site_uuid, flight.last_position or { x = 0, z = 0 })
    local report = first
    if not report then
        report = {
            site = site_uuid,
            x = x,
            z = z,
            time = timer.getTime(),
            flights = {},
            units = {},
            observed = {},
            identified = {},
        }
        state._reports[site_uuid] = report
    end
    report.flights[flight.name] = true
    report.observed = report.observed or {}
    report.identified = report.identified or {}
    local observed = {}
    local identified = {}
    for unit_name in pairs(flight.contacts[site_uuid] or {}) do
        -- Contacts are recorded when observed, so retain their identity even if
        -- the DCS object disappeared before submission. snapshot_site_units
        -- leaves liveness and health unknown without current telemetry or death
        -- evidence; the campaign still validates name and assigned site.
        observed[unit_name] = true
        identified[unit_name] = flight.identified[unit_name] == true
        report.observed[unit_name] = true
        if identified[unit_name] then
            report.identified[unit_name] = true
        end
    end
    report.units = snapshot_site_units(site_uuid, report.identified, report.observed)

    local eligible_threats = false
    if state._callbacks.on_report_submitted then
        local ok, decision = pcall(state._callbacks.on_report_submitted,
            group_id, flight.name, site_uuid, observed, identified)
        if ok then
            eligible_threats = decision == true
        end
    end

    -- The Warden report response stays limited to this flight's occupied units.
    local report_aircraft_callsign = occupied_aircraft_callsign(flight)
    local warden_line, sector, observed_name, location = observed_report_text(
        flight, site_uuid, observed, identified)
    warden_line = "Warden – " .. report_aircraft_callsign .. " – Contact "
        .. observed_name .. " at " .. location .. "."
    local reply
    if eligible_threats then
        reply = report_aircraft_callsign .. " – Warden – Copy. Are you able to engage the target?"
    else
        reply = report_aircraft_callsign .. " – Warden – Report received."
    end
    if state._callbacks.on_report_response then
        pcall(state._callbacks.on_report_response, group_id, site_uuid,
            sector, warden_line, reply)
    end
    if recon_kicas_audio and type(recon_kicas_audio.exchange) == "function"
        and type(recon_kicas_audio.report_lines) == "function" then
        local first, second = recon_kicas_audio.report_lines(
            report_aircraft_callsign, flight.name, observed_name, location, eligible_threats)
        pcall(recon_kicas_audio.exchange, first, second)
    end
    dirty_state = true
end

-- Occupancy and the periodic poll ------------------------------------------------

local function detect_contacts(flight)
    local found = {}
    local flight_unit_names = {}
    for _, member in pairs(flight.units) do
        flight_unit_names[member.name] = true
    end

    local occupied = occupied_units(flight)
    for _, player_unit in pairs(occupied) do
        visual_contacts(player_unit, flight, found)
    end

    sam_tracking_contacts(flight_unit_names, flight, found)
    ai_detection_contacts(flight, found)
    return found
end

local function refresh_reported_sites()
    for site_uuid, report in pairs(state._reports) do
        local units = snapshot_site_units(
            site_uuid, report.identified or union_identified(report), report.observed
        )
        local changed = #units ~= #report.units
        if not changed then
            for index, unit in ipairs(units) do
                local previous = report.units[index]
                if not previous or previous.name ~= unit.name or previous.id ~= unit.id
                    or previous.type ~= unit.type or previous.alive ~= unit.alive
                    or previous.health ~= unit.health then
                    changed = true
                    break
                end
            end
        end
        if changed then
            report.units = units
            dirty_state = true
        end
    end
end

function recon_reporting.poll()
    refresh_dead_names()
    refresh_reported_sites()

    for _, flight in pairs(state._flights) do
        local occupied = occupied_units(flight)
        if #occupied > 0 then
            flight.occupied_seen = true
            for _, member in pairs(flight.units) do
                local member_unit = unit_by_name(member.name)
                if member_unit then
                    local ok_air, in_air = pcall(function() return member_unit:inAir() end)
                    if ok_air and in_air == true then
                        flight.executed = true
                    end
                end
            end
            if not flight.active then
                flight.active = true
                if state._callbacks.on_flight_resumed then
                    pcall(state._callbacks.on_flight_resumed,
                        flight.group_id, flight.name)
                end
            end
            local player_unit = occupied[1]
            flight.last_position = unit_point(player_unit) or flight.last_position
            for site_uuid, observed_units in pairs(detect_contacts(flight)) do
                flight.contacts[site_uuid] = flight.contacts[site_uuid] or {}
                flight.contact_positions[site_uuid] = flight.contact_positions[site_uuid] or {}
                for unit_name in pairs(observed_units) do
                    flight.contacts[site_uuid][unit_name] = true
                    if not flight.contact_positions[site_uuid][unit_name]
                        or flight.identified[unit_name] then
                        local observed_unit = unit_by_name(unit_name)
                        local point = observed_unit and unit_point(observed_unit)
                        if point then
                            flight.contact_positions[site_uuid][unit_name] = { x = point.x, z = point.z }
                        end
                    end
                end
            end
            -- Prompt before rebuilding so a departure this tick shows the
            -- check-in command immediately. Unchanged polls leave the menu
            -- untouched (signature-gated rebuild).
            update_waypoint2_presence(flight)
            rebuild_flight_menu(flight)
        elseif flight.active then
            flight.active = false
            remove_flight_menu(flight.group_id)
            flight.menu_signature = nil
            if state._callbacks.on_flight_abandoned then
                pcall(state._callbacks.on_flight_abandoned,
                    flight.group_id, flight.name)
            end
        end
    end

    -- Ordinary targeted flights use takeoff or in-air execution evidence only.
    -- They have no menus or detection; occupied Recon/KICAS flights retain their
    -- separate participation requirement when their reports are finalized.
    for _, flight in pairs(state._target_flights) do
        if #occupied_units(flight) > 0 then
            flight.occupied_seen = true
        end
        for _, member in pairs(flight.units) do
            local member_unit = unit_by_name(member.name)
            if member_unit then
                local ok_air, in_air = pcall(function() return member_unit:inAir() end)
                if ok_air and in_air == true then
                    flight.executed = true
                end
            end
        end
    end

    -- Composition point for later KICAS slices: fired once per poll tick after
    -- detection and menus, before finalization, so combat-side work (clearance
    -- prompts, attack tasking) runs at the same cadence as spotting without its
    -- own scheduler.
    if state._callbacks.on_tick then
        pcall(state._callbacks.on_tick)
    end
    if state._callbacks.on_poll then
        pcall(state._callbacks.on_poll)
    end

    if rawget(_G, "mission_ended") then
        recon_reporting.finalize()
    end

    return timer.getTime() + RECON_POLL_IN_SECONDS
end

-- Final telemetry and targeted-sortie participation ------------------------------

local function participated(flight, require_occupancy)
    if require_occupancy then
        local human_participated = false
        for _, member in pairs(flight.units) do
            if member.client and flight.occupied_seen then
                human_participated = true
                break
            end
        end
        if not human_participated then
            return false
        end
    end
    return flight.executed == true
end

function recon_reporting.finalize()
    if state._finalized then
        return
    end
    state._finalized = true
    refresh_dead_names()

    -- Final snapshot for every reported site: mission-end best effort over the
    -- union of reporting flights' identification knowledge. Units still alive
    -- are re-sampled; missing telemetry stays unknown.
    for site_uuid, report in pairs(state._reports) do
        report.units = snapshot_site_units(site_uuid,
            report.identified or union_identified(report), report.observed)
    end

    -- Targeted-sortie participation from actual mission presence, never from
    -- the editable ATO: AI members flew (alive or in the loss record), client
    -- members were occupied at some poll. Records for site targets only, from
    -- both reporting and ordinary targeted flights, with the site's end-state
    -- snapshot when the metadata could index it. The position is emitted only
    -- from real site metadata; when absent it stays out of the payload (never
    -- a guessed fallback) and the campaign refresh keeps the position it
    -- already holds.
    local sorties = {}
    local sortie_groups = {}
    local function record_sortie(flight)
        if sortie_groups[flight.group_id] then
            return
        end
        sortie_groups[flight.group_id] = true
        local record = { group = flight.name, site = flight.target }
        local site = state._site_index[flight.target]
        if site and type(site.x) == "number" and type(site.z) == "number" then
            record.x = site.x
            record.z = site.z
        end
        record.units = snapshot_site_units(
            flight.target, flight.identified or {})
        sorties[#sorties + 1] = record
    end
    for _, flight in pairs(state._flights) do
        if flight.target and participated(flight, true) then
            record_sortie(flight)
        end
    end
    for _, flight in pairs(state._target_flights) do
        if flight.target and participated(flight, false) then
            record_sortie(flight)
        end
    end
    state._sorties = sorties

    dirty_state = true
end

-- Callbacks and payload ----------------------------------------------------------

-- Register hooks for later KICAS behavior (clearance prompts, attack orders,
-- collateral attribution, audio). Unrecognized keys are ignored; all calls are
-- pcall-guarded at the call sites.
function recon_reporting.register_callbacks(callbacks)
    if type(callbacks) ~= "table" then
        return
    end
    for _, key in ipairs({ "on_report_submitted", "on_report_response", "on_flight_abandoned",
        "on_flight_resumed", "on_tick", "should_skip_ai_detection",
        "on_poll", "on_collateral" }) do
        if type(callbacks[key]) == "function" then
            local previous = state._callbacks[key]
            local added = callbacks[key]
            if type(previous) == "function" then
                if key == "should_skip_ai_detection" then
                    state._callbacks[key] = function(...)
                        local ok_previous, skip_previous = pcall(previous, ...)
                        local ok_added, skip_added = pcall(added, ...)
                        return (ok_previous and skip_previous == true)
                            or (ok_added and skip_added == true)
                    end
                else
                    state._callbacks[key] = function(...)
                        pcall(previous, ...)
                        pcall(added, ...)
                    end
                end
            else
                state._callbacks[key] = added
            end
        end
    end
end

-- API for later KICAS slices: once AI members of a flight are tasked against a
-- reported site, their detection is task-injected, not independent. Call this
-- when issuing the attack order so rule 3 can no longer create new contacts
-- for the flight (visual and radar-tracking rules are unaffected). Unknown
-- group ids are ignored; suspension is one-way for the mission.
function recon_reporting.suspend_ai_detection(group_id)
    local flight = state._flights[group_id]
    if flight then
        flight.ai_detection_suspended = true
    end
end

-- Payload consumed by the existing dcs_retribution.lua state writer under the
-- additive "recon_reporting" key. Unknown alive/health fields are simply
-- absent: json omits nil values and the Python parser treats absence as
-- unknown. Old state payloads lack the whole key, which the parser also treats
-- as unknown/no records.
function recon_reporting.export()
    local reports = {}
    for _, report in pairs(state._reports) do
        local flights = {}
        for flight_name, _ in pairs(report.flights) do
            flights[#flights + 1] = flight_name
        end
        table.sort(flights)
        reports[#reports + 1] = {
            site = report.site,
            x = report.x,
            z = report.z,
            time = report.time,
            flights = flights,
            units = report.units,
        }
    end
    table.sort(reports, function(a, b) return a.site < b.site end)
    return {
        reports = reports,
        targeted_sorties = state._sorties or {},
    }
end

-- Flight registration from generation metadata -----------------------------------

-- Reporting flights: Recon/KICAS flights with client slots. Each flight owns
-- its identification knowledge set.
for _, flight_meta in pairs(dcsRetribution.ReconReporting.Flights or {}) do
    if type(flight_meta) == "table" and type(flight_meta.groupId) == "string"
        and tonumber(flight_meta.groupId) then
        local group_id = tonumber(flight_meta.groupId)
        local members = {}
        local has_client = false
        for _, unit in pairs(flight_meta.units or {}) do
            if type(unit) == "table" and type(unit.name) == "string" then
                members[#members + 1] = { name = unit.name, client = unit.client == "true", callsign = unit.callsign }
                if unit.client == "true" then
                    has_client = true
                end
            end
        end
        -- Only flights with client slots can ever be occupied; AI-only recon
        -- flights get no menus and no credit (planning already rejects them).
        if has_client then
            local flight = {
                group_id = group_id,
                name = flight_meta.name or tostring(group_id),
                aircraft_callsign = flight_meta.aircraftCallsign or flight_meta.name or tostring(group_id),
                target = type(flight_meta.target) == "string" and flight_meta.target or nil,
                waypoint2_x = tonumber(flight_meta.waypoint2X),
                waypoint2_z = tonumber(flight_meta.waypoint2Z),
                search_center_x = tonumber(flight_meta.searchCenterX),
                search_center_z = tonumber(flight_meta.searchCenterZ),
                frequency = tonumber(dcsRetribution.ReconReporting.audioFrequency),
                units = members,
                identified = {},
                contacts = {},
                contact_positions = {},
                submitted = {},
                active = false,
                occupied_seen = false,
                executed = false,
                last_position = { x = 0, z = 0 },
                ai_detection_suspended = false,
                prompted = false,
                checked_in = false,
                menu_signature = nil,
            }
            state._flights[group_id] = flight
            state._flights_by_name[flight.name] = flight
        end
    end
end

-- Ordinary targeted flights: any player-coalition flight whose package target
-- is a site. No menus, no detection - execution evidence only. Flights that
-- already registered as reporting flights are skipped here so a site-targeted
-- Recon/KICAS flight yields exactly one sortie record.
for _, flight_meta in pairs(dcsRetribution.ReconReporting.TargetedFlights or {}) do
    if type(flight_meta) == "table" and type(flight_meta.groupId) == "string"
        and tonumber(flight_meta.groupId) then
        local group_id = tonumber(flight_meta.groupId)
        if not state._flights[group_id]
            and type(flight_meta.target) == "string" then
            local members = {}
            for _, unit in pairs(flight_meta.units or {}) do
                if type(unit) == "table" and type(unit.name) == "string" then
                    members[#members + 1] = { name = unit.name, client = unit.client == "true", callsign = unit.callsign }
                end
            end
            state._target_flights[group_id] = {
                group_id = group_id,
                name = flight_meta.name or tostring(group_id),
                target = flight_meta.target,
                units = members,
                occupied_seen = false,
                executed = false,
            }
        end
    end
end

-- The fourth argument is the repeat interval; without it mist runs the task
-- once and removes it, which would end all polling after the first tick.
mist.scheduleFunction(recon_reporting.poll, {}, timer.getTime() + RECON_POLL_IN_SECONDS,
    RECON_POLL_IN_SECONDS)

if world and world.addEventHandler and world.event and world.event.S_EVENT_TAKEOFF then
    world.addEventHandler({
        onEvent = function(_, event)
            if type(event) ~= "table" or event.id ~= world.event.S_EVENT_TAKEOFF
                or not event.initiator then
                return
            end
            local ok_name, unit_name = pcall(function()
                return event.initiator:getName()
            end)
            if not ok_name then
                return
            end
            for _, flight in pairs(state._flights) do
                for _, member in pairs(flight.units) do
                    if member.name == unit_name then
                        flight.executed = true
                    end
                end
            end
            for _, flight in pairs(state._target_flights) do
                for _, member in pairs(flight.units) do
                    if member.name == unit_name then
                        flight.executed = true
                    end
                end
            end
        end,
    })
end
