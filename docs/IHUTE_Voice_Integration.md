# IHUTE Kinyarwanda Voice Integration

## Current state

The STT and TTS models remain the ones used by the existing Colab notebooks:

- STT: `cdli/whisper-small_finetuned_rwandan_kinyarwanda_standard_speech_v1.0`
- TTS: `C4IR-RW/kinya-flex-tts`, Female Speaker 1 (`speaker_id=0`)

The notebooks are still the source of the model functions. `backend/voice_colab_api.py`
wraps those functions as authenticated HTTP endpoints; it does not load or replace
the models. The backend calls the existing agricultural RAG service between STT and
TTS. No prices or selling-location functionality is part of this flow.

## Audio and HTTP contracts

All voice service requests use `X-Voice-API-Key`.

### STT service

`POST /transcribe`, `multipart/form-data` field `audio`:

- Input: WAV, mono, signed 16-bit PCM, 8 kHz or 16 kHz.
- The STT notebook decoder converts the recording to mono 16 kHz before calling
  `transcribe_kinyarwanda_checked()`.
- Response: `{"transcript": "…", "language": "rw"}`.

### TTS service

`POST /synthesize`, JSON:

```json
{"text": "Kinyarwanda answer", "speed": 1.0}
```

- Calls the notebook's existing `synthesize_answer()` function.
- Response: `audio/wav`, mono PCM16 at 8 kHz. The notebook keeps its 24 kHz
  generated audio and resamples the phone output to 8 kHz, as before.

### IHUTE backend

- `POST /api/voice/transcribe`: authenticated STT proxy; returns transcript JSON.
- `POST /api/voice/synthesize`: authenticated TTS proxy; returns telephone-ready WAV.
- `POST /api/voice/turn`: recording → Kinyarwanda STT → existing RAG `/ask` with
  `reply_language="rw"` → TTS → telephone-ready WAV.
- `POST /api/voice/assistant/transcribe`: browser chat STT proxy; requires a valid
  user Bearer token and accepts mono PCM16 WAV at 8 kHz or 16 kHz.
- `POST /api/voice/assistant/synthesize`: browser chat TTS proxy; requires a valid
  user Bearer token and returns playable mono PCM16 WAV.
- `GET /api/voice/health`: reports configuration state without exposing URLs or keys.

The direct `/transcribe`, `/synthesize`, and `/turn` routes require
`X-Voice-API-Key` for trusted integrations such as FreeSWITCH. The assistant chat
routes use the user's backend Bearer token instead; they forward the private
`IHUTE_VOICE_API_KEY` from the backend and never expose it to the browser. If the
backend key is unset, model requests fail closed with HTTP 503.

## Expose the existing notebook functions from Colab

Do this in each model notebook after its existing model and reusable function cells
have run. Upload `backend/voice_colab_api.py` to the Colab runtime (or add
`/content/Ihute/backend` to `sys.path` after cloning the branch). Do not paste the
API key into a notebook cell or save it in notebook output.

1. Add `IHUTE_VOICE_API_KEY` as a Colab Secret in each runtime.
2. Install the small HTTP server dependencies if the runtime does not have them:

   ```python
   %pip install -q fastapi uvicorn python-multipart
   ```

3. In the STT notebook, after `transcribe_kinyarwanda_checked` is defined:

   ```python
   import io
   import threading
   import librosa
   import uvicorn
   from google.colab import userdata
   from voice_colab_api import create_stt_app

   def decode_phone_audio(data: bytes):
       samples, sample_rate = librosa.load(
           io.BytesIO(data), sr=16000, mono=True
       )
       return samples, sample_rate

   app = create_stt_app(
       transcribe_kinyarwanda_checked,
       decode_phone_audio,
       userdata.get("IHUTE_VOICE_API_KEY"),
   )
   threading.Thread(
       target=lambda: uvicorn.run(app, host="0.0.0.0", port=8080),
       daemon=True,
   ).start()
   ```

4. In the TTS notebook, after `synthesize_answer` is defined:

   ```python
   import threading
   import uvicorn
   from google.colab import userdata
   from voice_colab_api import create_tts_app

   app = create_tts_app(
       synthesize_answer,
       userdata.get("IHUTE_VOICE_API_KEY"),
   )
   threading.Thread(
       target=lambda: uvicorn.run(app, host="0.0.0.0", port=8081),
       daemon=True,
   ).start()
   ```

5. In each notebook, expose its local port with a Cloudflare quick tunnel. Install
   `cloudflared` in the Colab runtime if needed, then run one command per notebook:

   ```bash
   cloudflared tunnel --url http://127.0.0.1:8080
   ```

   Use port `8081` in the TTS notebook. Copy each generated HTTPS URL into the local
   backend `.env` as `IHUTE_STT_URL` and `IHUTE_TTS_URL`. Colab/tunnel URLs change
   when runtimes restart. Keep the same secret value in both Colab runtimes and the
   backend's `IHUTE_VOICE_API_KEY`.

## Local test before connecting a phone call

Run the backend and submit a known 8 kHz mono PCM WAV recording:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/voice/turn" `
  -H "X-Voice-API-Key: <your-local-voice-key>" `
  -F "audio=@C:\path\to\test-call.wav;type=audio/wav" `
  --output answer.wav
```

`answer.wav` should be mono, 8 kHz, 16-bit PCM and playable by FreeSWITCH. Never
commit `.env`, Colab secrets, call recordings, or generated speech.

## FreeSWITCH and MicroSIP call loop

The local call handler is in `freeswitch/ihute_voice_loop.lua`. For every turn it
plays a short cue, records up to 10 seconds, invokes
`backend/freeswitch_voice_bridge.py`, plays a brief progress tone every five seconds
while the answer is being generated, plays the returned audio, deletes the
temporary files, and waits for the next turn. It loops until the caller hangs up.
There is no conversation memory: each recording is a separate question. If STT
does not recognize Kinyarwanda speech, the bridge asks TTS to say
"Ntabwo numvise neza ikibazo cyawe. Ongera uvuge." and records another turn.

### Test the HTTP bridge first

1. Keep the Colab STT and TTS runtimes/tunnels running and configure the backend
   `.env` values documented above.
2. Record or prepare an 8 kHz mono PCM WAV file and run:

   ```powershell
   & "C:\Users\uwiwe\Ihute\backend\venv\Scripts\python.exe" `
     "C:\Users\uwiwe\Ihute\backend\freeswitch_voice_bridge.py" `
     "C:\IHUTE_Recordings\test-question.wav" `
     "C:\IHUTE_Recordings\test-answer.wav"
   ```

3. Confirm `test-answer.wav` is playable before connecting FreeSWITCH.

### Attach the loop to the existing test extension

Your current test extension is in
`C:\Program Files\FreeSWITCH\conf\dialplan\default\ihute.xml` (a ready-to-copy template
is in `freeswitch/ihute.xml`). Back it up first.
To hear ringing before the call is answered, place `ring_ready` and `sleep` before
`answer`, keep the greeting action, and use `ihute_voice_loop.lua`:

```xml
<action application="ring_ready"/>
<action application="sleep" data="4000"/>
<action application="answer"/>
<action application="playback" data="${sounds_dir}/ihute_greeting.wav"/>
<action application="lua" data="C:/Users/uwiwe/Ihute/freeswitch/ihute_voice_loop.lua"/>
<action application="hangup"/>
```

The Lua file contains the Python and recording-directory paths for this machine;
update them if your paths differ. Ensure the FreeSWITCH service account can execute
the backend virtual-environment Python and read/write `C:\IHUTE_Recordings`.
Reload the XML without restarting FreeSWITCH:

```powershell
& "C:\Program Files\FreeSWITCH\fs_cli.exe" -x "reloadxml"
```

Then call the existing test extension from MicroSIP. If FreeSWITCH does not reach
the `default` context for that account, check the account's context before adding a
specific route; do not change the whole profile to `default` or expose arbitrary
default-context routes.

Do not expose the FreeSWITCH Event Socket to the public internet. This loop is a
development/demo path. Real basic-phone access still needs an inbound SIP trunk or
GSM-to-SIP gateway, and this setup does not provide live mobile-network access.
