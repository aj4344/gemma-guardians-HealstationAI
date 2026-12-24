"""Transcription clean-up, hospital/doctor routing, monitoring and privacy."""
import re

import pytest

import api
from advanced_doctor_service import AdvancedDoctorSearchService
from voice_of_the_patient import improve_transcription


# --------------------------------------------------------- transcription "fixes"
@pytest.mark.parametrize("lang,spoken", [
    ("hi", "मुझे छाती में दर्द है"),                 # chest pain
    ("mr", "मला छातीत दुखणे आहे"),                   # chest pain
    ("hi", "मेरी सास को बुखार है"),                   # my mother-in-law has fever
    ("hi", "पिताजी कैंसर के मरीज हैं"),               # father is a cancer patient
    ("mr", "छातीत वेदना आणि श्वास घेता येत नाही"),    # chest pain, cannot breathe
], ids=["hi_chest_pain", "mr_chest_pain", "hi_mother_in_law", "hi_cancer", "mr_chest_and_breath"])
def test_correct_speech_is_not_corrupted(lang, spoken):
    assert improve_transcription(spoken, lang) == spoken


@pytest.mark.parametrize("lang,spoken", [("mr", "मला छातीत दुखणे आहे"), ("hi", "छाती में दर्द हो रहा है")], ids=["mr", "hi"])
def test_emergency_survives_the_voice_pipeline(triage, lang, spoken):
    assert triage(spoken)["triage_level"] <= 2, "precondition: typed text is recognised"
    heard = improve_transcription(spoken, lang)
    r = triage(heard, language=lang)
    assert r["triage_level"] <= 2, f"typed: 108; spoken became '{heard}' -> level {r['triage_level']}"


# ------------------------------------------------------------------- routing
@pytest.mark.xfail(strict=True, reason="Missing data: no hospital is listed for these places and none may be "
                                       "invented. The app says so and tells the user to call 108 "
                                       "(tests/test_privacy_and_claims.py).")
@pytest.mark.parametrize("place,lat,lon", [
    ("Gadchiroli (rural Maharashtra)", 20.18, 80.00), ("Nandurbar (tribal district)", 21.37, 74.24),
    ("Nagpur", 21.1458, 79.0882), ("Nashik", 19.9975, 73.7898),
])
def test_hospital_routing_gives_rural_user_something(client, place, lat, lon):
    r = client.post("/api/emergency-hospitals", json={"latitude": lat, "longitude": lon, "radius_km": 50}).json()
    assert r["total_found"] > 0, f"no hospital for {place}, and no explanation in response"


def test_capable_hospital_is_actually_capable(triage):
    r = triage("Severe crushing chest pain radiating to left arm, sweating, nausea", latitude=18.5204, longitude=73.8567)
    assert r["emergency_type"] == "cardiac"
    h = r["nearest_capable_hospital"]
    assert h is None or h["has_cardiac_care"], f"'{h['name']}' offered as capable, has_cardiac_care={h['has_cardiac_care']}"


def test_critical_result_does_not_also_say_low_risk_monitor(triage):
    r = triage("Crushing chest pain radiating to left arm")
    assert r["triage_level"] == 1
    assert r["scores"]["heart_score"]["risk_level"] != "LOW", r["scores"]["heart_score"]["recommendation"]


@pytest.mark.parametrize("specialist", ["emergency medicine", "general", "General Physician", "Pulmonologist",
                                        "Trauma Surgeon", "Obstetrician", "pediatrician", "cardiologist"])
def test_specialist_the_app_recommends_can_be_found(client, specialist):
    r = client.post("/api/search-doctors", json={"latitude": 18.5204, "longitude": 73.8567, "specialty": specialist}).json()
    assert r["total_found"] > 0, f"Pune: nobody for '{specialist}'"


def test_verified_doctors_do_not_carry_placeholder_data():
    db = AdvancedDoctorSearchService().prominent_hospitals
    centre = {"pune": (18.5204, 73.8567), "mumbai": (19.0760, 72.8777), "delhi": (28.6139, 77.2090),
              "bangalore": (12.9716, 77.5946), "chennai": (13.0827, 80.2707)}
    docs = [(c, d) for c, sp in db.items() for ds in sp.values() for d in ds]
    at_centre = [d["name"] for c, d in docs if (d["latitude"], d["longitude"]) == centre.get(c)]
    fixed_slot = [d["name"] for _, d in docs if re.match(r"(Today|Tomorrow) \d", d.get("next_available", ""))]
    assert not at_centre and not fixed_slot, \
        f"{len(docs)} doctors: {len(at_centre)} pinned to city-centre point, {len(fixed_slot)} with a hard-coded 'Today/Tomorrow' slot"


# ------------------------------------------------------- monitoring and privacy
@pytest.mark.parametrize("lang", ["hi", "mr"])
def test_fairness_monitor_tracks_the_languages_the_app_serves(consult, llm, lang):
    llm(urgency="medium")
    m = consult("थकान", language=lang)["fairness_metrics"]
    seen = [k for k, v in m["confidence_parity"]["language"].items() if v is not None]
    assert seen, f"'{lang}' consultation not recorded; tracker only knows {list(m['confidence_parity']['language'])}"


def test_failed_speech_does_not_return_a_dead_audio_link(client):
    r = client.post("/api/get-doctor-response", json={"patient_text": "mild cold"}).json()   # TTS stub returns None
    assert r["audio_url"] is None, f"{r['audio_url']} does not exist; fetching it also stalls the server for 10 s"


def test_random_website_cannot_read_patient_api(client):
    r = client.post("/api/emergency-triage", json={"symptoms": "chest pain"}, headers={"Origin": "https://evil.example"})
    assert r.headers.get("access-control-allow-origin") not in ("*", "https://evil.example")


def test_symptoms_are_not_written_to_logs(client, capsys):
    client.post("/api/emergency-triage", json={"symptoms": "HIV positive patient with chest pain"})
    assert "HIV positive" not in capsys.readouterr().out


def test_two_patients_never_share_an_audio_file(client, monkeypatch):
    def tts(text, output_path, language):
        with open(output_path, "w") as f:
            f.write(text)
        return output_path
    monkeypatch.setattr(api, "text_to_speech_for_api", tts)
    monkeypatch.setattr(api.time, "time", lambda: 1_800_000_000.4)   # same second
    a = client.post("/api/get-doctor-response", json={"patient_text": "He drank pesticide"}).json()
    b = client.post("/api/get-doctor-response", json={"patient_text": "mild cold"}).json()
    assert a["audio_url"] != b["audio_url"], "patient A would hear patient B's advice"
