local RECORDING_DIR = "C:/IHUTE_Recordings"
local SOUNDS_DIR = "C:/Users/uwiwe/Ihute/freeswitch/sounds"
local WAIT_WAV = SOUNDS_DIR .. "/ihute_wait.wav"
local UNAVAILABLE_WAV = SOUNDS_DIR .. "/ihute_unavailable.wav"
local PYTHON = "C:/Users/uwiwe/Ihute/backend/venv/Scripts/python.exe"
local BRIDGE = "C:/Users/uwiwe/Ihute/backend/freeswitch_voice_bridge.py"

local SPEAK_TONE = "tone_stream://%(250,0,900)"
local HOLD_CHIME = "tone_stream://%(120,80,440);%(120,0,550)"
local MAX_RECORD_SECONDS = 10
local SILENCE_THRESHOLD = 400
local SILENCE_SECONDS = 2
local MAX_WAIT_MS = 420000
local POLL_INTERVAL_MS = 500
local HOLD_CHIME_EVERY_MS = 5000

local function file_exists(path)
    local file = io.open(path, "rb")
    if file then
        file:close()
        return true
    end
    return false
end

local function remove_file(path)
    if file_exists(path) then
        local ok, err = os.remove(path)
        if not ok then
            freeswitch.consoleLog("WARNING", "IHUTE could not remove temporary audio: " .. tostring(err) .. "\n")
        end
    end
end

local function touch_file(path)
    local file = io.open(path, "wb")
    if file then
        file:close()
    end
end

local function read_file(path)
    local file = io.open(path, "rb")
    if not file then
        return ""
    end
    local contents = file:read("*a") or ""
    file:close()
    return contents
end

local function cleanup_turn_files(...)
    for i = 1, select("#", ...) do
        local path = select(i, ...)
        if path then
            remove_file(path)
        end
    end
end

local function cancel_in_flight_bridge(cancel_file, input_wav, output_wav, bridge_log, status_file, end_call_file, searching_file)
    touch_file(cancel_file)
    if file_exists(status_file) then
        cleanup_turn_files(cancel_file, input_wav, output_wav, bridge_log, status_file, end_call_file, searching_file)
    else
        cleanup_turn_files(input_wav, output_wav, bridge_log, end_call_file, searching_file)
    end
end

local function play_local_fallback()
    if session:ready() and file_exists(UNAVAILABLE_WAV) then
        session:execute("playback", UNAVAILABLE_WAV)
    end
end

local call_id = (session:getVariable("uuid") or "call"):gsub("[^%w%-]", "")
local turn = 0

while session:ready() do
    turn = turn + 1
    local stem = call_id .. "_" .. tostring(turn)
    local input_wav = RECORDING_DIR .. "/" .. stem .. "_question.wav"
    local output_wav = RECORDING_DIR .. "/" .. stem .. "_answer.wav"
    local bridge_log = RECORDING_DIR .. "/" .. stem .. "_bridge.log"
    local status_file = RECORDING_DIR .. "/" .. stem .. "_bridge.status"
    local cancel_file = RECORDING_DIR .. "/" .. stem .. "_bridge.cancel"
    local end_call_file = RECORDING_DIR .. "/" .. stem .. "_bridge.end"
    local searching_file = RECORDING_DIR .. "/" .. stem .. "_bridge.searching"

    session:execute("playback", SPEAK_TONE)
    if not session:ready() then
        break
    end

    session:execute(
        "record",
        string.format("%s %d %d %d", input_wav, MAX_RECORD_SECONDS, SILENCE_THRESHOLD, SILENCE_SECONDS)
    )
    freeswitch.consoleLog("INFO", "IHUTE finished recording call turn " .. tostring(turn) .. ".\n")
    if not session:ready() then
        remove_file(input_wav)
        break
    end

    if not file_exists(input_wav) then
        freeswitch.consoleLog("WARNING", "IHUTE did not receive a call recording.\n")
        break
    end

    cleanup_turn_files(output_wav, bridge_log, status_file, cancel_file, end_call_file, searching_file)
    local command = string.format(
        'start "" /b "%s" "%s" "%s" "%s" --status-file "%s" --log-file "%s" --cancel-file "%s" --end-call-file "%s" --searching-file "%s" --sounds-dir "%s"',
        PYTHON,
        BRIDGE,
        input_wav,
        output_wav,
        status_file,
        bridge_log,
        cancel_file,
        end_call_file,
        searching_file,
        SOUNDS_DIR
    )
    freeswitch.consoleLog("INFO", "IHUTE is processing call turn " .. tostring(turn) .. ".\n")
    local command_status, command_reason, command_code = os.execute(command)
    freeswitch.consoleLog(
        "INFO",
        "IHUTE bridge launch returned: "
            .. tostring(command_status)
            .. " "
            .. tostring(command_reason)
            .. " "
            .. tostring(command_code)
            .. ".\n"
    )

    if not session:ready() then
        cancel_in_flight_bridge(cancel_file, input_wav, output_wav, bridge_log, status_file, end_call_file, searching_file)
        break
    end

    local announced_search = false
    local waited_ms = 0
    local since_chime_ms = 0
    while session:ready() and not file_exists(status_file) and waited_ms < MAX_WAIT_MS do
        if not announced_search and file_exists(searching_file) then
            announced_search = true
            if file_exists(WAIT_WAV) then
                session:execute("playback", WAIT_WAV)
                since_chime_ms = 0
            end
        elseif since_chime_ms >= HOLD_CHIME_EVERY_MS then
            session:execute("playback", HOLD_CHIME)
            since_chime_ms = 0
        end
        if session:ready() and not file_exists(status_file) then
            session:execute("sleep", tostring(POLL_INTERVAL_MS))
            waited_ms = waited_ms + POLL_INTERVAL_MS
            since_chime_ms = since_chime_ms + POLL_INTERVAL_MS
        end
    end

    if not session:ready() then
        cancel_in_flight_bridge(cancel_file, input_wav, output_wav, bridge_log, status_file, end_call_file, searching_file)
        break
    end

    if not file_exists(status_file) or tonumber(read_file(status_file)) ~= 0 or not file_exists(output_wav) then
        local details = read_file(bridge_log):gsub("[%c]", " ")
        if #details > 1000 then
            details = string.sub(details, -1000)
        end
        if details == "" then
            details = "The voice bridge did not complete successfully."
                .. " os.execute returned "
                .. tostring(command_status)
                .. " "
                .. tostring(command_reason)
                .. " "
                .. tostring(command_code)
                .. "."
        end
        freeswitch.consoleLog("ERR", "IHUTE voice turn failed: " .. details .. "\n")
        play_local_fallback()
        cleanup_turn_files(input_wav, output_wav, bridge_log, status_file, cancel_file, end_call_file, searching_file)
        break
    end

    local bridge_details = read_file(bridge_log):gsub("[%c]", " ")
    if #bridge_details > 1000 then
        bridge_details = string.sub(bridge_details, -1000)
    end
    if bridge_details ~= "" then
        freeswitch.consoleLog("INFO", "IHUTE bridge result: " .. bridge_details .. "\n")
    end
    local should_end_call = file_exists(end_call_file)
    freeswitch.consoleLog("INFO", "IHUTE generated an answer WAV; starting playback.\n")
    session:execute("playback", output_wav)
    freeswitch.consoleLog("INFO", "IHUTE answer playback returned; call ready=" .. tostring(session:ready()) .. ".\n")
    cleanup_turn_files(input_wav, output_wav, bridge_log, status_file, cancel_file, end_call_file, searching_file)
    if should_end_call then
        freeswitch.consoleLog("INFO", "IHUTE closing call cleanly after farewell.\n")
        break
    end
end
