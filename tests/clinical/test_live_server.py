"""Issues that only show with a real running server or in the UI source."""
import re
import threading
import time
from pathlib import Path

import pytest
import requests
import uvicorn

import api

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def server(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(api, "text_to_speech_for_api", lambda *a, **k: None)
    monkeypatch.setattr(api, "_run_local_gemma_triage", lambda *a, **k: time.sleep(4))   # a (fast) LLM call
    srv = uvicorn.Server(uvicorn.Config(api.app, host="127.0.0.1", port=8123, log_level="error"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    while not srv.started:
        time.sleep(0.05)
    yield "http://127.0.0.1:8123"
    srv.should_exit = True
    t.join(10)


@pytest.mark.parametrize("busy", ["ai_consultation", "missing_audio_file"])
def test_emergency_is_not_blocked_by_other_requests(server, busy):
    if busy == "ai_consultation":
        def other(): requests.post(f"{server}/api/get-doctor-response", json={"patient_text": "mild cold"})
    else:
        def other(): requests.get(f"{server}/api/audio/none.wav")
    t = threading.Thread(target=other)
    t.start()
    time.sleep(0.5)
    start = time.time()
    r = requests.post(f"{server}/api/emergency-triage", json={"symptoms": "heart attack"})
    waited = time.time() - start
    t.join()
    assert r.json()["triage_level"] == 1
    assert waited < 1, f"heart-attack triage waited {waited:.1f}s behind another request"


def test_reset_clears_previous_patients_vitals():
    src = (ROOT / "frontend/src/App.jsx").read_text(encoding="utf-8")
    body = re.search(r"const resetConsultation = \(\) => \{(.*?)\n  \};", src, re.S).group(1)
    assert "setVitalSigns" in body, "Reset leaves patient A's vitals in the form; they are sent with patient B"
