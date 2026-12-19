local script = assert(arg[1])
local durations = assert(arg[2])
dofile(durations)
local transmissions = {}
RADIOQUEUE = {
    New = function(_, frequency, modulation, name)
        local queue = { frequency = frequency, modulation = modulation, name = name }
        function queue:SetSenderUnitName(sender) self.sender = sender end
        function queue:Start() end
        function queue:NewTransmission(file, duration, path, _, _, subtitle, subduration)
            transmissions[#transmissions + 1] = { file=file, duration=duration, path=path, subtitle=subtitle, subduration=subduration }
        end
        return queue
    end,
}
radio = { modulation = { AM = "AM" } }
dofile(script)
assert(recon_kicas_audio.configure(251, "Warden Relay"))

local function assert_line(line, role, text)
    assert(line.role == role, "wrong role: " .. tostring(line.role))
    assert(line.text == text, "wrong text: " .. tostring(line.text))
    assert(type(line.fragments) == "table" and #line.fragments > 0)
end
local function assert_fragments(actual, expected)
    assert(#actual == #expected, "fragment count mismatch: " .. tostring(#actual) .. " vs " .. tostring(#expected))
    for index, key in ipairs(expected) do
        assert(actual[index] == key, "fragment " .. tostring(index) .. " expected " .. key .. " got " .. tostring(actual[index]))
    end
end
local function exchange(first, second)
    local before = #transmissions
    assert(recon_kicas_audio.exchange(first, second))
    assert(#transmissions > before)
    local subtitles = 0
    local expected_total = 0
    local line_index = 0
    for _, line in ipairs({first, second}) do
        line_index = line_index + 1
        local total = 0
        for _, key in ipairs(line.fragments) do
            local role = line.role
            local stem = "dr_warden_" .. role .. "_" .. key .. ".ogg"
            local duration = recon_kicas_audio_durations[role .. ":" .. key]
            assert(duration and duration > 0)
            total = total + duration
            expected_total = expected_total + duration
        end
        local first_tx = transmissions[before + 1 + (line_index == 1 and 0 or #first.fragments)]
        assert(first_tx.subtitle == line.text and first_tx.subduration == total)
        subtitles = subtitles + 1
    end
    assert(subtitles == 2)
    for index = before + 1, #transmissions do
        assert(index == before + (index - before))
        assert(transmissions[index].duration > 0)
    end
end

local callsign = recon_kicas_audio.callsign_fragments("AB02")
assert(callsign[1] == "alpha" and callsign[2] == "bravo" and callsign[3] == "zero" and callsign[4] == "two")
local unit = recon_kicas_audio.unit_name_fragments("SA-02")
assert(unit[1] == "sierra" and unit[2] == "alpha" and unit[3] == "separator" and unit[4] == "zero" and unit[5] == "two")
local noisy = recon_kicas_audio.callsign_fragments("A  –  é")
assert(#noisy == 2 and noisy[1] == "alpha" and noisy[2] == "separator")

-- Independent expected exchanges. These constants are not derived from builders.
local expected = {
 {"02", {"aircraft", "Warden – AB02 – Checking in for recon mission CZ.", {"warden","dash","alpha","bravo","zero","two","dash","checking_in_for_recon_mission","charlie","zulu"}}, {"warden", "AB02 – Warden – Cleared to proceed with mission as fragged. Happy hunting.", {"alpha","bravo","zero","two","dash","warden","dash","cleared_to_proceed_with_mission_as_fragged_happy_hunting"}}},
 {"03", {"aircraft", "Affirmative, Warden.", {"affirmative"}}, {"warden", "Cleared to engage threats at your discretion.", {"cleared_to_engage_threats_at_your_discretion"}}},
 {"04", {"aircraft", "Warden – AB02 – Contact SA-02 at CZ04.", {"warden","dash","alpha","bravo","zero","two","dash","contact","sierra","alpha","separator","zero","two","at","charlie","zulu","zero","four"}}, {"warden", "AB02 – Warden – Copy. Are you able to engage the target?", {"alpha","bravo","zero","two","dash","warden","dash","copy_are_you_able_to_engage_the_target"}}},
 {"06", {"aircraft", "Negative, Warden.", {"negative"}}, {"warden", "Copy that, we will follow up later.", {"copy_that_we_will_follow_up_later"}}},
 {"07", {"aircraft", "Warden – AB02 – Targets destroyed, resuming search.", {"warden","dash","alpha","bravo","zero","two","dash","targets_destroyed_resuming_search"}}, {"warden", "AB02 – Warden – Copy, good work Flight 7.", {"alpha","bravo","zero","two","dash","warden","dash","copy_good_work","foxtrot","lima","india","golf","hotel","tango","separator","seven"}}},
 {"11", {"aircraft", "Warden – AB02 – Targets destroyed, resuming search.", {"warden","dash","alpha","bravo","zero","two","dash","targets_destroyed_resuming_search"}}, {"warden", "AB02 – Warden – Copy, good work Flight 7.", {"alpha","bravo","zero","two","dash","warden","dash","copy_good_work","foxtrot","lima","india","golf","hotel","tango","separator","seven"}}},
 {"15", {"aircraft", "Flight 7 – Warden – Abort! Abort! Collateral damage incurred.", {"foxtrot","lima","india","golf","hotel","tango","separator","seven","dash","warden","dash","abort_collateral_damage_incurred"}}, {"warden", "Warden – AB02 – Copy – aborting targets.", {"warden","dash","alpha","bravo","zero","two","dash","copy","dash","aborting_targets"}}},
}
for _, item in ipairs(expected) do
    local first, second
    if item[1] == "02" then first, second = recon_kicas_audio.checkin_lines("AB02", "Flight 7", "CZ")
    elseif item[1] == "03" then first, second = recon_kicas_audio.clearance_lines("AB02", true)
    elseif item[1] == "04" then first, second = recon_kicas_audio.report_lines("AB02", "Flight 7", "SA-02", "CZ04", true)
    elseif item[1] == "06" then first, second = recon_kicas_audio.clearance_lines("AB02", false)
    elseif item[1] == "07" or item[1] == "11" then first, second = recon_kicas_audio.destruction_lines("AB02", "Flight 7")
    else first, second = recon_kicas_audio.collateral_lines("Flight 7", "AB02") end
    assert_line(first, item[2][1], item[2][2]); assert(#first.fragments == #item[2][3], "ID " .. item[1] .. " first fragment count mismatch: " .. tostring(#first.fragments) .. " vs " .. tostring(#item[2][3])); assert_fragments(first.fragments, item[2][3])
    assert_line(second, item[3][1], item[3][2]); assert(#second.fragments == #item[3][3], "ID " .. item[1] .. " fragment count mismatch: " .. tostring(#second.fragments) .. " vs " .. tostring(#item[3][3])); assert_fragments(second.fragments, item[3][3])
    exchange(first, second)
end
print("RECON-KICAS-AUDIO-BUILDERS-OK")
