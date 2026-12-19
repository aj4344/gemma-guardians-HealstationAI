"""IMGX-03, IMGX-04, INV-7: only de-identified derivatives of a scan are ever kept, burned-in text is cleaned or
flagged, and the whole pipeline works through the API."""

import io
import logging

import numpy as np
import pytest
from PIL import Image
from pydicom import dcmread
from pydicom.dataset import Dataset
from pydicom.sequence import Sequence

from healstation.ingest import ocr
from healstation.ingest.dicom import deid, phi, process, series
from healstation.settings import Settings
from tests import dicom_helpers as h
from tests.helpers import new_case, upload

SECRET = b"k" * 32
needs_ocr = pytest.mark.skipif(not ocr.available(), reason="tesseract is not installed")


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "data", kek_use_keyring=False, kek_auto_create=False)


def _run(data, settings, *, is_zip=True, secret=SECRET) -> process.Processed:
    return process.process(series.Upload(io.BytesIO(data), is_zip, settings), settings, secret, timeout=lambda: 120.0)


def _tags(dicom: bytes) -> Dataset:
    return dcmread(io.BytesIO(dicom))


def _everything(ds: Dataset):
    for element in ds:
        yield element
        if element.VR == "SQ":
            for item in element.value:
                yield from _everything(item)


# ── de-identification (IMGX-03, INV-7) ───────────────────────────────────────────────────────────


def test_no_identifying_string_survives_in_any_stored_file(settings):
    done = _run(h.series_zip(6), settings)
    blobs = [image.dicom for s in done.series for image in s.images]
    assert blobs
    for blob in blobs:
        for text in h.PHI_STRINGS + ["OTHER-SENTINEL", "STUDYID-SENTINEL", "SENTINEL PRIVATE", "REQ-SENTINEL"]:
            assert text.encode() not in blob, text


def test_every_appendix_c_attribute_is_empty_or_absent_and_there_are_no_dates_or_private_tags(settings):
    done = _run(h.series_zip(5), settings)
    for image in (i for s in done.series for i in s.images):
        ds = _tags(image.dicom)
        assert str(ds.PatientIdentityRemoved) == "YES" and ds.DeidentificationMethod
        for element in _everything(ds):
            tag = (element.tag.group, element.tag.element)
            assert not element.tag.is_private, element.tag
            assert element.VR not in ("DA", "TM", "DT") or element.value in ("", None), element.tag
            if tag in deid.APPENDIX_C_TAGS:
                assert element.value in ("", None, []) or len(element.value) == 0, deid.APPENDIX_C_TAGS[tag]
        assert deid.violations(image.dicom) == []


def test_the_technical_facts_a_reader_needs_are_kept(settings):
    done = _run(h.series_zip(4), settings)
    ds = _tags(done.series[0].images[0].dicom)
    assert ds.Modality == "CT" and ds.BodyPartExamined == "HEAD"
    assert [float(v) for v in ds.PixelSpacing] == [0.7, 0.7] and float(ds.SliceThickness) == 5.0
    assert ds.pixel_array.shape == (64, 64)
    hu = ds.pixel_array.astype(float) * float(ds.RescaleSlope) + float(ds.RescaleIntercept)
    assert hu.min() == pytest.approx(-1000, abs=2)


def test_unique_ids_are_replaced_but_stay_consistent_within_the_case(settings):
    original = h.ct_series(4)
    done = _run(h.zip_of({f"{i}.dcm": d for i, d in enumerate(original)}), settings)
    new = [_tags(i.dicom) for i in done.series[0].images]
    old = dcmread(io.BytesIO(original[0]))
    assert len({d.SeriesInstanceUID for d in new}) == 1 and len({d.SOPInstanceUID for d in new}) == len(new)
    assert new[0].SeriesInstanceUID != old.SeriesInstanceUID and new[0].StudyInstanceUID != old.StudyInstanceUID
    again = _run(h.zip_of({f"{i}.dcm": d for i, d in enumerate(original)}), settings)
    assert _tags(again.series[0].images[0].dicom).SeriesInstanceUID == new[0].SeriesInstanceUID


def test_another_case_gets_unlinkable_ids(settings):
    data = h.series_zip(3)
    a = _tags(_run(data, settings, secret=b"a" * 32).series[0].images[0].dicom)
    b = _tags(_run(data, settings, secret=b"b" * 32).series[0].images[0].dicom)
    assert a.SeriesInstanceUID != b.SeriesInstanceUID and a.StudyInstanceUID != b.StudyInstanceUID


def test_acquisition_time_is_only_kept_relative_to_the_first_image(settings):
    done = _run(h.series_zip(5), settings)
    relative = [image.info["relative_s"] for image in done.series[0].images]
    assert relative[0] == 0 and relative == sorted(relative) and relative[-1] > 0  # D13: no clock time, no date
    assert relative[-1] < 600  # the scan was acquired at 10:00 (36 000 s into the day); only the span survives
    assert not any("acquisition" in key for image in done.series[0].images for key in image.info)


def test_the_viewer_picture_matches_the_stored_scan_and_carries_no_text(settings):
    done = _run(h.series_zip(3), settings)
    image = done.series[0].images[0]
    assert image.png.startswith(b"\x89PNG") and not any(s.encode() in image.png for s in h.PHI_STRINGS)
    assert not any(isinstance(v, str) and len(v) > 40 for v in image.info.values())


# the self-check must catch what a bug could let through ─────────────────────────────────────────


def _clean_dataset() -> Dataset:
    meta = {k: None for k in ("body_part", "slice_thickness", "spacing_between_slices", "pixel_spacing")}
    meta.update(modality="CT", sop_class=h.CT_SOP, orientation=None, position=None, window_center=None)
    meta.update(window_width=None)
    pixels = np.zeros((8, 8), dtype=np.uint16)
    uids = {"instance": "2.25.1", "study": "2.25.2", "series": "2.25.3", "frame_of_reference": ""}
    return dcmread(
        io.BytesIO(
            deid.build(
                meta,
                pixels,
                kind="gray",
                scale=1,
                offset=0,
                uids=uids,
                instance_number=1,
                pixels_masked=False,
                burned_in_remaining=False,
            )
        )
    )


def _save(ds: Dataset) -> bytes:
    buffer = io.BytesIO()
    ds.save_as(buffer, enforce_file_format=True)
    return buffer.getvalue()


@pytest.mark.parametrize(
    "tamper",
    [
        lambda ds: setattr(ds, "PatientName", "SENTINEL^NAME"),
        lambda ds: setattr(ds, "PatientID", "MRN-1"),
        lambda ds: setattr(ds, "InstitutionName", "SOME HOSPITAL"),
        lambda ds: setattr(ds, "StudyDate", "20250102"),
        lambda ds: setattr(ds, "AcquisitionDate", "20250102"),
        lambda ds: ds.add_new((0x0009, 0x1001), "LO", "private"),
        lambda ds: setattr(ds, "PatientIdentityRemoved", "NO"),
        lambda ds: setattr(ds, "SeriesDescription", "Head CT for Ramesh"),
    ],
)
def test_the_self_check_refuses_a_file_that_still_identifies(tamper):
    ds = _clean_dataset()
    assert deid.violations(_save(ds)) == []
    tamper(ds)
    assert deid.violations(_save(ds))
    with pytest.raises(deid.DeidFailed):
        deid.verify(_save(ds))


def test_the_self_check_looks_inside_sequences():
    ds = _clean_dataset()
    item = Dataset()
    item.PatientName = "NESTED^NAME"
    ds.add_new((0x0040, 0x0275), "SQ", Sequence([item]))
    assert deid.violations(_save(ds))


@pytest.mark.parametrize(
    "key,value",
    [
        ("modality", "ZZ"),
        ("body_part", "head and neck, mr x"),
        ("pixel_spacing", [0.7]),
        ("slice_thickness", float("nan")),
        ("rows", 0),
        ("photometric", "WEIRD"),
        ("series_uid", "1.2.3; drop table"),
        ("burned_in", "MAYBE"),
    ],
)
def test_the_sandbox_answer_is_validated_not_trusted(key, value):
    raw = {"modality": "CT", "rows": 8, "cols": 8, "photometric": "MONOCHROME2", "series_uid": "1.2.3"}
    assert deid.clean_meta(raw)
    with pytest.raises(deid.DeidFailed):
        deid.clean_meta({**raw, key: value})


# ── burned-in text (IMGX-04) ─────────────────────────────────────────────────────────────────────


def test_which_images_are_checked_for_burned_in_text():
    assert phi.is_suspect({"modality": "US", "burned_in": None})
    assert phi.is_suspect({"modality": "CT", "burned_in": "YES"})
    assert phi.is_suspect({"modality": "CR", "burned_in": None})
    assert phi.is_suspect({"modality": "CT", "sop_class": "1.2.840.10008.5.1.4.1.1.7", "burned_in": None})
    assert not phi.is_suspect({"modality": "CT", "burned_in": "NO"})
    assert not phi.is_suspect({"modality": "CR", "burned_in": "NO"})


@needs_ocr
def test_text_drawn_into_the_picture_is_blanked_and_checked(settings):
    done = _run(h.xray(text="SENTINELNAME 4711", burned_in="YES"), settings, is_zip=False)
    [image] = done.series[0].images
    assert image.info["text_removed"] and not image.info["may_contain_identifying_text"]
    assert done.masked_images == 1 and done.flagged_images == 0
    pixels = np.array(Image.open(io.BytesIO(image.png))).astype(np.float64)
    low, high = np.percentile(pixels, [1, 99])
    preview = Image.fromarray((np.clip((pixels - low) / (high - low), 0, 1) * 255).astype(np.uint8))
    words = " ".join(
        w.text for w in ocr.read_words(preview.resize((preview.width * 2, preview.height * 2)), "eng", timeout=30)
    )
    assert "SENTINEL" not in words.upper() and "4711" not in words
    ds = _tags(image.dicom)
    assert ds.BurnedInAnnotation == "NO"
    assert any(item.CodeValue == "113101" for item in ds.DeidentificationMethodCodeSequence)


@needs_ocr
def test_an_image_with_nothing_drawn_on_it_is_left_alone(settings):
    done = _run(h.xray(text=None, burned_in=None), settings, is_zip=False)
    [image] = done.series[0].images
    assert not image.info["text_removed"] and image.info["ocr_checked"]
    assert not image.info["may_contain_identifying_text"]


@needs_ocr
def test_a_header_that_declares_text_nobody_can_find_is_flagged_not_passed(settings):
    done = _run(h.xray(text=None, burned_in="YES"), settings, is_zip=False)
    [image] = done.series[0].images
    assert image.info["ocr_checked"] and image.info["may_contain_identifying_text"]


def test_without_ocr_a_suspect_image_is_flagged_not_trusted(settings, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)
    done = _run(h.xray(text="SENTINELNAME 4711", burned_in="YES"), settings, is_zip=False)
    [image] = done.series[0].images
    assert image.info["may_contain_identifying_text"] and not image.info["ocr_checked"]
    assert done.flagged_images == 1
    assert _tags(image.dicom).BurnedInAnnotation == "YES"  # the file says what it still might contain


def test_text_that_cannot_be_removed_is_flagged(settings, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "usable_languages", lambda requested: "eng")
    word = ocr.Word("SENTINEL", 95.0, 4, 4, 100, 30)
    monkeypatch.setattr(ocr, "read_words", lambda image, languages, timeout: [word])  # still there after masking
    done = _run(h.xray(text="SENTINELNAME", burned_in="YES"), settings, is_zip=False)
    [image] = done.series[0].images
    assert image.info["text_removed"] and image.info["may_contain_identifying_text"]


def test_short_marks_such_as_laterality_letters_are_not_blanked():
    words = [ocr.Word("R", 95, 0, 0, 10, 10), ocr.Word("L", 95, 0, 0, 10, 10), ocr.Word("12", 90, 0, 0, 10, 10)]
    assert phi._text_words(words) == []
    assert len(phi._text_words([ocr.Word("Name", 95, 0, 0, 10, 10), ocr.Word("Name", 20, 0, 0, 10, 10)])) == 1


# ── through the API: job, privacy, rejection ─────────────────────────────────────────────────────


def _send(client, runtime, data, filename="Ramesh_head_ct.zip", content_type="application/zip"):
    case_id = new_case(client)
    response = upload(client, case_id, data, filename=filename, content_type=content_type)
    assert response.status_code == 202, response.text
    body = response.json()
    job = runtime.queue.wait(body["job_id"], timeout=120)
    view = client.get(f"/api/v2/cases/{case_id}/attachments/{body['attachment_id']}").json()
    return case_id, body["attachment_id"], view, job


def test_a_ct_zip_becomes_ready_and_only_deidentified_derivatives_remain(client, runtime):
    case_id, attachment_id, view, job = _send(client, runtime, h.series_zip(30, size=64))
    assert job.status == "SUCCEEDED" and view["stage"] == "READY", view
    summary = view["summary"]
    assert summary["type"] == "scan" and summary["series"][0]["modality"] == "CT"
    assert summary["series"][0]["images_in_series"] == 30
    assert summary["series"][0]["key_images"] == runtime.settings.max_key_slices
    assert "Ramesh" not in str(view) and not any(s in str(view) for s in h.PHI_STRINGS)

    shown = runtime.attachments.derivatives(case_id, attachment_id, type_="key_image")
    kept = runtime.attachments.derivatives(case_id, attachment_id, type_="deid_dicom")
    assert len(shown) == len(kept) == runtime.settings.max_key_slices

    # INV-6/7: the original is gone; the case's files hold ciphertext only, and no identifier is anywhere on disk.
    for path in runtime.blobs.cases_dir.rglob("*"):
        if path.is_file():
            content = path.read_bytes()
            assert b"DICM" not in content and not any(s.encode() in content for s in h.PHI_STRINGS)
    assert runtime.attachments.get(case_id, attachment_id).raw_blob_id is None


def test_a_single_dicom_file_is_accepted_too(client, runtime):
    _, _, view, job = _send(client, runtime, h.xray(burned_in="NO"), "scan.dcm", "application/dicom")
    assert job.status == "SUCCEEDED" and view["summary"]["series"][0]["modality"] == "CR"


def test_stored_scan_derivatives_decrypt_to_the_deidentified_scan(client, runtime):
    case_id, attachment_id, _, _ = _send(client, runtime, h.series_zip(4))
    [first, *_] = runtime.attachments.derivatives(case_id, attachment_id, type_="deid_dicom")
    key = runtime.cases.key(case_id)
    with runtime.cases.blobs.reader(case_id, first["blob_id"], key) as reader:
        stored = reader.read()
    assert deid.violations(stored) == [] and _tags(stored).Modality == "CT"


def test_a_study_with_only_a_report_is_rejected_with_a_reason(client, runtime):
    _, _, view, job = _send(client, runtime, h.zip_of({"r.dcm": h.structured_report()}))
    assert job.status == "FAILED" and view["stage"] == "REJECTED" and view["reason_code"] == "DICOM_UNSUPPORTED_SOP"


@pytest.mark.parametrize(
    "files,code",
    [
        ({"../../x.dcm": h.ct_slice(0, 1)}, "ZIP_PATH_TRAVERSAL"),
        ({"a.dcm": b"\x00" * (200 << 20)}, "ZIP_BOMB"),
        ({"a.dcm": h.ct_slice(0, 1), "n.zip": h.zip_of({"b.dcm": h.ct_slice(0, 1)})}, "UNSUPPORTED_TYPE"),
        ({"readme.txt": b"hello"}, "CORRUPT_FILE"),
    ],
)
def test_hostile_archives_are_rejected_with_the_right_reason_and_nothing_is_kept(client, runtime, files, code):
    case_id, attachment_id, view, job = _send(client, runtime, h.zip_of(files))
    assert view["stage"] == "REJECTED" and view["reason_code"] == code, view
    assert runtime.attachments.derivatives(case_id, attachment_id) == []
    assert runtime.attachments.get(case_id, attachment_id).raw_blob_id is None


def test_a_rejected_scan_leaves_nothing_readable_on_disk(client, runtime):
    _send(client, runtime, h.zip_of({"a.dcm": h.ct_slice(0, 1), "../b.dcm": h.ct_slice(1, 2)}))
    for path in runtime.blobs.cases_dir.rglob("*"):
        if path.is_file():
            assert b"DICM" not in path.read_bytes()


def test_erasing_the_case_destroys_the_scan_derivatives(client, runtime):
    case_id, attachment_id, _, _ = _send(client, runtime, h.series_zip(3))
    assert client.delete(f"/api/v2/cases/{case_id}").status_code == 204
    assert not any(p.is_file() for p in runtime.blobs.cases_dir.rglob("*") if case_id in str(p))


def test_no_identifier_or_filename_reaches_the_logs(client, runtime, caplog):
    caplog.set_level(logging.DEBUG)
    _send(client, runtime, h.series_zip(4), filename="Ramesh_SENTINELFAMILY_ct.zip")
    text = "\n".join(record.getMessage() + repr(getattr(record, "hs", "")) for record in caplog.records)
    assert not any(s in text for s in h.PHI_STRINGS) and "Ramesh" not in text


def test_scans_are_not_processed_when_the_upload_is_not_a_scan(client, runtime):
    case_id = new_case(client)
    response = upload(client, case_id, b"MZ" + b"\x00" * 200, filename="scan.dcm", content_type="application/dicom")
    assert response.status_code in (400, 415) and response.json()["error"]["code"] == "UNSUPPORTED_TYPE"
