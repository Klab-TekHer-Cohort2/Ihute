import hmac
import os

import httpx
from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from assistant_routes import ask_ihute
from deps import get_current_user
from models import User
from voice_colab_api import MAX_AUDIO_BYTES, validate_freeswitch_wav, validate_phone_wav
from voice_intent import classify_conversational_turn

router = APIRouter(prefix="/api/voice", tags=["voice"])


class TranscriptionOut(BaseModel):
    transcript: str
    language: str = "rw"


class SynthesisRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    speed: float = Field(default=1.0, gt=0, le=2.0)


class AnswerRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


def _voice_api_key() -> str:
    key = (os.getenv("IHUTE_VOICE_API_KEY") or "").strip()
    if not key:
        raise HTTPException(status_code=503, detail="Voice API key is not configured.")
    return key


def authorize_voice_request(x_voice_api_key: str = Header(default="")) -> None:
    key = _voice_api_key()
    if not hmac.compare_digest(x_voice_api_key, key):
        raise HTTPException(status_code=401, detail="Invalid voice API key.")


def _service_url(env_name: str, endpoint: str) -> str:
    base_url = (os.getenv(env_name) or "").strip().rstrip("/")
    if not base_url.startswith(("https://", "http://")):
        raise HTTPException(status_code=503, detail=f"{env_name} is not configured with an HTTP URL.")
    return f"{base_url}/{endpoint}"


async def transcribe_with_colab(audio_data: bytes) -> str:
    key = _voice_api_key()
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                _service_url("IHUTE_STT_URL", "transcribe"),
                files={"audio": ("call.wav", audio_data, "audio/wav")},
                headers={"X-Voice-API-Key": key},
            )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Kinyarwanda speech recognition timed out.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Kinyarwanda speech recognition is unavailable.") from exc

    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Kinyarwanda speech recognition is unavailable.")
    try:
        result = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Speech recognition returned an invalid response.") from exc

    transcript = result.get("transcript") if isinstance(result, dict) else None
    if not isinstance(transcript, str) or not transcript.strip() or result.get("language") != "rw":
        raise HTTPException(status_code=422, detail="No Kinyarwanda speech was recognized.")
    return transcript.strip()


async def synthesize_with_colab(text: str, speed: float = 1.0) -> bytes:
    key = _voice_api_key()
    try:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(
                _service_url("IHUTE_TTS_URL", "synthesize"),
                json={"text": text, "speed": speed},
                headers={"X-Voice-API-Key": key},
            )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Kinyarwanda speech synthesis timed out.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Kinyarwanda speech synthesis is unavailable.") from exc

    content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if response.status_code >= 400 or content_type != "audio/wav":
        raise HTTPException(status_code=502, detail="Speech synthesis did not return WAV audio.")
    try:
        validate_freeswitch_wav(response.content)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Speech synthesis returned an unsupported audio format.") from exc
    return response.content


async def _read_phone_recording(audio: UploadFile) -> bytes:
    if not audio.filename:
        raise HTTPException(status_code=400, detail="Choose a WAV call recording.")
    if audio.content_type not in {"audio/wav", "audio/x-wav"}:
        raise HTTPException(status_code=415, detail="Upload a WAV call recording.")
    data = await audio.read(MAX_AUDIO_BYTES + 1)
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Call recording exceeds the 10 MB limit.")
    try:
        validate_phone_wav(data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return data


def _audio_response(data: bytes, end_call: bool = False) -> Response:
    headers = {
        "X-Audio-Sample-Rate": "8000",
        "X-Audio-Channels": "1",
        "X-Audio-Format": "pcm_s16le",
    }
    if end_call:
        headers["X-IHUTE-End-Call"] = "true"
    return Response(
        content=data,
        media_type="audio/wav",
        headers=headers,
    )


@router.get("/health")
def voice_health():
    return {
        "status": "configured" if (
            os.getenv("IHUTE_STT_URL") and os.getenv("IHUTE_TTS_URL") and os.getenv("IHUTE_VOICE_API_KEY")
        ) else "not_configured",
        "language": "rw",
        "input_audio": "mono PCM WAV, 8 or 16 kHz",
        "output_audio": "mono PCM WAV, 8 kHz, 16-bit",
    }


@router.post("/transcribe", response_model=TranscriptionOut)
async def transcribe(
    audio: UploadFile = File(...),
    _: None = Depends(authorize_voice_request),
):
    data = await _read_phone_recording(audio)
    return {"transcript": await transcribe_with_colab(data), "language": "rw"}


@router.post("/assistant/transcribe", response_model=TranscriptionOut)
async def assistant_transcribe(
    audio: UploadFile = File(...),
    _: User = Depends(get_current_user),
):
    data = await _read_phone_recording(audio)
    return {"transcript": await transcribe_with_colab(data), "language": "rw"}


@router.post("/synthesize")
async def synthesize(
    body: SynthesisRequest,
    _: None = Depends(authorize_voice_request),
):
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Text to synthesize cannot be blank.")
    return _audio_response(await synthesize_with_colab(text, body.speed))


@router.post("/assistant/synthesize")
async def assistant_synthesize(
    body: SynthesisRequest,
    _: User = Depends(get_current_user),
):
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Text to synthesize cannot be blank.")
    return _audio_response(await synthesize_with_colab(text, body.speed))


@router.post("/answer")
async def voice_answer(
    body: AnswerRequest,
    _: None = Depends(authorize_voice_request),
):
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question cannot be blank.")
    conversational = classify_conversational_turn(question)
    if conversational is not None:
        _, reply_text, end_call, _ = conversational
        response_audio = await synthesize_with_colab(reply_text)
        return _audio_response(response_audio, end_call=end_call)

    rag_result = await ask_ihute(question=question, reply_language="rw")
    answer = rag_result.get("answer") if isinstance(rag_result, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        raise HTTPException(status_code=502, detail="The agricultural assistant returned no answer.")
    response_audio = await synthesize_with_colab(answer.strip())
    return _audio_response(response_audio)


@router.post("/turn")
async def voice_turn(
    audio: UploadFile = File(...),
    _: None = Depends(authorize_voice_request),
):
    recording = await _read_phone_recording(audio)
    transcript = await transcribe_with_colab(recording)
    conversational = classify_conversational_turn(transcript)
    if conversational is not None:
        _, reply_text, end_call, _ = conversational
        response_audio = await synthesize_with_colab(reply_text)
        return _audio_response(response_audio, end_call=end_call)

    rag_result = await ask_ihute(question=transcript, reply_language="rw")
    answer = rag_result.get("answer") if isinstance(rag_result, dict) else None
    if not isinstance(answer, str) or not answer.strip():
        raise HTTPException(status_code=502, detail="The agricultural assistant returned no answer.")
    response_audio = await synthesize_with_colab(answer.strip())
    return _audio_response(response_audio)
