"""HTTP adapters for the existing Kinyarwanda STT and TTS notebook functions."""

import hmac
import io
import threading
import uuid
import wave
from pathlib import Path
from typing import Any, Callable

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

MAX_AUDIO_BYTES = 10 * 1024 * 1024
PHONE_SAMPLE_RATE = 8000


def _authorization_dependency(api_key: str) -> Callable[..., None]:
    if not api_key:
        raise ValueError("A voice API key is required to expose the Colab service.")

    def authorize(x_voice_api_key: str = Header(default="")):
        if not hmac.compare_digest(x_voice_api_key, api_key):
            raise HTTPException(status_code=401, detail="Invalid voice API key.")

    return authorize


def _wav_info(data: bytes) -> tuple[int, int, int]:
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            if wav.getcomptype() != "NONE":
                raise ValueError("Compressed WAV is not supported.")
            if wav.getnframes() == 0:
                raise ValueError("Audio WAV is empty.")
            return wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
    except (wave.Error, EOFError) as exc:
        raise ValueError("Audio must be a valid PCM WAV file.") from exc


def validate_phone_wav(data: bytes) -> None:
    channels, sample_width, sample_rate = _wav_info(data)
    if channels != 1 or sample_width != 2 or sample_rate not in {8000, 16000}:
        raise ValueError("Input must be mono, 16-bit PCM WAV at 8 kHz or 16 kHz.")


def validate_freeswitch_wav(data: bytes) -> None:
    channels, sample_width, sample_rate = _wav_info(data)
    if channels != 1 or sample_width != 2 or sample_rate != PHONE_SAMPLE_RATE:
        raise ValueError("Output must be mono, 16-bit PCM WAV at 8 kHz for FreeSWITCH.")


class SynthesisRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    speed: float = Field(default=1.0, gt=0, le=2.0)


def create_stt_app(
    transcribe_checked: Callable[[Any, int], str],
    decode_audio: Callable[[bytes], tuple[Any, int]],
    api_key: str,
) -> FastAPI:
    """Create an authenticated API around transcribe_kinyarwanda_checked()."""
    app = FastAPI(title="IHUTE Kinyarwanda STT")
    authorize = _authorization_dependency(api_key)
    model_lock = threading.Lock()

    @app.get("/health")
    def health():
        return {"status": "ready", "language": "rw"}

    @app.post("/transcribe")
    async def transcribe(
        audio: UploadFile = File(...),
        _: None = Depends(authorize),
    ):
        if not audio.filename:
            raise HTTPException(status_code=400, detail="Choose a WAV audio recording.")
        if audio.content_type not in {"audio/wav", "audio/x-wav"}:
            raise HTTPException(status_code=415, detail="Upload a WAV audio recording.")
        data = await audio.read(MAX_AUDIO_BYTES + 1)
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="Audio exceeds the 10 MB limit.")
        try:
            validate_phone_wav(data)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        def run_transcription():
            samples, sample_rate = decode_audio(data)
            if sample_rate != 16000:
                raise ValueError("STT audio decoder must return 16 kHz audio.")
            with model_lock:
                return transcribe_checked(samples, sample_rate)

        try:
            transcript = await run_in_threadpool(run_transcription)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not isinstance(transcript, str) or not transcript.strip():
            raise HTTPException(status_code=502, detail="STT returned an empty transcript.")
        return {"transcript": transcript.strip(), "language": "rw"}

    return app


def create_tts_app(
    synthesize_answer: Callable[..., tuple[str, str]],
    api_key: str,
) -> FastAPI:
    """Create an authenticated API around the existing synthesize_answer() function."""
    app = FastAPI(title="IHUTE Kinyarwanda TTS")
    authorize = _authorization_dependency(api_key)
    model_lock = threading.Lock()

    @app.get("/health")
    def health():
        return {"status": "ready", "language": "rw", "sample_rate": PHONE_SAMPLE_RATE}

    @app.post("/synthesize")
    async def synthesize(
        body: SynthesisRequest,
        _: None = Depends(authorize),
    ):
        if not body.text.strip():
            raise HTTPException(status_code=422, detail="Text to synthesize cannot be blank.")

        def run_synthesis():
            with model_lock:
                return synthesize_answer(
                    body.text.strip(),
                    name=f"ihute_voice_{uuid.uuid4().hex}",
                    speed=body.speed,
                )

        path_24k, path_8k = await run_in_threadpool(run_synthesis)
        try:
            audio = Path(path_8k).read_bytes()
            validate_freeswitch_wav(audio)
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="TTS did not produce valid 8 kHz PCM WAV audio.") from exc
        finally:
            for path in (path_24k, path_8k):
                try:
                    Path(path).unlink()
                except FileNotFoundError:
                    pass
        return Response(
            content=audio,
            media_type="audio/wav",
            headers={
                "X-Audio-Sample-Rate": str(PHONE_SAMPLE_RATE),
                "X-Audio-Channels": "1",
                "X-Audio-Format": "pcm_s16le",
            },
        )

    return app
