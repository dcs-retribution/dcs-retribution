-- Capture collateral evidence from DCS events while unit identities are valid.
-- The existing normal poll reconciles deaths, sends reprimands, and writes state.
collateral = {
    HIT_WINDOW = 120,
    _hits = {},
    _victims = {},
    _metadata = nil,
    _reprimand_handler = nil,
}

local function safe_value(object, method)
    if object == nil then return nil end
    local ok, value = pcall(function() return object[method](object) end)
    if ok then return value end
    return nil
end

local function safe_name(object)
    local name = safe_value(object, "getName")
    if type(name) == "string" then return name end
    return nil
end

local function safe_id(object)
    local id = safe_value(object, "getID")
    if id ~= nil then return tostring(id) end
    return nil
end

local function map_has(map, key)
    return type(map) == "table" and key ~= nil and map[key] == true
end

local function victim_kind(target, metadata)
    local name, id = safe_name(target), safe_id(target)
    if map_has(metadata.neutral_assets, id) or map_has(metadata.neutral_assets, name) then
        return "campaign_asset"
    end
    -- Ownership exclusion is exact: zones/locations are not ownership evidence.
    if map_has(metadata.opposing_scenery, id) or map_has(metadata.opposing_scenery, name) then
        return nil
    end
    local ok, desc = pcall(function() return target:getDesc() end)
    local attributes = ok and type(desc) == "table" and desc.attributes
    if type(attributes) == "table" and attributes.Buildings == true then
        return "terrain_building"
    end
    return nil
end

local function actor_evidence(actor, metadata)
    local name = safe_name(actor)
    local role = name and metadata.flight_role_by_unit[name] or nil
    local group_id = role == "KICAS" and metadata.group_id_by_unit[name] or nil
    -- Preserve the event actor even when it is not one of our mapped KICAS
    -- units: direct non-KICAS evidence must supersede an earlier KICAS hit.
    return name, role, group_id
end

local function latest_hit(hits, killed_at)
    local latest_time, latest, conflict = nil, nil, false
    for _, hit in ipairs(hits or {}) do
        if latest_time == nil or hit.occurred_at > latest_time then
            latest_time, latest, conflict = hit.occurred_at, hit, false
        elseif hit.occurred_at == latest_time
            and (hit.actor ~= latest.actor or hit.flight_role ~= latest.flight_role) then
            conflict = true
        end
    end
    if not latest or conflict or not latest.actor or latest.flight_role ~= "KICAS"
        or killed_at < latest_time or killed_at - latest_time > collateral.HIT_WINDOW then
        return nil
    end
    return latest
end

local function resolve(row)
    if row.direct_killer_conflict then return "unattributed", nil end
    if row.direct_killer ~= nil then
        if row.direct_killer_role == "KICAS" then return "direct", row.direct_killer end
        return "unattributed", nil
    end
    local hit = latest_hit(row.hits, row.killed_at)
    if hit then return "inferred", hit.actor end
    return "unattributed", nil
end

local function evidence_row(victim, kind, now)
    local row = collateral._victims[victim]
    if not row then
        row = {
            victim_id = victim,
            victim_kind = kind,
            killed_at = now,
            hits = {},
            attribution = "unattributed",
        }
        collateral._victims[victim] = row
    end
    row.victim_kind = kind or row.victim_kind
    return row
end

function collateral.handle_event(event)
    local metadata = collateral._metadata
    if not metadata or type(event) ~= "table" or not world or not world.event then return end
    local kind
    if event.id == world.event.S_EVENT_HIT then kind = "hit"
    elseif event.id == world.event.S_EVENT_KILL then kind = "kill"
    elseif event.id == world.event.S_EVENT_DEAD then kind = "dead"
    else return end

    -- DCS DEAD identifies the destroyed object as initiator; HIT/KILL use target.
    local target = kind == "dead" and event.initiator or event.target
    local victim = safe_id(target) or safe_name(target)
    if not victim then return end
    local protected = victim_kind(target, metadata)
    if not protected then return end
    local now = tonumber(event.time) or (timer and timer.getTime and timer.getTime())
    if type(now) ~= "number" then return end

    if kind == "hit" then
        local actor, role, group_id = actor_evidence(event.initiator, metadata)
        local hits = collateral._hits[victim] or {}
        hits[#hits + 1] = {
            actor = actor,
            flight_role = role,
            group_id = group_id,
            occurred_at = now,
        }
        collateral._hits[victim] = hits
        return
    end

    local row = evidence_row(victim, protected, now)
    row.killed_at = now
    -- Snapshot hit evidence before pruning, including unknown and tied actors.
    row.hits = {}
    for _, hit in ipairs(collateral._hits[victim] or {}) do
        local copy = {}
        for key, value in pairs(hit) do copy[key] = value end
        row.hits[#row.hits + 1] = copy
    end
    if kind == "dead" then
        row.pending = true
    else
        local actor, role, group_id = actor_evidence(event.initiator, metadata)
        if row.direct_killer ~= nil
            and (row.direct_killer ~= actor or row.direct_killer_role ~= role) then
            row.direct_killer_conflict = true
        end
        row.direct_killer, row.direct_killer_role = actor, role
        row.group_id = group_id
        row.pending = false
    end
end

function collateral.onEvent(_, event)
    collateral.handle_event(event)
end

function collateral.initialize(metadata)
    if type(metadata) ~= "table" then return false end
    local roles, groups, neutral, opposing = {}, {}, {}, {}
    for _, entry in pairs(metadata.flightRoleByUnit or {}) do
        if type(entry) == "table" and type(entry.name) == "string" then
            roles[entry.name] = entry.role
            if entry.role == "KICAS" and entry.groupId ~= nil then
                groups[entry.name] = tostring(entry.groupId)
            end
        end
    end
    for _, name in pairs(metadata.neutralAssets or {}) do
        if type(name) == "string" then neutral[name] = true end
    end
    for _, name in pairs(metadata.opposingScenery or {}) do
        if type(name) == "string" then opposing[name] = true end
    end
    metadata.flight_role_by_unit = roles
    metadata.group_id_by_unit = groups
    metadata.neutral_assets = neutral
    metadata.opposing_scenery = opposing
    collateral._metadata = metadata
    if world and type(world.addEventHandler) == "function" then
        world.addEventHandler(collateral)
        return true
    end
    return false
end

function collateral.set_reprimand_handler(handler)
    collateral._reprimand_handler = handler
end

function collateral.poll(reprimand_handler)
    local now = timer and timer.getTime and timer.getTime() or 0
    local notify = reprimand_handler or collateral._reprimand_handler
    for victim, row in pairs(collateral._victims) do
        if row.pending then
            row.pending = false
            row.attribution, row.actor = resolve(row)
            if row.attribution == "inferred" then
                local hit = latest_hit(row.hits, row.killed_at)
                row.group_id = hit and hit.group_id or nil
            elseif row.attribution ~= "direct" then
                row.actor, row.group_id = nil, nil
            end
        elseif row.direct_killer ~= nil then
            -- A direct event received before this poll can strengthen an earlier
            -- inferred result, without issuing a second reprimand.
            row.attribution, row.actor = resolve(row)
        end
        if row.qualifies ~= true and (row.attribution == "direct" or row.attribution == "inferred") then
            row.qualifies = true
            if type(notify) == "function" then
                notify(row.group_id, row)
            end
        elseif row.qualifies == true then
            row.attribution, row.actor = resolve(row)
            row.qualifies = row.attribution == "direct" or row.attribution == "inferred"
        end
        local hits = collateral._hits[victim]
        if hits then
            for index = #hits, 1, -1 do
                if now - hits[index].occurred_at > collateral.HIT_WINDOW then
                    table.remove(hits, index)
                end
            end
        end
    end
end

function collateral.results()
    local out = {}
    for _, row in pairs(collateral._victims) do
        local copy = {}
        for key, value in pairs(row) do
            if key ~= "pending" and key ~= "notified" then copy[key] = value end
        end
        -- Include evidence currently awaiting the first poll in the serialized
        -- result, but leave resolution/notifications to that poll.
        if row.pending then copy.attribution, copy.actor = resolve(row) end
        out[#out + 1] = copy
    end
    table.sort(out, function(a, b) return a.victim_id < b.victim_id end)
    return out
end

function collateral.writer()
    return { results = collateral.results() }
end

-- Collateral shares the reporting runtime's existing 10-second poll. Audio and
-- text use the active KICAS flight only; unknown ownership never earns blame.
if type(recon_reporting) == "table"
    and type(recon_reporting.register_callbacks) == "function" then
    local metadata = dcsRetribution and dcsRetribution.Collateral
    if type(metadata) == "table" then
        collateral.initialize(metadata)
    end
    recon_reporting.register_callbacks({
        on_poll = function()
            collateral.poll(function(group_id)
                if kicas and type(kicas.on_collateral) == "function" then
                    kicas.on_collateral(group_id)
                end
                if kicas and type(kicas.reprimand) == "function" then
                    kicas.reprimand(tonumber(group_id))
                end
            end)
        end,
    })
end
