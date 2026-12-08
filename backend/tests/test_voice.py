import asyncio
import io
import wave

import httpx
import numpy as np
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import freeswitch_voice_bridge
import voice_colab_api
import voice_routes


VOICE_KEY = "test-voice-key"


def wav_bytes(sample_rate=8000, channels=1, sample_width=2):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(sample_width)
        wav.setframerate(sample_rate)
        wav.writeframes(np.zeros(sample_rate // 10 * channels * sample_width, dtype=np.uint8).tobytes())
    return buffer.getvalue()


def backend_client(monkeypatch):
    monkeypatch.setenv("IHUTE_VOICE_API_KEY", VOICE_KEY)
    app = FastAPI()
    app.include_router(voice_routes.router)
    return TestClient(app)


def test_transcribe_requires_voice_key(monkeypatch):
    client = backend_client(monkeypatch)
    response = client.post(
        "/api/voice/transcribe",
        files={"audio": ("call.wav", wav_bytes(), "audio/wav")},
    )
    assert response.status_code == 401


def test_transcribe_returns_kinyarwanda_text(monkeypatch):
    client = backend_client(monkeypatch)

    async def fake_transcribe(_audio):
        return "Ibishyimbo byanjye bifite ibibara."

    monkeypatch.setattr(voice_routes, "transcribe_with_colab", fake_transcribe)
    response = client.post(
        "/api/voice/transcribe",
        headers={"X-Voice-API-Key": VOICE_KEY},
        files={"audio": ("call.wav", wav_bytes(), "audio/wav")},
    )

    assert response.status_code == 200
    assert response.json() == {
        "transcript": "Ibishyimbo byanjye bifite ibibara.",
        "language": "rw",
    }


def test_voice_health_reports_missing_service_configuration(monkeypatch):
    client = backend_client(monkeypatch)
    monkeypatch.delenv("IHUTE_STT_URL", raising=False)
    monkeypatch.delenv("IHUTE_TTS_URL", raising=False)

    response = client.get("/api/voice/health")

    assert response.status_code == 200
    assert response.json()["status"] == "not_configured"


def test_voice_health_reports_configured_services(monkeypatch):
    client = backend_client(monkeypatch)
    monkeypatch.setenv("IHUTE_STT_URL", "https://stt.example")
    monkeypatch.setenv("IHUTE_TTS_URL", "https://tts.example")

    response = client.get("/api/voice/health")

    assert response.status_code == 200
    assert response.json()["status"] == "configured"


def test_assistant_voice_routes_require_a_user_token(monkeypatch):
    client = backend_client(monkeypatch)

    def reject_user():
        raise HTTPException(status_code=401, detail="Not authenticated")

    client.app.dependency_overrides[voice_routes.get_current_user] = reject_user
    transcribe_response = client.post(
        "/api/voice/assistant/transcribe",
        files={"audio": ("question.wav", wav_bytes(), "audio/wav")},
    )
    synthesize_response = client.post(
        "/api/voice/assistant/synthesize",
        json={"text": "Muraho muhinzi."},
    )

    assert transcribe_response.status_code == 401
    assert synthesize_response.status_code == 401


def test_authenticated_assistant_voice_routes_do_not_require_client_voice_key(monkeypatch):
    client = backend_client(monkeypatch)
    client.app.dependency_overrides[voice_routes.get_current_user] = lambda: object()
    output_audio = wav_bytes()

    async def fake_transcribe(_audio):
        assert _audio.startswith(b"RIFF")
        return "Ibishyimbo byanjye bifite ibibara."

    async def fake_synthesize(_text, speed=1.0):
        assert _text == "Muraho muhinzi."
        assert speed == 1.0
        return output_audio

    monkeypatch.setattr(voice_routes, "transcribe_with_colab", fake_transcribe)
    monkeypatch.setattr(voice_routes, "synthesize_with_colab", fake_synthesize)
    transcribe_response = client.post(
        "/api/voice/assistant/transcribe",
        files={"audio": ("question.wav", wav_bytes(), "audio/wav")},
    )
    synthesize_response = client.post(
        "/api/voice/assistant/synthesize",
        json={"text": "Muraho muhinzi."},
    )

    assert transcribe_response.status_code == 200
    assert transcribe_response.json() == {
        "transcript": "Ibishyimbo byanjye bifite ibibara.",
        "language": "rw",
    }
    assert synthesize_response.status_code == 200
    assert synthesize_response.headers["content-type"] == "audio/wav"
    assert synthesize_response.content == output_audio


def test_voice_turn_uses_kinyarwanda_rag_and_returns_telephone_wav(monkeypatch):
    client = backend_client(monkeypatch)
    output_audio = wav_bytes()
    calls = {}

    async def fake_transcribe(_audio):
        return "Ni gute nakumira indwara y'ibishyimbo?"

    async def fake_ask_ihute(question, reply_language):
        calls["question"] = question
        calls["language"] = reply_language
        return {"answer": "Koresha imbuto nziza kandi ukuremo ibihingwa byanduye."}

    async def fake_synthesize(text, speed=1.0):
        calls["answer"] = text
        calls["speed"] = speed
        return output_audio

    monkeypatch.setattr(voice_routes, "transcribe_with_colab", fake_transcribe)
    monkeypatch.setattr(voice_routes, "ask_ihute", fake_ask_ihute)
    monkeypatch.setattr(voice_routes, "synthesize_with_colab", fake_synthesize)
    response = client.post(
        "/api/voice/turn",
        headers={"X-Voice-API-Key": VOICE_KEY},
        files={"audio": ("call.wav", wav_bytes(), "audio/wav")},
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["x-audio-sample-rate"] == "8000"
    assert response.content == output_audio
    assert calls == {
        "question": "Ni gute nakumira indwara y'ibishyimbo?",
        "language": "rw",
        "answer": "Koresha imbuto nziza kandi ukuremo ibihingwa byanduye.",
        "speed": 1.0,
    }


def test_transcribe_rejects_non_telephone_audio(monkeypatch):
    client = backend_client(monkeypatch)
    response = client.post(
        "/api/voice/transcribe",
        headers={"X-Voice-API-Key": VOICE_KEY},
        files={"audio": ("call.wav", wav_bytes(sample_rate=44100), "audio/wav")},
    )
    assert response.status_code == 400


def test_empty_stt_result_is_a_retryable_unprocessable_turn(monkeypatch):
    monkeypatch.setenv("IHUTE_VOICE_API_KEY", VOICE_KEY)
    monkeypatch.setenv("IHUTE_STT_URL", "https://stt.example")

    class EmptyTranscriptClient:
        def __init__(self, timeout):
            assert timeout == 120

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return httpx.Response(
                200,
                json={"transcript": "", "language": "rw"},
            )

    monkeypatch.setattr(voice_routes.httpx, "AsyncClient", EmptyTranscriptClient)
    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(voice_routes.transcribe_with_colab(wav_bytes()))

    assert exc_info.value.status_code == 422


def test_colab_stt_adapter_authenticates_and_uses_existing_function():
    received = {}
    audio = wav_bytes(sample_rate=16000)

    def decode_audio(_data):
        return np.zeros(1600, dtype=np.float32), 16000

    def transcribe_checked(samples, sample_rate):
        received["samples"] = samples
        received["sample_rate"] = sample_rate
        return "Muraho muhinzi."

    app = voice_colab_api.create_stt_app(transcribe_checked, decode_audio, VOICE_KEY)
    response = TestClient(app).post(
        "/transcribe",
        headers={"X-Voice-API-Key": VOICE_KEY},
        files={"audio": ("call.wav", audio, "audio/wav")},
    )

    assert response.status_code == 200
    assert response.json() == {"transcript": "Muraho muhinzi.", "language": "rw"}
    assert received["sample_rate"] == 16000


def test_colab_tts_adapter_returns_existing_telephone_wav(tmp_path):
    telephone_audio = wav_bytes()
    source_audio = tmp_path / "answer_24k.wav"
    phone_audio = tmp_path / "answer_8k.wav"
    source_audio.write_bytes(wav_bytes(sample_rate=24000))
    phone_audio.write_bytes(telephone_audio)
    received = {}

    def synthesize_answer(text, name, speed):
        received.update(text=text, name=name, speed=speed)
        return str(source_audio), str(phone_audio)

    app = voice_colab_api.create_tts_app(synthesize_answer, VOICE_KEY)
    response = TestClient(app).post(
        "/synthesize",
        headers={"X-Voice-API-Key": VOICE_KEY},
        json={"text": "Muraho muhinzi.", "speed": 0.95},
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert response.headers["x-audio-sample-rate"] == "8000"
    assert response.content == telephone_audio
    assert received["text"] == "Muraho muhinzi."
    assert received["speed"] == 0.95
    assert not source_audio.exists()
    assert not phone_audio.exists()


def test_freeswitch_bridge_posts_recording_and_saves_valid_response(tmp_path, monkeypatch):
    input_audio = tmp_path / "question.wav"
    output_audio = tmp_path / "answer.wav"
    input_audio.write_bytes(wav_bytes())
    response_audio = wav_bytes()
    request_data = {}

    def fake_post(url, files, headers, timeout):
        request_data.update(url=url, files=files, headers=headers, timeout=timeout)
        return httpx.Response(
            200,
            headers={"content-type": "audio/wav"},
            content=response_audio,
        )

    monkeypatch.setattr(freeswitch_voice_bridge.httpx, "post", fake_post)
    freeswitch_voice_bridge.process_recording(
        input_audio,
        output_audio,
        "http://127.0.0.1:8000",
        VOICE_KEY,
    )

    assert output_audio.read_bytes() == response_audio
    assert request_data["url"] == "http://127.0.0.1:8000/api/voice/turn"
    assert request_data["headers"] == {"X-Voice-API-Key": VOICE_KEY}
    assert request_data["timeout"] == 420


def test_freeswitch_bridge_rejects_non_telephone_output(tmp_path, monkeypatch):
    input_audio = tmp_path / "question.wav"
    output_audio = tmp_path / "answer.wav"
    input_audio.write_bytes(wav_bytes())

    def fake_post(*_args, **_kwargs):
        return httpx.Response(
            200,
            headers={"content-type": "audio/wav"},
            content=wav_bytes(sample_rate=24000),
        )

    monkeypatch.setattr(freeswitch_voice_bridge.httpx, "post", fake_post)
    with pytest.raises(ValueError, match="8 kHz"):
        freeswitch_voice_bridge.process_recording(
            input_audio,
            output_audio,
            "http://127.0.0.1:8000",
            VOICE_KEY,
        )
    assert not output_audio.exists()


def test_freeswitch_bridge_speaks_retry_prompt_after_empty_transcript(tmp_path, monkeypatch):
    input_audio = tmp_path / "question.wav"
    output_audio = tmp_path / "answer.wav"
    input_audio.write_bytes(wav_bytes())
    response_audio = wav_bytes()
    requests = []

    def fake_post(url, **kwargs):
        requests.append((url, kwargs))
        if url.endswith("/api/voice/turn"):
            return httpx.Response(422, json={"detail": "No Kinyarwanda speech was recognized."})
        return httpx.Response(
            200,
            headers={"content-type": "audio/wav"},
            content=response_audio,
        )

    monkeypatch.setattr(freeswitch_voice_bridge.httpx, "post", fake_post)
    freeswitch_voice_bridge.process_recording(
        input_audio,
        output_audio,
        "http://127.0.0.1:8000",
        VOICE_KEY,
    )

    assert output_audio.read_bytes() == response_audio
    assert requests[1][0] == "http://127.0.0.1:8000/api/voice/synthesize"
    assert requests[1][1]["json"]["text"] == freeswitch_voice_bridge.RETRY_PROMPT_RW
