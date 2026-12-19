"""IMGX-08, IMGX-09: the AI's observations on photos and scans.

What must hold whatever the model says: it is off by default and then makes no model call at all; it can only raise
the urgency (INV-2); every observation carries the INV-10 label; pictures that may carry identifying text, photos of
reports and everything else it should not look at never reach the model; and what it says stays out of the logs."""

import base64
import io
import json
import logging
import time

import pytest
from hypothesis import given
from hypothesis import strategies as st
from PIL import Image

from healstation.ingest import ocr
from healstation.settings import Settings
from healstation.triage.fast_path import URGENCY_RANK, evaluate
from healstation.vision import client as vision_client
from healstation.vision import flags, prompts, schema
from tests import dicom_helpers as h
from tests.helpers import jpeg_bytes, new_case, upload
from tests.test_photos import clinical_photo, document_photo, jpeg

needs_ocr = pytest.mark.skipif(not ocr.available(), reason="tesseract is not installed")
LABEL = {
    "en": "AI observations — not a diagnosis — requires clinician/radiologist review",
    "hi": "एआई की टिप्पणियाँ — निदान नहीं — चिकित्सक/रेडियोलॉजिस्ट द्वारा समीक्षा आवश्यक",
    "mr": "एआयची निरीक्षणे — निदान नाही — वैद्यकीय अधिकारी/रेडिओलॉजिस्टकडून पुनरावलोकन आवश्यक",
}
SEEN = "Dark patch about 3 cm on the left side"


# ── the model, replaced ───────────────────────────────────────────────────────────────────────────


class FakeModel:
    """Stands in for the Ollama call: records every request and answers with ``reply``."""

    def __init__(self):
        self.calls: list[list[dict]] = []
        self.reply = {"observations": [SEEN], "urgent_flags": [], "quality_issues": [], "confidence": 0.6}
        self.raw: str | None = None

    def __call__(self, messages, timeout):
        self.calls.append(messages)
        return self.raw if self.raw is not None else json.dumps(self.reply)


@pytest.fixture
def model(monkeypatch):
    fake = FakeModel()
    monkeypatch.setattr(vision_client, "chat", fake)
    return fake


def _send(client, runtime, data, filename="photo.jpg", content_type="image/jpeg", case_id=None):
    case_id = case_id or new_case(client)
    response = upload(client, case_id, data, filename=filename, content_type=content_type)
    assert response.status_code == 202, response.text
    body = response.json()
    assert runtime.queue.wait(body["job_id"], timeout=120).status == "SUCCEEDED"
    return case_id, body["attachment_id"]


def _settle(client, runtime, case_id, attachment_id):
    """Wait for the picture-reading job that follows an upload, if one was queued."""
    for _ in range(300):
        view = client.get(f"/api/v2/cases/{case_id}/attachments/{attachment_id}").json()
        if view["summary"].get("assist") != "queued":
            return view
        time.sleep(0.1)
    raise AssertionError("the picture-reading job did not finish")


def _wound(client, runtime, **kwargs):
    return _send(client, runtime, jpeg(clinical_photo(0, 3)), **kwargs)


def _images_of(call):
    return [base64.b64decode(img) for message in call for img in message.get("images", [])]


# ── the schema ─────────────────────────────────────────────────────────────────────────────────────


def test_a_usable_reply_is_normalised_into_the_schema():
    observation, problems = schema.check(
        {
            "observations": ["  A  red   area ", ""],
            "urgent_flags": ["Possible Bleed", "possible_bleed", "something unexpected"],
            "quality_issues": ["blurry", "nonsense", "blurry"],
            "confidence": 7,
        }
    )
    assert problems == []
    assert observation.observations == ["A red area"]
    assert observation.urgent_flags == ["possible_bleed", "other"]  # an unfamiliar warning is kept, as "other"
    assert observation.quality_issues == ["blurry"] and observation.confidence == 1.0


@pytest.mark.parametrize(
    "payload", [None, [], "text", {"observations": []}, {"urgent_flags": []}, {"observations": 3, "urgent_flags": []}]
)
def test_a_reply_outside_the_schema_is_not_used(payload):
    observation, problems = schema.check(payload)
    assert observation is None and problems


def test_observations_are_bounded():
    observation, _ = schema.check({"observations": ["x" * 5000] * 20, "urgent_flags": []})
    assert len(observation.observations) == schema.MAX_OBSERVATIONS
    assert all(len(text) <= schema.MAX_OBSERVATION_CHARS for text in observation.observations)


def test_the_prompts_forbid_diagnosing_and_reassuring():
    for kind in ("scan", "photo"):
        text = prompts.system_prompt(kind)
        assert "Do not give a diagnosis" in text and "Never say the picture is normal" in text
        assert all(flag in text for flag in schema.FLAGS)
    assert "CT or X-ray" in prompts.system_prompt("scan") and "photograph of a patient" in prompts.system_prompt(
        "photo"
    )


# ── INV-2: a flag can only raise the urgency ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "flag, urgency",
    [
        ("possible_bleed", "high"),
        ("possible_pneumothorax", "high"),
        ("mass_effect", "high"),
        ("possible_fracture", "medium"),
        ("other", "medium"),
    ],
)
def test_each_flag_has_an_urgency_and_a_cited_labelled_reason(flag, urgency):
    fast = evaluate("mild cough", "en", image_findings=[flags.Escalation(flag, "image:abc")])
    assert fast["urgency"] == urgency and fast["rules_fired"] == ["image_assist"]
    [reason] = fast["reasons"]
    assert reason["sources"] == ["image:abc"] and LABEL["en"] in reason["text"]
    assert (fast["emergency_action_block"] is not None) == (urgency == "high")


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_every_reason_and_label_is_in_the_workers_language(language):
    reason = flags.Escalation("possible_bleed", "dicom:x-0").reason(language)
    assert LABEL[language] in reason and flags.flag_text("possible_bleed", language) in reason
    assert flags.label(language) == LABEL[language]


@given(
    st.sampled_from(["mild cough for two days", "crushing chest pain and sweating", "headache"]),
    st.lists(st.sampled_from(schema.FLAGS), max_size=5),
)
def test_adding_picture_flags_never_lowers_the_urgency(symptoms, picked):
    without = evaluate(symptoms, "en")
    with_flags = evaluate(symptoms, "en", image_findings=[flags.Escalation(f, "image:a") for f in picked])
    assert URGENCY_RANK[with_flags["urgency"]] >= URGENCY_RANK[without["urgency"]]
    assert set(without["rules_fired"]) <= set(with_flags["rules_fired"])


def test_a_picture_with_no_flags_changes_nothing():
    assert evaluate("mild cough", "en", image_findings=[]) == evaluate("mild cough", "en")


# ── off by default: no model call at all ───────────────────────────────────────────────────────────


def test_the_assist_is_off_by_default():
    assert Settings().enable_imaging_assist is False


@needs_ocr
def test_with_the_assist_off_no_job_is_queued_and_the_model_is_never_called(client, runtime, monkeypatch):
    monkeypatch.setattr(vision_client, "chat", lambda *a, **k: pytest.fail("the model was called with the assist off"))
    monkeypatch.setattr(
        vision_client, "observe", lambda *a, **k: pytest.fail("the model was called with the assist off")
    )
    case_id, photo = _wound(client, runtime)
    scan_case, _scan = _send(
        client, runtime, h.series_zip(8, size=64), filename="s.zip", content_type="application/zip"
    )
    assert "assist" not in client.get(f"/api/v2/cases/{case_id}/attachments/{photo}").json()["summary"]
    assert runtime.queue.depth() == 0
    for case in (case_id, scan_case):
        body = client.get(f"/api/v2/cases/{case}/assist").json()
        assert (
            body["enabled"] is False and body["items"] == [] and body["pending"] == 0 and body["label"] == LABEL["en"]
        )


@needs_ocr
def test_switching_the_assist_off_ignores_what_it_said_before(on_client, on_runtime, model):
    model.reply["urgent_flags"] = ["possible_bleed"]
    case_id, photo = _wound(on_client, on_runtime)
    _settle(on_client, on_runtime, case_id, photo)
    assert on_runtime.vision.escalations(case_id)
    on_runtime.settings = on_runtime.settings.replace(enable_imaging_assist=False)
    on_runtime.vision.settings = on_runtime.settings
    assert on_runtime.vision.escalations(case_id) == [] and on_runtime.vision.observations(case_id) == []
    fast = on_client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "mild cough"}).json()[
        "fast_path"
    ]
    assert fast["urgency"] is None


# ── on: photos (IMGX-09) ─────────────────────────────────────────────────────────────────────────────


@needs_ocr
def test_a_clinical_photo_is_looked_at_with_the_photo_prompt_and_labelled(on_client, on_runtime, model):
    case_id, photo = _wound(on_client, on_runtime)
    view = _settle(on_client, on_runtime, case_id, photo)
    assert view["summary"]["assist"] == "done"

    [call] = model.calls
    assert call[0]["content"] == prompts.PHOTO_SYSTEM_PROMPT and "photograph" in call[1]["content"]
    [sent] = _images_of(call)
    picture = Image.open(io.BytesIO(sent))
    assert picture.format == "JPEG" and max(picture.size) <= on_runtime.settings.imaging_assist_image_edge_px

    body = on_client.get(f"/api/v2/cases/{case_id}/assist", headers={"Accept-Language": "hi"}).json()
    assert body["enabled"] is True and body["label"] == LABEL["hi"]
    [item] = body["items"]
    assert item["source"] == f"image:{photo}" and item["kind"] == "photo" and item["observations"] == [SEEN]
    assert item["label"] == LABEL["hi"] and item["urgent_flags"] == []


@needs_ocr
def test_a_photo_of_a_report_is_not_shown_to_the_model(on_client, on_runtime, model):
    from tests.test_photos import REPORT_PAGE

    case_id, attachment_id = _send(on_client, on_runtime, jpeg(document_photo(REPORT_PAGE)))
    summary = on_client.get(f"/api/v2/cases/{case_id}/attachments/{attachment_id}").json()["summary"]
    assert summary["photo_kind"] == "document" and "assist" not in summary
    assert model.calls == [] and on_runtime.vision.observations(case_id) == []


def test_a_photo_that_could_not_be_classified_is_not_guessed_at(on_client, on_runtime, model, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)
    case_id, attachment_id = _send(on_client, on_runtime, jpeg_bytes(size=(900, 700)))
    assert (
        on_client.get(f"/api/v2/cases/{case_id}/attachments/{attachment_id}").json()["summary"]["photo_kind"]
        == "unknown"
    )
    assert model.calls == []


# ── on: scans (IMGX-08) ──────────────────────────────────────────────────────────────────────────────


def test_a_scan_is_read_from_a_few_evenly_spread_deidentified_images(on_client, on_runtime, model):
    case_id, attachment = _send(
        on_client, on_runtime, h.series_zip(30, size=64), filename="s.zip", content_type="application/zip"
    )
    view = _settle(on_client, on_runtime, case_id, attachment)
    assert view["summary"]["assist"] == "done"
    assert len(model.calls) == on_runtime.settings.imaging_assist_max_images == 4

    first = model.calls[0]
    assert first[0]["content"] == prompts.SCAN_SYSTEM_PROMPT
    assert "modality: CT" in first[1]["content"] and "body_part: HEAD" in first[1]["content"]
    for call in model.calls:
        [sent] = _images_of(call)
        image = Image.open(io.BytesIO(sent))
        assert image.format == "PNG" and image.mode == "L" and max(image.size) <= 896
        everything = json.dumps(call)
        assert not any(text in everything for text in h.PHI_STRINGS)  # nothing identifying travels with the picture

    items = on_client.get(f"/api/v2/cases/{case_id}/assist").json()["items"]
    assert [item["source"] for item in items] == [f"dicom:{attachment}-0"] * 4 and all(
        i["kind"] == "scan" for i in items
    )


def test_pictures_that_may_carry_identifying_text_never_reach_the_model(on_client, on_runtime, model, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)  # cannot confirm the text is gone: the image is flagged
    case_id, attachment = _send(
        on_client,
        on_runtime,
        h.xray(text="RAMESH PATIL", burned_in="YES"),
        filename="x.dcm",
        content_type="application/dicom",
    )
    [series] = on_client.get(f"/api/v2/cases/{case_id}/imaging").json()["series"]
    assert series["flagged_images"] == 1
    assert on_runtime.vision.candidates(on_runtime.attachments.get(case_id, attachment)) == []
    assert model.calls == []
    assert "assist" not in on_client.get(f"/api/v2/cases/{case_id}/attachments/{attachment}").json()["summary"]


# ── flags raise the result, with the label (INV-2, INV-10) ───────────────────────────────────────────


@needs_ocr
def test_a_flag_raises_a_mild_complaint_and_is_cited_and_labelled(on_client, on_runtime, model):
    model.reply = {"observations": [SEEN], "urgent_flags": ["possible_bleed"], "quality_issues": [], "confidence": 0.4}
    case_id, photo = _wound(on_client, on_runtime)
    _settle(on_client, on_runtime, case_id, photo)

    response = on_client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "Mild cough for two days"})
    fast = response.json()["fast_path"]
    assert fast["urgency"] == "high" and "image_assist" in fast["rules_fired"]
    [reason] = fast["reasons"]
    assert reason["sources"] == [f"image:{photo}"] and LABEL["en"] in reason["text"]

    job = on_runtime.queue.wait(response.json()["job_id"], timeout=60)
    result = on_runtime.queue.result(job)
    assert result["urgency"] == "high"
    assert any(f"image:{photo}" in item["sources"] for item in result["reasons"])
    assert result["versions"]["rules"]["image_flags"] == flags.RULES_VERSION
    assert result["versions"]["imaging_assist"] == {"prompt": prompts.PROMPT_VERSION, "schema": schema.SCHEMA_VERSION}


@needs_ocr
def test_a_reassuring_picture_cannot_lower_what_the_rules_decided(on_client, on_runtime, model):
    model.reply = {
        "observations": ["Nothing abnormal seen"],
        "urgent_flags": [],
        "quality_issues": [],
        "confidence": 0.99,
    }
    case_id, photo = _wound(on_client, on_runtime)
    _settle(on_client, on_runtime, case_id, photo)
    fast = on_client.post(
        f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "crushing chest pain and sweating"}
    ).json()["fast_path"]
    assert fast["urgency"] == "high" and "image_assist" not in fast["rules_fired"]


@needs_ocr
def test_the_observations_reach_the_text_model_marked_as_unverified(on_client, on_runtime, model, monkeypatch):
    from healstation.triage import model_client

    model.reply["observations"] = [SEEN]
    case_id, photo = _wound(on_client, on_runtime)
    _settle(on_client, on_runtime, case_id, photo)
    on_runtime.settings = on_runtime.settings.replace()
    seen = {}

    def triage(*args, **kwargs):
        seen["documents"] = kwargs.get("documents")
        return None

    monkeypatch.setattr(model_client, "run_local_gemma_triage", triage)
    monkeypatch.setattr("healstation.jobs.assessment.LOCAL_GEMMA_NUM_CTX", 8192)
    response = on_client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "wound on the arm"})
    on_runtime.queue.wait(response.json()["job_id"], timeout=60)
    assert SEEN in seen["documents"] and "unverified, not a diagnosis" in seen["documents"]
    assert f"[image:{photo}]" in seen["documents"]


# ── when the model cannot say ────────────────────────────────────────────────────────────────────────


@needs_ocr
def test_an_unusable_reply_is_corrected_once_then_given_up_without_inventing_anything(on_client, on_runtime, model):
    model.raw = "I think this looks fine!"
    case_id, photo = _wound(on_client, on_runtime)
    view = _settle(on_client, on_runtime, case_id, photo)
    assert view["stage"] == "READY" and view["summary"]["assist"] == "unavailable"
    assert len(model.calls) == 2 and "could not be used" in model.calls[1][-1]["content"]
    assert all("images" not in message for message in model.calls[1][1:])  # the picture is not sent twice
    assert on_client.get(f"/api/v2/cases/{case_id}/assist").json()["items"] == []
    assert on_runtime.vision.escalations(case_id) == []


@needs_ocr
def test_a_model_that_is_down_leaves_the_upload_ready_and_the_assessment_unaffected(
    on_client, on_runtime, model, monkeypatch
):
    monkeypatch.setattr("healstation.jobs.assessment._model_state", lambda: "offline")
    case_id, photo = _wound(on_client, on_runtime)
    view = _settle(on_client, on_runtime, case_id, photo)
    assert view["stage"] == "READY" and view["summary"]["assist"] == "unavailable" and model.calls == []
    assert on_client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "cough"}).status_code == 200


@needs_ocr
def test_a_full_queue_leaves_the_upload_ready_and_says_the_pictures_were_not_read(
    on_client, on_runtime, model, monkeypatch
):
    from healstation.jobs.queue import QueueFull

    real_submit = on_runtime.queue.submit

    def submit(job_type, *args, **kwargs):
        if job_type == "vision_assist":
            raise QueueFull(5)
        return real_submit(job_type, *args, **kwargs)

    monkeypatch.setattr(on_runtime.queue, "submit", submit)
    case_id, photo = _wound(on_client, on_runtime)
    view = on_client.get(f"/api/v2/cases/{case_id}/attachments/{photo}").json()
    assert view["stage"] == "READY" and view["summary"]["assist"] == "not_started"
    assert model.calls == [] and on_client.get(f"/api/v2/cases/{case_id}/assist").json()["pending"] == 0


@needs_ocr
def test_a_photo_removed_takes_its_observations_with_it(on_client, on_runtime, model):
    model.reply["urgent_flags"] = ["possible_fracture"]
    case_id, photo = _wound(on_client, on_runtime)
    _settle(on_client, on_runtime, case_id, photo)
    assert on_runtime.vision.escalations(case_id)
    assert on_client.delete(f"/api/v2/cases/{case_id}/attachments/{photo}").status_code == 204
    assert (
        on_runtime.vision.escalations(case_id) == []
        and on_client.get(f"/api/v2/cases/{case_id}/assist").json()["items"] == []
    )


def test_a_case_cannot_see_the_observations_of_another(on_client, on_runtime, model):
    other = new_case(on_client)
    assert on_client.get(f"/api/v2/cases/{other}/assist").json()["items"] == []
    assert on_client.get("/api/v2/cases/" + "0" * 32 + "/assist").status_code == 404


# ── INV-4: what the model says stays out of the logs ────────────────────────────────────────────────


@needs_ocr
def test_what_the_model_says_is_not_logged(on_client, on_runtime, model, caplog):
    sentinel = "Zq9Sentinel wound observation"
    model.reply["observations"] = [sentinel]
    with caplog.at_level(logging.DEBUG):
        case_id, photo = _wound(on_client, on_runtime)
        _settle(on_client, on_runtime, case_id, photo)
        on_client.get(f"/api/v2/cases/{case_id}/assist")
    assert sentinel not in caplog.text


@needs_ocr
def test_reading_again_replaces_the_observations_instead_of_doubling_them(on_client, on_runtime, model):
    case_id, photo = _wound(on_client, on_runtime)
    _settle(on_client, on_runtime, case_id, photo)
    on_runtime.dispatch_assist(case_id, photo)
    _settle(on_client, on_runtime, case_id, photo)
    assert len(on_runtime.vision.observations(case_id)) == 1
    assert len(model.calls) == 2
