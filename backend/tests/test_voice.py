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


def test_freeswitch_bridge_speaks_retry_prompt_after_empty_transcript(tmp_path, monkeypatch, capsys):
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
    stderr = capsys.readouterr().err
    assert "HTTP 422" in stderr
    assert "retry prompt" in stderr


def test_freeswitch_bridge_speaks_unavailable_prompt_after_service_bad_gateway(tmp_path, monkeypatch, capsys):
    input_audio = tmp_path / "question.wav"
    output_audio = tmp_path / "answer.wav"
    input_audio.write_bytes(wav_bytes())
    response_audio = wav_bytes()
    requests = []

    def fake_post(url, **kwargs):
        requests.append((url, kwargs))
        if url.endswith("/api/voice/turn"):
            return httpx.Response(502, json={"detail": "Kinyarwanda speech recognition is unavailable."})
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
    assert requests[1][1]["json"]["text"] == freeswitch_voice_bridge.UNAVAILABLE_PROMPT_RW
    stderr = capsys.readouterr().err
    assert "HTTP 502" in stderr
    assert "unavailable prompt" in stderr


def test_freeswitch_bridge_writes_status_file_for_background_call(tmp_path, monkeypatch):
    status_file = tmp_path / "bridge.status"

    def fake_process_recording(*_args):
        return None

    monkeypatch.setattr(freeswitch_voice_bridge, "process_recording", fake_process_recording)

    result = freeswitch_voice_bridge.main(
        ["question.wav", "answer.wav", "--status-file", str(status_file)]
    )

    assert result == 0
    assert status_file.read_text(encoding="ascii") == "0"


def test_freeswitch_bridge_writes_log_file_on_failure(tmp_path, monkeypatch):
    log_file = tmp_path / "bridge.log"
    status_file = tmp_path / "bridge.status"

    def fake_process_recording(*_args):
        raise freeswitch_voice_bridge.VoiceBridgeError("Service unavailable")

    monkeypatch.setattr(freeswitch_voice_bridge, "process_recording", fake_process_recording)

    result = freeswitch_voice_bridge.main(
        [
            str(tmp_path / "question.wav"),
            str(tmp_path / "answer.wav"),
            "--status-file",
            str(status_file),
            "--log-file",
            str(log_file),
        ]
    )

    assert result == 1
    assert status_file.read_text(encoding="ascii") == "1"
    assert "Service unavailable" in log_file.read_text(encoding="utf-8")


def test_freeswitch_bridge_cleans_up_files_when_cancelled(tmp_path, monkeypatch):
    input_wav = tmp_path / "question.wav"
    output_wav = tmp_path / "answer.wav"
    status_file = tmp_path / "bridge.status"
    log_file = tmp_path / "bridge.log"
    cancel_file = tmp_path / "bridge.cancel"
    input_wav.write_bytes(wav_bytes())

    def fake_process_recording(_in, out, *_args):
        out.write_bytes(wav_bytes())
        cancel_file.write_bytes(b"")

    monkeypatch.setattr(freeswitch_voice_bridge, "process_recording", fake_process_recording)

    result = freeswitch_voice_bridge.main(
        [
            str(input_wav),
            str(output_wav),
            "--status-file",
            str(status_file),
            "--log-file",
            str(log_file),
            "--cancel-file",
            str(cancel_file),
        ]
    )

    assert result == 0
    for path in (input_wav, output_wav, status_file, log_file, cancel_file):
        assert not path.exists()


def test_voice_turn_handles_thanks_and_greetings_without_rag(monkeypatch):
    client = backend_client(monkeypatch)
    output_audio = wav_bytes()
    synthesized = []

    async def fake_transcribe(_audio):
        return "Murakoze."

    async def fail_if_rag_called(**_kwargs):
        raise AssertionError("RAG should not be called for conversational thanks")

    async def fake_synthesize(text, speed=1.0):
        synthesized.append(text)
        return output_audio

    monkeypatch.setattr(voice_routes, "transcribe_with_colab", fake_transcribe)
    monkeypatch.setattr(voice_routes, "ask_ihute", fail_if_rag_called)
    monkeypatch.setattr(voice_routes, "synthesize_with_colab", fake_synthesize)

    response = client.post(
        "/api/voice/turn",
        headers={"X-Voice-API-Key": VOICE_KEY},
        files={"audio": ("call.wav", wav_bytes(), "audio/wav")},
    )

    assert response.status_code == 200
    assert "Murakaza neza" in synthesized[0]
    assert "x-ihute-end-call" not in response.headers


def test_voice_turn_marks_goodbye_to_end_call(monkeypatch):
    client = backend_client(monkeypatch)
    output_audio = wav_bytes()
    synthesized = []

    async def fake_transcribe(_audio):
        return "Murabeho!"

    async def fail_if_rag_called(**_kwargs):
        raise AssertionError("RAG should not be called for goodbye")

    async def fake_synthesize(text, speed=1.0):
        synthesized.append(text)
        return output_audio

    monkeypatch.setattr(voice_routes, "transcribe_with_colab", fake_transcribe)
    monkeypatch.setattr(voice_routes, "ask_ihute", fail_if_rag_called)
    monkeypatch.setattr(voice_routes, "synthesize_with_colab", fake_synthesize)

    response = client.post(
        "/api/voice/turn",
        headers={"X-Voice-API-Key": VOICE_KEY},
        files={"audio": ("call.wav", wav_bytes(), "audio/wav")},
    )

    assert response.status_code == 200
    assert response.headers["x-ihute-end-call"] == "true"
    assert "Murakoze guhamagara IHUTE" in synthesized[0]


def test_voice_turn_still_routes_farming_questions_with_thanks_to_rag(monkeypatch):
    client = backend_client(monkeypatch)
    output_audio = wav_bytes()
    rag_calls = []

    async def fake_transcribe(_audio):
        return "Murakoze, ibigori byanjye bifite indwara ki?"

    async def fake_ask_ihute(question, reply_language):
        rag_calls.append((question, reply_language))
        return {"answer": "Reba amababi y'ibigori."}

    async def fake_synthesize(text, speed=1.0):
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
    assert rag_calls == [("Murakoze, ibigori byanjye bifite indwara ki?", "rw")]


def test_freeswitch_bridge_writes_end_call_file_when_header_set(tmp_path, monkeypatch):
    input_audio = tmp_path / "question.wav"
    output_audio = tmp_path / "answer.wav"
    end_call_file = tmp_path / "bridge.end"
    input_audio.write_bytes(wav_bytes())

    def fake_post(*_args, **_kwargs):
        return httpx.Response(
            200,
            headers={"content-type": "audio/wav", "x-ihute-end-call": "true"},
            content=wav_bytes(),
        )

    monkeypatch.setattr(freeswitch_voice_bridge.httpx, "post", fake_post)
    freeswitch_voice_bridge.process_recording(
        input_audio,
        output_audio,
        "http://127.0.0.1:8000",
        VOICE_KEY,
        end_call_file=end_call_file,
    )

    assert output_audio.exists()
    assert end_call_file.exists()


def test_voice_answer_endpoint_runs_rag_and_synthesizes(monkeypatch):
    client = backend_client(monkeypatch)
    output_audio = wav_bytes()
    calls = {}

    async def fake_ask_ihute(question, reply_language):
        calls["question"] = question
        calls["language"] = reply_language
        return {"answer": "Koresha imbuto nziza."}

    async def fake_synthesize(text, speed=1.0):
        calls["answer"] = text
        return output_audio

    monkeypatch.setattr(voice_routes, "ask_ihute", fake_ask_ihute)
    monkeypatch.setattr(voice_routes, "synthesize_with_colab", fake_synthesize)

    response = client.post(
        "/api/voice/answer",
        headers={"X-Voice-API-Key": VOICE_KEY},
        json={"question": "Ni gute nakumira indwara y'ibishyimbo?"},
    )

    assert response.status_code == 200
    assert response.content == output_audio
    assert calls == {
        "question": "Ni gute nakumira indwara y'ibishyimbo?",
        "language": "rw",
        "answer": "Koresha imbuto nziza.",
    }


def test_trim_wav_silence_shortens_trailing_silence():
    sample_rate = 8000
    speech = np.full(sample_rate, 3000, dtype=np.int16)
    silence = np.zeros(sample_rate * 5, dtype=np.int16)
    combined = np.concatenate([silence, speech, silence])

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(combined.tobytes())

    original = buffer.getvalue()
    trimmed = freeswitch_voice_bridge.trim_wav_silence(original)
    assert len(trimmed) < len(original) // 2


def test_interactive_bridge_uses_cached_wav_for_murakoze_without_searching(tmp_path, monkeypatch):
    input_audio = tmp_path / "question.wav"
    output_audio = tmp_path / "answer.wav"
    searching_file = tmp_path / "bridge.searching"
    sounds_dir = tmp_path / "sounds"
    sounds_dir.mkdir()
    cached_thanks = wav_bytes()
    (sounds_dir / "ihute_thanks.wav").write_bytes(cached_thanks)
    input_audio.write_bytes(wav_bytes())
    calls = []

    def fake_post(url, **kwargs):
        calls.append(url)
        return httpx.Response(200, json={"transcript": "Murakoze.", "language": "rw"})

    monkeypatch.setattr(freeswitch_voice_bridge.httpx, "post", fake_post)
    freeswitch_voice_bridge.process_interactive_recording(
        input_audio,
        output_audio,
        "http://127.0.0.1:8000",
        VOICE_KEY,
        searching_file=searching_file,
        sounds_dir=sounds_dir,
    )

    assert calls == ["http://127.0.0.1:8000/api/voice/transcribe"]
    assert not searching_file.exists()
    assert output_audio.read_bytes() == cached_thanks


def test_interactive_bridge_marks_searching_and_calls_answer_for_farming_question(tmp_path, monkeypatch):
    input_audio = tmp_path / "question.wav"
    output_audio = tmp_path / "answer.wav"
    searching_file = tmp_path / "bridge.searching"
    input_audio.write_bytes(wav_bytes())
    answer_audio = wav_bytes()
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if url.endswith("/api/voice/transcribe"):
            assert not searching_file.exists()
            return httpx.Response(200, json={"transcript": "Ibigori byanjye bifite ibibara.", "language": "rw"})
        assert searching_file.exists()
        return httpx.Response(200, headers={"content-type": "audio/wav"}, content=answer_audio)

    monkeypatch.setattr(freeswitch_voice_bridge.httpx, "post", fake_post)
    freeswitch_voice_bridge.process_interactive_recording(
        input_audio,
        output_audio,
        "http://127.0.0.1:8000",
        VOICE_KEY,
        searching_file=searching_file,
    )

    assert [url for url, _ in calls] == [
        "http://127.0.0.1:8000/api/voice/transcribe",
        "http://127.0.0.1:8000/api/voice/answer",
    ]
    assert searching_file.exists()
    assert output_audio.read_bytes() == answer_audio
