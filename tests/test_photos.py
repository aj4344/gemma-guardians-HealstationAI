"""IMG-03, IMG-04: a photo of a report is read like a report, a photo of the patient is kept for the clinician, and
poor photos come with advice in the worker's language."""

import io
from datetime import date
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from healstation.ingest import ocr, photos
from healstation.settings import Settings
from healstation.triage import model_client
from tests.helpers import jpeg_bytes, new_case, upload

needs_ocr = pytest.mark.skipif(not ocr.available(), reason="tesseract is not installed")
FONT = Path(__file__).resolve().parents[1] / "healstation" / "assets" / "fonts" / "NotoSans-Regular.ttf"
LAB_LINES = ["Reported on: 18/03/2026", "Potassium 7.1 mmol/L 3.5 - 5.1", "Sodium 140 mmol/L 135 - 145"]


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "data", kek_use_keyring=False, kek_auto_create=False)


# ── synthetic photos ─────────────────────────────────────────────────────────────────────────────


def document_photo(lines, *, size=38, angle=0.0, blur=0.0, noise=6.0, seed=0, canvas=(1240, 1754)) -> Image.Image:
    """A photographed page: off-white paper with uneven light, printed lines, a little rotation, blur and noise."""
    rng = np.random.default_rng(seed)
    image = Image.new("L", canvas, 238)
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(FONT), size)
    for row, line in enumerate(lines):
        draw.text((90, 120 + row * int(size * 1.9)), line, font=font, fill=25)
    if angle:
        image = image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=238)
    array = np.asarray(image, dtype=np.float32)
    x = np.linspace(0.85, 1.0, canvas[0])[None, :]
    array = array * x + rng.normal(0, noise, array.shape)  # uneven lighting and sensor noise
    image = Image.fromarray(np.clip(array, 0, 255).astype(np.uint8))
    if blur:
        image = image.filter(ImageFilter.GaussianBlur(blur))
    return image.convert("RGB")


REPORT_PAGE = [
    "CITY DIAGNOSTIC LABORATORY",
    "Reported on: 18/03/2026",
    "Haemoglobin 9.5 g/dL 12.0 - 15.5",
    "Total WBC count 11200 /cumm 4000 - 11000",
    "Platelet count 1.8 lakh/cumm 1.5 - 4.5",
    "Potassium 7.1 mmol/L 3.5 - 5.1",
    "Sodium 140 mmol/L 135 - 145",
    "Creatinine 1.1 mg/dL 0.6 - 1.2",
    "Random blood sugar 112 mg/dL 70 - 140",
    "Serum bilirubin total 0.8 mg/dL 0.2 - 1.2",
    "Urea 28 mg/dL 15 - 40",
    "Comments: advised clinical correlation.",
]


def clinical_photo(kind: int, seed: int) -> Image.Image:
    """Stand-ins for a wound, a rash, an eye, a swollen limb: smooth colour, soft shapes, sensor noise."""
    rng = np.random.default_rng(seed)
    w, h = 1280, 960
    base = np.zeros((h, w, 3), dtype=np.float32)
    skin = np.array([[224, 172, 140], [198, 145, 110], [165, 112, 84], [236, 190, 160]][kind % 4], dtype=np.float32)
    base[:] = skin
    y, x = np.mgrid[:h, :w]
    base *= (0.85 + 0.15 * np.cos(x / 400.0 + seed))[..., None]
    image = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(image)
    for _ in range(3 + kind % 3):
        cx, cy = int(rng.integers(200, w - 200)), int(rng.integers(150, h - 150))
        rx, ry = int(rng.integers(60, 220)), int(rng.integers(50, 160))
        colour = [(170, 40, 45), (120, 20, 30), (210, 90, 90), (250, 250, 245), (90, 60, 40)][int(rng.integers(0, 5))]
        draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=colour)
    if kind % 3 == 2:  # an eye: white, iris, pupil
        draw.ellipse([420, 330, 860, 630], fill=(245, 240, 235))
        draw.ellipse([560, 350, 720, 610], fill=(110, 70, 40))
        draw.ellipse([610, 420, 670, 540], fill=(10, 10, 10))
    image = image.filter(ImageFilter.GaussianBlur(5))
    array = np.asarray(image, dtype=np.float32) + rng.normal(0, 4, (h, w, 3))
    return Image.fromarray(np.clip(array, 0, 255).astype(np.uint8))


def jpeg(image: Image.Image, quality=82) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


# ── IMG-03: document or clinical ─────────────────────────────────────────────────────────────────


@needs_ocr
def test_documents_and_clinical_photos_are_told_apart_with_at_least_90_percent_accuracy(settings):
    documents = [
        document_photo(REPORT_PAGE, size=size, angle=angle, blur=blur, noise=noise, seed=seed)
        for seed, (size, angle, blur, noise) in enumerate(
            [
                (38, 0, 0, 6),
                (34, 1.5, 0, 8),
                (42, -2, 0.6, 5),
                (36, 0.8, 0.8, 9),
                (40, 0, 0, 12),
                (32, -1, 0.5, 6),
                (44, 2, 0, 4),
                (38, 0, 1.0, 7),
                (35, 1, 0.4, 10),
                (41, -1.5, 0, 6),
                (37, 0.5, 0.7, 8),
                (39, 0, 0.3, 5),
            ]
        )
    ]
    clinical = [clinical_photo(kind, seed) for seed, kind in enumerate(range(12))]
    verdicts = [photos.read_photo(image, settings).kind for image in documents + clinical]
    expected = [photos.DOCUMENT] * len(documents) + [photos.CLINICAL] * len(clinical)
    correct = sum(v == e for v, e in zip(verdicts, expected, strict=True))
    assert correct / len(expected) >= 0.9, list(zip(verdicts, expected, strict=True))
    # What matters most for safety: a clinical photo is never read as a lab report.
    assert photos.DOCUMENT not in verdicts[len(documents) :]


def test_without_ocr_the_kind_is_unknown_not_guessed(settings, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)
    assert photos.read_photo(document_photo(REPORT_PAGE), settings).kind == photos.UNKNOWN


def test_an_ocr_failure_leaves_the_photo_unknown(settings, monkeypatch):
    def boom(*args, **kwargs):
        raise ocr.OcrFailed("timeout")

    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "usable_languages", lambda requested: "eng")
    monkeypatch.setattr(ocr, "read_page", boom)
    assert photos.read_photo(clinical_photo(0, 0), settings).kind == photos.UNKNOWN


# ── IMG-04: quality ──────────────────────────────────────────────────────────────────────────────


def textured(seed=0, size=(1000, 800)) -> Image.Image:
    rng = np.random.default_rng(seed)
    array = rng.integers(60, 200, (size[1], size[0], 3), dtype=np.uint8)
    return Image.fromarray(array)


def test_a_sharp_well_lit_photo_has_no_advice():
    assert photos.quality_issues(textured(), (1000, 800)) == []


def test_a_blurred_photo_is_flagged_as_blurry():
    blurred = textured().filter(ImageFilter.GaussianBlur(12))
    assert photos.quality_issues(blurred, (1000, 800)) == ["blurry"]


def test_dark_and_bright_photos_are_flagged_once_each():
    dark = Image.fromarray((np.asarray(textured()) * 0.15).astype(np.uint8))
    bright = Image.fromarray(np.clip(np.asarray(textured()).astype(int) + 140, 0, 255).astype(np.uint8))
    assert photos.quality_issues(dark, (1000, 800)) == ["too_dark"]
    assert photos.quality_issues(bright, (1000, 800)) == ["too_bright"]


def test_a_tiny_photo_is_flagged_for_its_size_whatever_it_looks_like():
    assert "low_resolution" in photos.quality_issues(textured(size=(300, 200)), (300, 200))
    assert "low_resolution" not in photos.quality_issues(textured(size=(300, 200)), (3000, 2000))  # shrunk by us


def test_a_real_page_of_text_is_not_called_blurry():
    assert photos.quality_issues(document_photo(REPORT_PAGE), (1240, 1754)) == []


def test_a_blurred_page_of_text_is_flagged():
    assert "blurry" in photos.quality_issues(document_photo(REPORT_PAGE, blur=9.0), (1240, 1754))


# ── through the API ──────────────────────────────────────────────────────────────────────────────


def _send(client, runtime, data, language="en", filename="photo.jpg"):
    case_id = new_case(client)
    response = upload(client, case_id, data, filename=filename, content_type="image/jpeg")
    assert response.status_code == 202, response.text
    body = response.json()
    runtime.queue.wait(body["job_id"], timeout=90)
    view = client.get(
        f"/api/v2/cases/{case_id}/attachments/{body['attachment_id']}", headers={"Accept-Language": language}
    ).json()
    return case_id, body["attachment_id"], view


@pytest.mark.parametrize(
    "language, fragment",
    [("en", "blurry"), ("hi", "धुंधली"), ("mr", "धूसर")],
)
def test_advice_about_a_poor_photo_comes_in_the_workers_language(client, runtime, language, fragment):
    blurred = textured(size=(900, 700)).filter(ImageFilter.GaussianBlur(14))
    _, _, view = _send(client, runtime, jpeg(blurred), language)
    assert view["stage"] == "READY" and "blurry" in view["summary"]["quality_issues"]
    assert any(fragment in message for message in view["quality_messages"])


def test_a_good_photo_has_no_advice(client, runtime):
    _, _, view = _send(client, runtime, jpeg(textured()))
    assert "quality_messages" not in view and "quality_issues" not in view["summary"]


@needs_ocr
def test_a_photo_of_a_report_is_read_and_a_critical_value_raises_the_assessment(client, runtime, monkeypatch):
    monkeypatch.setattr(model_client, "run_local_gemma_triage", lambda *a, **k: pytest.fail("model called first"))

    class Today(date):
        @classmethod
        def today(cls):
            return cls(2026, 3, 20)

    monkeypatch.setattr("healstation.labs.summary.date", Today)
    monkeypatch.setattr("healstation.labs.parser.date", Today)
    case_id, attachment_id, view = _send(client, runtime, jpeg(document_photo(REPORT_PAGE)), filename="Ramesh_lab.jpg")
    summary = view["summary"]
    assert summary["photo_kind"] == "document" and summary["lab_values"] >= 5 and summary["pages"] == 1
    assert "Ramesh" not in str(view)

    [table] = runtime.attachments.derivatives(case_id, attachment_id, type_="lab_table")
    assert any(row["key"] == "potassium" and row["canonical_value"] == 7.1 for row in table["content"]["results"])

    response = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": "Mild cough for two days"})
    fast = response.json()["fast_path"]
    assert fast["urgency"] == "high" and "critical_labs" in fast["rules_fired"]
    assert fast["reasons"][0]["sources"] == [f"report:{attachment_id}:p1"]
    assert client.get(f"/api/v2/cases/{case_id}/attachments/{attachment_id}/labs").status_code == 200


@needs_ocr
def test_a_photo_of_a_wound_is_kept_but_never_read_as_a_report(client, runtime):
    case_id, attachment_id, view = _send(client, runtime, jpeg(clinical_photo(0, 3)))
    assert view["summary"]["photo_kind"] == "clinical" and "lab_values" not in view["summary"]
    assert runtime.attachments.derivatives(case_id, attachment_id, type_="lab_table") == []
    assert runtime.labs.reports(case_id) == []
    assert client.get(f"/api/v2/cases/{case_id}/attachments/{attachment_id}/labs").status_code == 404


def test_the_unreadable_photo_is_still_attached_when_ocr_is_missing(client, runtime, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)
    case_id, attachment_id, view = _send(client, runtime, jpeg_bytes(size=(900, 700)))
    assert view["stage"] == "READY" and view["summary"]["photo_kind"] == "unknown"
    assert runtime.labs.reports(case_id) == []
