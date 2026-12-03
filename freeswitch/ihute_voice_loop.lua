local RECORDING_DIR = "C:/IHUTE_Recordings"
local PYTHON = "C:/Users/uwiwe/Ihute/backend/venv/Scripts/python.exe"
local BRIDGE = "C:/Users/uwiwe/Ihute/backend/freeswitch_voice_bridge.py"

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

local call_id = (session:getVariable("uuid") or "call"):gsub("[^%w%-]", "")
local turn = 0

while session:ready() do
    turn = turn + 1
    local stem = call_id .. "_" .. tostring(turn)
    local input_wav = RECORDING_DIR .. "/" .. stem .. "_question.wav"
    local output_wav = RECORDING_DIR .. "/" .. stem .. "_answer.wav"

    session:execute("playback", "tone_stream://%(300,0,900)")
    if not session:ready() then
        break
    end

    session:execute("record", input_wav .. " 30 200 5")
    if not session:ready() then
        remove_file(input_wav)
        break
    end

    if not file_exists(input_wav) then
        freeswitch.consoleLog("WARNING", "IHUTE did not receive a call recording.\n")
        break
    end

    local command = string.format('"%s" "%s" "%s" "%s"', PYTHON, BRIDGE, input_wav, output_wav)
    session:execute("system", command)

    if not session:ready() then
        remove_file(input_wav)
        remove_file(output_wav)
        break
    end

    if not file_exists(output_wav) then
        freeswitch.consoleLog("WARNING", "IHUTE voice turn failed; ending the call.\n")
        remove_file(input_wav)
        break
    end

    session:execute("playback", output_wav)
    remove_file(input_wav)
    remove_file(output_wav)
end
