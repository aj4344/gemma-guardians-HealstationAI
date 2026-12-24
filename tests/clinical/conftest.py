import os, sys
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from fastapi.testclient import TestClient  # noqa: E402
import api  # noqa: E402


@pytest.fixture
def client(monkeypatch, tmp_path):
    """App with TTS stubbed and no LLM (Ollama down) unless a test sets one."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(api, "text_to_speech_for_api", lambda *a, **k: None)
    monkeypatch.setattr(api, "_run_local_gemma_triage", lambda *a, **k: None)
    api.fairness_tracker.reset()
    return TestClient(api.app)


@pytest.fixture
def llm(monkeypatch):
    """Force a given LLM verdict: llm(urgency="low", confidence=0.9)."""
    def _set(urgency="low", confidence=0.9, **extra):
        raw = {"urgency": urgency, "confidence": confidence, "reasons": ["r"], "actions": ["Rest at home"],
               "specialist": "general", "doctor_response": "Rest at home.", **extra}
        payload = api._normalize_local_gemma_payload(raw)
        monkeypatch.setattr(api, "_run_local_gemma_triage", lambda *a, **k: dict(payload))
    return _set


@pytest.fixture
def consult(client):
    def _go(text, **kw):
        r = client.post("/api/get-doctor-response", json={"patient_text": text, **kw})
        assert r.status_code == 200, r.text
        return r.json()
    return _go


@pytest.fixture
def triage(client):
    def _go(text, **kw):
        r = client.post("/api/emergency-triage", json={"symptoms": text, **kw})
        assert r.status_code == 200, r.text
        return r.json()
    return _go
