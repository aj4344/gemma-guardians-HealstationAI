"""Privacy, offline and truthfulness checks. No Ollama and no internet needed."""
import io
import ipaddress
import logging
import os
import socket
import sys
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402

RURAL = {"latitude": 20.0, "longitude": 76.0}
PRIVATE_TEXT = "my secret symptom zebrafish"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(api, "text_to_speech_for_api", lambda *a, **k: None)
    api.fairness_tracker.reset()
    return TestClient(api.app)


def _is_this_computer(host):
    if host in (None, "", "localhost"):
        return True
    try:
        address = ipaddress.ip_address(str(host).split("%")[0])
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified


@pytest.fixture
def outside_calls(monkeypatch):
    """Block and record every connection or name lookup that leaves this computer."""
    calls = []
    real_connect, real_connect_ex, real_lookup = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo

    def check(host):
        if not _is_this_computer(host):
            calls.append(str(host))
            raise OSError(f"outside connection blocked: {host}")

    def connect(sock, address):
        if isinstance(address, tuple):
            check(address[0])
        return real_connect(sock, address)

    def connect_ex(sock, address):
        if isinstance(address, tuple):
            check(address[0])
        return real_connect_ex(sock, address)

    def lookup(host, *args, **kwargs):
        check(host.decode() if isinstance(host, bytes) else host)
        return real_lookup(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    return calls


def _silent_wav():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 16000)
    return buffer.getvalue()


# ── Offline ──────────────────────────────────────────────────────────────────

def test_the_guard_really_blocks_outside_connections(outside_calls):
    with pytest.raises(OSError):
        socket.create_connection(("example.com", 443), timeout=1)
    assert outside_calls == ["example.com"]


def test_backend_only_contacts_this_computer(client, outside_calls):
    """The model is not stubbed: the backend really tries to reach Ollama."""
    for path in ("/api", "/api/stt-health", "/api/ollama-status", "/api/ollama-health", "/api/voices",
                 "/api/emergency-info", "/api/health-check", "/api/emergency-triage/quick?symptoms=fever"):
        client.get(path)
    place = {"latitude": 18.52, "longitude": 73.85}
    client.post("/api/get-doctor-response", json={"patient_text": "I have a mild cough"})
    client.post("/api/emergency-triage", json={"symptoms": "chest pain", **place})
    client.post("/api/emergency-hospitals", json=place)
    client.post("/api/search-doctors", json={"specialty": "general", **place})
    client.post("/api/search-doctors-by-city", json={"specialty": "general", "city": "Pune"})
    client.post("/api/transcribe-audio", files={"audio": ("a.wav", _silent_wav(), "audio/wav")})
    assert outside_calls == []


def test_screens_load_nothing_from_the_internet():
    files = [ROOT / "frontend" / "index.html", *(ROOT / "frontend" / "src").rglob("*.*")]
    loaders = ("fonts.googleapis", "fonts.gstatic", "<link href=\"http", "src=\"http", "url('http", "url(http")
    found = [
        f"{path.relative_to(ROOT)}: {loader}"
        for path in files if path.suffix in {".html", ".css", ".js", ".jsx"}
        for loader in loaders if loader in path.read_text(encoding="utf-8")
    ]
    assert found == []


# ── Logs ─────────────────────────────────────────────────────────────────────

def _everything_logged(capsys, caplog):
    out = capsys.readouterr()
    return out.out + out.err + caplog.text


def test_triage_screen_does_not_log_symptoms_or_location(client, capsys, caplog):
    caplog.set_level(logging.DEBUG)
    client.post("/api/emergency-triage", json={"symptoms": PRIVATE_TEXT, "latitude": 18.987, "longitude": 73.654})
    client.post("/api/emergency-hospitals", json={"latitude": 18.987, "longitude": 73.654})
    logged = _everything_logged(capsys, caplog)
    assert "zebrafish" not in logged
    assert "18.987" not in logged


def test_model_output_is_not_logged(monkeypatch, capsys, caplog):
    class Reply:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": '{"urgency": "low", "doctor_response": "zebrafish"}'}}

    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(api.requests, "post", lambda *a, **k: Reply())
    assert api._run_local_gemma_triage(PRIVATE_TEXT, "en") is not None
    assert "zebrafish" not in _everything_logged(capsys, caplog)


def test_what_the_patient_said_is_not_logged(monkeypatch, tmp_path, capsys, caplog):
    import voice_of_the_patient as stt

    class Segment:
        text = PRIVATE_TEXT

    class Model:
        def transcribe(self, *a, **k):
            return [Segment()], None

    audio = tmp_path / "a.wav"
    audio.write_bytes(_silent_wav())
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(stt, "_get_local_stt_model", lambda: Model())
    assert "zebrafish" in stt.transcribe_audio(str(audio), "en")
    assert "zebrafish" not in _everything_logged(capsys, caplog)


def test_spoken_reply_text_is_not_logged(monkeypatch, tmp_path, capsys, caplog):
    import voice_of_the_doctor as tts

    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(tts, "generate_doctor_voice", lambda *a, **k: None)
    tts.get_doctor_voice_for_ui(PRIVATE_TEXT, str(tmp_path / "a.mp3"), "en")
    assert "zebrafish" not in _everything_logged(capsys, caplog)


def test_web_server_log_drops_the_query_string(caplog):
    """The quick check takes symptoms in the address, which uvicorn would log."""
    access = logging.getLogger("uvicorn.access")
    access.addHandler(caplog.handler)  # a running server stops these reaching the root logger
    caplog.set_level(logging.INFO, logger="uvicorn.access")
    try:
        access.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET",
                    "/api/emergency-triage/quick?symptoms=zebrafish", "1.1", 200)
    finally:
        access.removeHandler(caplog.handler)
    assert "/api/emergency-triage/quick" in caplog.text
    assert "zebrafish" not in caplog.text


# ── Settings ─────────────────────────────────────────────────────────────────

def test_local_frontend_is_allowed_by_default(client):
    response = client.get("/api", headers={"Origin": "http://localhost:3000"})
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_allowed_origins_can_be_configured(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "http://kiosk.local, http://localhost:9000")
    assert api._allowed_origins() == ["http://kiosk.local", "http://localhost:9000"]
    monkeypatch.setenv("ALLOWED_ORIGINS", "*")
    assert "*" not in api._allowed_origins()


@pytest.mark.parametrize("env,expected", [
    ({}, False),
    ({"TEXT_ONLY_MODE": "true"}, True),
    ({"OFFLINE_MODE": "true"}, True),
    ({"TEXT_ONLY_MODE": "false", "OFFLINE_MODE": "true"}, False),
])
def test_text_only_mode_and_its_old_name(monkeypatch, env, expected):
    monkeypatch.delenv("TEXT_ONLY_MODE", raising=False)
    monkeypatch.delenv("OFFLINE_MODE", raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert api._text_only_mode() is expected


# ── Nothing unmeasured or unsupported is shown ───────────────────────────────

def test_model_confidence_is_not_shown(client, monkeypatch):
    reply = "URGENCY: LOW\nCONFIDENCE: 92%\n\nCLINICAL REASONING:\nLikely a cold."
    payload = api._normalize_local_gemma_payload(
        {"urgency": "low", "confidence": 0.92, "reasons": ["r"], "actions": ["a"], "specialist": "general",
         "doctor_response": reply}
    )
    monkeypatch.setattr(api, "_run_local_gemma_triage", lambda *a, **k: dict(payload))
    text = client.post("/api/get-doctor-response", json={"patient_text": "I have a mild cough"}).json()["doctor_response"]
    assert "Likely a cold." in text
    assert "92%" not in text and "CONFIDENCE" not in text
    assert "CONFIDENCE:" not in api._GEMMA_SYSTEM_PROMPT


def test_no_hospital_listed_says_so_and_gives_108(client):
    for path, body in [
        ("/api/search-doctors", {"specialty": "general", **RURAL}),
        ("/api/search-doctors-by-city", {"specialty": "general", "city": "Nowhereville"}),
        ("/api/emergency-hospitals", RURAL),
    ]:
        data = client.post(path, json=body).json()
        assert data["total_found"] == 0, path
        assert "108" in data["message"], path
    data = client.post("/api/emergency-triage", json={"symptoms": "severe chest pain", **RURAL}).json()
    assert data["hospitals"] == []
    assert "108" in data["hospital_note"]


def test_hospital_list_makes_no_claims(client):
    data = client.post("/api/search-doctors-by-city", json={"specialty": "general", "city": "Pune"}).json()
    assert data["total_found"] > 0
    for hospital in data["hospitals"]:
        assert hospital["call_to_confirm"] is True
        assert not {"rating", "review_count", "fee", "next_available", "verified", "available_today"} & set(hospital)
    routed = client.post("/api/emergency-hospitals", json={"latitude": 18.52, "longitude": 73.85}).json()
    assert routed["total_found"] > 0
    assert not any(h["verified"] for h in routed["hospitals"])
