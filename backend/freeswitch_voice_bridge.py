"""Send one FreeSWITCH WAV recording to IHUTE and save the spoken response."""

import argparse
from array import array
import io
import math
import os
import sys
import wave
from pathlib import Path

import httpx
from dotenv import load_dotenv

from voice_colab_api import MAX_AUDIO_BYTES, validate_freeswitch_wav, validate_phone_wav
from voice_intent import RETRY_PROMPT_RW, UNAVAILABLE_PROMPT_RW, classify_conversational_turn

REQUEST_TIMEOUT_SECONDS = 420


class VoiceBridgeError(Exception):
    pass


def _write_output_wav(output_path: Path, answer_audio: bytes) -> None:
    validate_freeswitch_wav(answer_audio)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_name(f"{output_path.name}.tmp")
    try:
        temporary_path.write_bytes(answer_audio)
        temporary_path.replace(output_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def _cached_wav_bytes(sounds_dir: Path | None, filename: str) -> bytes | None:
    if sounds_dir is None:
        return None
    candidate = sounds_dir / filename
    if not candidate.is_file():
        return None
    try:
        audio = candidate.read_bytes()
        validate_freeswitch_wav(audio)
        return audio
    except (OSError, ValueError):
        return None


def _synthesize_or_cached(
    backend_url: str,
    api_key: str,
    text: str,
    sounds_dir: Path | None = None,
    cached_filename: str | None = None,
) -> bytes:
    if cached_filename:
        cached = _cached_wav_bytes(sounds_dir, cached_filename)
        if cached is not None:
            return cached
    try:
        response = httpx.post(
            f"{backend_url.rstrip('/')}/api/voice/synthesize",
            json={"text": text, "speed": 1.0},
            headers={"X-Voice-API-Key": api_key},
            timeout=120,
        )
    except httpx.TimeoutException as exc:
        raise VoiceBridgeError("Could not generate the Kinyarwanda prompt in time.") from exc
    except httpx.HTTPError as exc:
        raise VoiceBridgeError("Could not generate the Kinyarwanda prompt.") from exc
    if response.status_code != 200:
        raise VoiceBridgeError(f"Kinyarwanda prompt service returned HTTP {response.status_code}.")
    if response.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "audio/wav":
        raise VoiceBridgeError("IHUTE did not return WAV audio.")
    return response.content


def trim_wav_silence(data: bytes) -> bytes:
    """Trim leading and trailing silence from mono PCM16 WAV to speed up STT."""
    with wave.open(io.BytesIO(data), "rb") as wav:
        channels = wav.getnchannels()
        sample_width = wav.getsampwidth()
        sample_rate = wav.getframerate()
        nframes = wav.getnframes()
        raw_frames = wav.readframes(nframes)

    if channels != 1 or sample_width != 2 or nframes <= sample_rate:
        return data

    samples = array("h")
    samples.frombytes(raw_frames)
    if sys.byteorder != "little":
        samples.byteswap()

    frame_len = max(1, sample_rate // 20)  # 50 ms windows
    rms_values: list[float] = []
    for start in range(0, len(samples), frame_len):
        chunk = samples[start : start + frame_len]
        if not chunk:
            continue
        mean_square = sum(sample * sample for sample in chunk) / len(chunk)
        rms_values.append(math.sqrt(mean_square))

    if len(rms_values) < 10:
        return data

    noise_floor = sorted(rms_values)[len(rms_values) // 5]
    threshold = max(250.0, noise_floor * 2.5)
    active = [idx for idx, rms in enumerate(rms_values) if rms >= threshold]
    if not active:
        return data

    pad_frames = 6  # 300 ms padding on both sides
    first_frame = max(0, active[0] - pad_frames)
    last_frame = min(len(rms_values) - 1, active[-1] + pad_frames)
    if last_frame - first_frame + 1 >= int(len(rms_values) * 0.9):
        return data

    start_sample = first_frame * frame_len
    end_sample = min(len(samples), (last_frame + 1) * frame_len)
    if end_sample - start_sample < int(sample_rate * 0.6):
        return data

    trimmed = array("h", samples[start_sample:end_sample])
    if sys.byteorder != "little":
        trimmed.byteswap()

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out_wav:
        out_wav.setnchannels(1)
        out_wav.setsampwidth(2)
        out_wav.setframerate(sample_rate)
        out_wav.writeframes(trimmed.tobytes())
    return buffer.getvalue()


def _validate_bridge_args(input_path: Path, output_path: Path, backend_url: str, api_key: str) -> bytes:
    if not api_key:
        raise VoiceBridgeError("IHUTE_VOICE_API_KEY is not configured.")
    if not backend_url.startswith(("http://", "https://")):
        raise VoiceBridgeError("IHUTE_VOICE_BACKEND_URL must be an HTTP URL.")
    if input_path.suffix.lower() != ".wav" or output_path.suffix.lower() != ".wav":
        raise VoiceBridgeError("Input and output files must use the .wav extension.")
    if input_path.resolve() == output_path.resolve():
        raise VoiceBridgeError("Input and output paths must be different.")

    recording = input_path.read_bytes()
    if len(recording) > MAX_AUDIO_BYTES:
        raise VoiceBridgeError("Recording exceeds the 10 MB limit.")
    validate_phone_wav(recording)
    return recording


def process_recording(
    input_path: Path,
    output_path: Path,
    backend_url: str,
    api_key: str,
    end_call_file: Path | None = None,
) -> None:
    recording = _validate_bridge_args(input_path, output_path, backend_url, api_key)

    try:
        response = httpx.post(
            f"{backend_url.rstrip('/')}/api/voice/turn",
            files={"audio": (input_path.name, recording, "audio/wav")},
            headers={"X-Voice-API-Key": api_key},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except httpx.TimeoutException as exc:
        raise VoiceBridgeError("IHUTE took too long to answer.") from exc
    except httpx.HTTPError as exc:
        raise VoiceBridgeError("IHUTE voice service could not be reached.") from exc

    end_call = False
    if response.status_code in {422, 502, 503, 504}:
        prompt = RETRY_PROMPT_RW if response.status_code == 422 else UNAVAILABLE_PROMPT_RW
        prompt_kind = "retry" if response.status_code == 422 else "unavailable"
        print(
            f"IHUTE /api/voice/turn returned HTTP {response.status_code}; "
            f"using the {prompt_kind} prompt.",
            file=sys.stderr,
        )
        answer_audio = _synthesize_or_cached(backend_url, api_key, prompt)
    elif response.status_code != 200:
        raise VoiceBridgeError(f"IHUTE voice service returned HTTP {response.status_code}.")
    else:
        end_call = response.headers.get("x-ihute-end-call", "").strip().lower() == "true"
        print("IHUTE /api/voice/turn returned HTTP 200; assistant answer received.", file=sys.stderr)
        if response.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "audio/wav":
            raise VoiceBridgeError("IHUTE did not return WAV audio.")
        answer_audio = response.content

    _write_output_wav(output_path, answer_audio)

    if end_call and end_call_file is not None:
        end_call_file.parent.mkdir(parents=True, exist_ok=True)
        end_call_file.write_text("1", encoding="ascii")


def process_interactive_recording(
    input_path: Path,
    output_path: Path,
    backend_url: str,
    api_key: str,
    searching_file: Path | None = None,
    end_call_file: Path | None = None,
    sounds_dir: Path | None = None,
) -> None:
    """Two-stage FreeSWITCH turn: STT + intent check first, then RAG+TTS only for questions."""
    recording = trim_wav_silence(_validate_bridge_args(input_path, output_path, backend_url, api_key))
    base_url = backend_url.rstrip("/")

    try:
        stt_response = httpx.post(
            f"{base_url}/api/voice/transcribe",
            files={"audio": (input_path.name, recording, "audio/wav")},
            headers={"X-Voice-API-Key": api_key},
            timeout=120,
        )
    except httpx.TimeoutException as exc:
        raise VoiceBridgeError("IHUTE speech recognition took too long.") from exc
    except httpx.HTTPError as exc:
        raise VoiceBridgeError("IHUTE speech recognition could not be reached.") from exc

    if stt_response.status_code in {422, 502, 503, 504}:
        is_retry = stt_response.status_code == 422
        prompt = RETRY_PROMPT_RW if is_retry else UNAVAILABLE_PROMPT_RW
        cached_name = "ihute_retry.wav" if is_retry else "ihute_unavailable.wav"
        print(
            f"IHUTE /api/voice/transcribe returned HTTP {stt_response.status_code}; "
            f"using {'retry' if is_retry else 'unavailable'} prompt.",
            file=sys.stderr,
        )
        answer_audio = _synthesize_or_cached(backend_url, api_key, prompt, sounds_dir, cached_name)
        _write_output_wav(output_path, answer_audio)
        return

    if stt_response.status_code != 200:
        raise VoiceBridgeError(f"IHUTE speech recognition returned HTTP {stt_response.status_code}.")

    try:
        transcript = (stt_response.json().get("transcript") or "").strip()
    except ValueError as exc:
        raise VoiceBridgeError("IHUTE speech recognition returned invalid JSON.") from exc

    if not transcript:
        answer_audio = _synthesize_or_cached(backend_url, api_key, RETRY_PROMPT_RW, sounds_dir, "ihute_retry.wav")
        _write_output_wav(output_path, answer_audio)
        return

    conversational = classify_conversational_turn(transcript)
    if conversational is not None:
        intent_key, reply_text, end_call, cached_filename = conversational
        print(f"IHUTE conversational intent '{intent_key}' matched for transcript.", file=sys.stderr)
        answer_audio = _synthesize_or_cached(backend_url, api_key, reply_text, sounds_dir, cached_filename)
        _write_output_wav(output_path, answer_audio)
        if end_call and end_call_file is not None:
            end_call_file.parent.mkdir(parents=True, exist_ok=True)
            end_call_file.write_text("1", encoding="ascii")
        return

    if searching_file is not None:
        searching_file.parent.mkdir(parents=True, exist_ok=True)
        searching_file.write_text("1", encoding="ascii")

    try:
        answer_response = httpx.post(
            f"{base_url}/api/voice/answer",
            json={"question": transcript},
            headers={"X-Voice-API-Key": api_key},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except httpx.TimeoutException as exc:
        raise VoiceBridgeError("IHUTE took too long to answer.") from exc
    except httpx.HTTPError as exc:
        raise VoiceBridgeError("IHUTE voice service could not be reached.") from exc

    if answer_response.status_code in {422, 502, 503, 504}:
        print(
            f"IHUTE /api/voice/answer returned HTTP {answer_response.status_code}; using unavailable prompt.",
            file=sys.stderr,
        )
        answer_audio = _synthesize_or_cached(
            backend_url,
            api_key,
            UNAVAILABLE_PROMPT_RW,
            sounds_dir,
            "ihute_unavailable.wav",
        )
        _write_output_wav(output_path, answer_audio)
        return

    if answer_response.status_code != 200:
        raise VoiceBridgeError(f"IHUTE answer service returned HTTP {answer_response.status_code}.")
    if answer_response.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "audio/wav":
        raise VoiceBridgeError("IHUTE did not return WAV audio.")

    print("IHUTE /api/voice/answer returned HTTP 200; assistant answer received.", file=sys.stderr)
    _write_output_wav(output_path, answer_response.content)


def _cleanup_paths(*paths: Path | None) -> None:
    for path in paths:
        if path is not None:
            try:
                if path.exists():
                    path.unlink()
            except OSError:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_wav", type=Path)
    parser.add_argument("output_wav", type=Path)
    parser.add_argument("--status-file", type=Path)
    parser.add_argument("--log-file", type=Path)
    parser.add_argument("--cancel-file", type=Path)
    parser.add_argument("--end-call-file", type=Path)
    parser.add_argument("--searching-file", type=Path)
    parser.add_argument("--sounds-dir", type=Path)
    args = parser.parse_args(argv)

    load_dotenv(Path(__file__).with_name(".env"))
    backend_url = (os.getenv("IHUTE_VOICE_BACKEND_URL") or "http://127.0.0.1:8000").strip()
    api_key = (os.getenv("IHUTE_VOICE_API_KEY") or "").strip()
    exit_code = 0
    log_buffer = io.StringIO() if args.log_file else None
    original_stderr = sys.stderr

    class _TeeStderr:
        def write(self, data: str) -> int:
            original_stderr.write(data)
            if log_buffer is not None:
                log_buffer.write(data)
            return len(data)

        def flush(self) -> None:
            original_stderr.flush()

    if log_buffer is not None:
        sys.stderr = _TeeStderr()

    try:
        try:
            if args.searching_file is not None or args.sounds_dir is not None:
                process_interactive_recording(
                    args.input_wav,
                    args.output_wav,
                    backend_url,
                    api_key,
                    searching_file=args.searching_file,
                    end_call_file=args.end_call_file,
                    sounds_dir=args.sounds_dir,
                )
            elif args.end_call_file is not None:
                process_recording(
                    args.input_wav,
                    args.output_wav,
                    backend_url,
                    api_key,
                    end_call_file=args.end_call_file,
                )
            else:
                process_recording(args.input_wav, args.output_wav, backend_url, api_key)
        except (OSError, ValueError, VoiceBridgeError) as exc:
            print(f"IHUTE voice bridge failed: {exc}", file=sys.stderr)
            exit_code = 1
    finally:
        sys.stderr = original_stderr

    if args.log_file and log_buffer is not None:
        try:
            args.log_file.parent.mkdir(parents=True, exist_ok=True)
            args.log_file.write_text(log_buffer.getvalue(), encoding="utf-8")
        except OSError:
            pass

    if args.cancel_file and args.cancel_file.exists():
        _cleanup_paths(
            args.input_wav,
            args.output_wav,
            args.status_file,
            args.log_file,
            args.cancel_file,
            args.end_call_file,
            args.searching_file,
        )
        return exit_code

    if args.status_file:
        temporary_status = args.status_file.with_name(f"{args.status_file.name}.tmp")
        try:
            temporary_status.write_text(str(exit_code), encoding="ascii")
            temporary_status.replace(args.status_file)
        except OSError as exc:
            print(f"IHUTE voice bridge could not write its status file: {exc}", file=sys.stderr)
            exit_code = 1
        finally:
            if temporary_status.exists():
                temporary_status.unlink()

    if args.cancel_file and args.cancel_file.exists():
        _cleanup_paths(
            args.input_wav,
            args.output_wav,
            args.status_file,
            args.log_file,
            args.cancel_file,
            args.end_call_file,
            args.searching_file,
        )

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
