"""Starts the API for the browser tests (frontend/playwright.config.js) after preparing its data.

    python scripts/e2e_server.py hub   # accounts: phc.admin, asha.sunita (worker), dr.rao (medical officer)
    python scripts/e2e_server.py pin   # a single device with PIN 4821
    python scripts/e2e_server.py tts   # a single device whose offline voice is a stand-in that writes a short WAV

The environment (DATA_DIR, KEK_FILE, DEPLOYMENT_MODE, ...) comes from the test configuration.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uvicorn  # noqa: E402

from config import API_HOST, API_PORT  # noqa: E402
from healstation.runtime import Runtime  # noqa: E402

PASSWORD = "e2e-test-passphrase"  # noqa: S105  (a throw-away account in a throw-away data directory)
PIN = "4821"


def prepare(kind: str) -> None:
    runtime = Runtime()
    try:
        if kind == "hub":
            runtime.auth.create_user("phc.admin", PASSWORD, "admin")
            runtime.auth.create_user("asha.sunita", PASSWORD, "health_worker", "phc-1")
            runtime.auth.create_user("dr.rao", PASSWORD, "medical_officer", "phc-1")
        elif kind == "pin":
            runtime.auth.set_pin(PIN)
    finally:
        runtime.db.dispose()


def stub_voice() -> None:
    """pyttsx3 and an audio device are not in the test environment: speak with a real, silent, one-second WAV."""
    import wave

    from healstation.speech import response_audio

    def speak(text, output_path, language="en"):
        with wave.open(output_path, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(8000)
            out.writeframes(b"\x00\x00" * 8000)
        return output_path

    response_audio.text_to_speech_for_api = speak


if __name__ == "__main__":
    kind = sys.argv[1] if len(sys.argv) > 1 else ""
    prepare(kind)
    if kind == "tts":
        stub_voice()
    uvicorn.run("api:app", host=API_HOST, port=API_PORT, reload=False, log_config=None)
