-- Bundled radio dialogue for Recon/KICAS. The plugin owner must load this after
-- Moose.lua and configure it with the shared frequency and an origin coordinate.
-- Calls enqueue one finite clip; no target polling or looping announcements occur.
--
-- API:
--   recon_kicas_audio.configure(frequency_mhz, origin_vec3)
--   recon_kicas_audio.play(phrase_key)
--
-- Text remains the responsibility of the reporting/KICAS caller so it can be
-- restricted to the correct flight. Radio is a common frequency by design.

recon_kicas_audio = {
    _queue = nil,
    _frequency_mhz = nil,
}

local AUDIO_PATH = "l10n/DEFAULT/"
local AUDIO_CLIPS = {
    report_acknowledged = { file = "dr_recon_kicas_report_acknowledged.ogg", duration = 2.15 },
    clearance_prompt = { file = "dr_recon_kicas_clearance_prompt.ogg", duration = 5.53 },
    clearance_safe = { file = "dr_recon_kicas_clearance_safe.ogg", duration = 5.14 },
    clearance_unsafe = { file = "dr_recon_kicas_clearance_unsafe.ogg", duration = 3.54 },
    reprimand = { file = "dr_recon_kicas_reprimand.ogg", duration = 5.75 },
    attack_ordered = { file = "dr_recon_kicas_attack_ordered.ogg", duration = 2.79 },
    recall = { file = "dr_recon_kicas_recall.ogg", duration = 5.96 },
    attack_complete = { file = "dr_recon_kicas_attack_complete.ogg", duration = 3.16 },
    winchester = { file = "dr_recon_kicas_winchester.ogg", duration = 4.89 },
    rejoin = { file = "dr_recon_kicas_rejoin.ogg", duration = 1.89 },
    wingmen_lost = { file = "dr_recon_kicas_wingmen_lost.ogg", duration = 4.23 }
}

function recon_kicas_audio.configure(frequency_mhz, origin_vec3)
    if type(frequency_mhz) ~= "number" or type(origin_vec3) ~= "table"
        or type(origin_vec3.x) ~= "number" or type(origin_vec3.y) ~= "number"
        or type(origin_vec3.z) ~= "number" or type(RADIOQUEUE) ~= "table" then
        return false
    end
    if recon_kicas_audio._queue ~= nil then
        recon_kicas_audio._queue:Stop()
    end
    local queue = RADIOQUEUE:New(frequency_mhz, radio.modulation.AM,
        "Recon and KICAS")
    if not queue then
        return false
    end
    queue:SetSenderCoordinate(COORDINATE:NewFromVec3(origin_vec3))
    queue:Start(1, 0.25)
    recon_kicas_audio._queue = queue
    recon_kicas_audio._frequency_mhz = frequency_mhz
    return true
end

function recon_kicas_audio.play(phrase_key)
    local queue = recon_kicas_audio._queue
    local clip = AUDIO_CLIPS[phrase_key]
    if not queue or not clip then
        return false
    end
    queue:NewTransmission(clip.file, clip.duration, AUDIO_PATH)
    return true
end

function recon_kicas_audio.frequency_mhz()
    return recon_kicas_audio._frequency_mhz
end

function recon_kicas_audio.phrases()
    local keys = {}
    for key in pairs(AUDIO_CLIPS) do
        keys[#keys + 1] = key
    end
    table.sort(keys)
    return keys
end
