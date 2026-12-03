"""Send one FreeSWITCH WAV recording to IHUTE and save the spoken response."""

import argparse
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

from voice_colab_api import MAX_AUDIO_BYTES, validate_freeswitch_wav, validate_phone_wav

REQUEST_TIMEOUT_SECONDS = 420
RETRY_PROMPT_RW = "Ntabwo numvise neza ikibazo cyawe. Ongera uvuge."


class VoiceBridgeError(Exception):
    pass


def process_recording(input_path: Path, output_path: Path, backend_url: str, api_key: str) -> None:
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

    if response.status_code == 422:
        try:
            retry_response = httpx.post(
                f"{backend_url.rstrip('/')}/api/voice/synthesize",
                json={"text": RETRY_PROMPT_RW, "speed": 1.0},
                headers={"X-Voice-API-Key": api_key},
                timeout=120,
            )
        except httpx.TimeoutException as exc:
            raise VoiceBridgeError("Could not generate the Kinyarwanda retry prompt in time.") from exc
        except httpx.HTTPError as exc:
            raise VoiceBridgeError("Could not generate the Kinyarwanda retry prompt.") from exc
        if retry_response.status_code != 200:
            raise VoiceBridgeError(
                f"Kinyarwanda retry prompt service returned HTTP {retry_response.status_code}."
            )
        response = retry_response
    elif response.status_code != 200:
        raise VoiceBridgeError(f"IHUTE voice service returned HTTP {response.status_code}.")
    if response.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "audio/wav":
        raise VoiceBridgeError("IHUTE did not return WAV audio.")

    answer_audio = response.content
    validate_freeswitch_wav(answer_audio)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_name(f"{output_path.name}.tmp")
    try:
        temporary_path.write_bytes(answer_audio)
        temporary_path.replace(output_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_wav", type=Path)
    parser.add_argument("output_wav", type=Path)
    args = parser.parse_args(argv)

    load_dotenv(Path(__file__).with_name(".env"))
    backend_url = (os.getenv("IHUTE_VOICE_BACKEND_URL") or "http://127.0.0.1:8000").strip()
    api_key = (os.getenv("IHUTE_VOICE_API_KEY") or "").strip()
    try:
        process_recording(args.input_wav, args.output_wav, backend_url, api_key)
    except (OSError, ValueError, VoiceBridgeError) as exc:
        print(f"IHUTE voice bridge failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
