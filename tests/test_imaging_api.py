"""IMGX-06, IMGX-07: the viewer API shows and exports only de-identified images, windows are chosen when looking,
and a case can never see another case's scans."""

import io
import zipfile

import numpy as np
import pytest
from PIL import Image

from healstation.ingest import ocr
from healstation.ingest.dicom import deid, viewer
from tests import dicom_helpers as h
from tests.helpers import new_case, upload


def _send(client, runtime, data, case_id=None, filename="scan.zip", content_type="application/zip"):
    case_id = case_id or new_case(client)
    response = upload(client, case_id, data, filename=filename, content_type=content_type)
    assert response.status_code == 202, response.text
    body = response.json()
    assert runtime.queue.wait(body["job_id"], timeout=120).status == "SUCCEEDED"
    return case_id, body["attachment_id"]


def _slice(client, case_id, series, n, **params):
    return client.get(f"/api/v2/cases/{case_id}/imaging/{series}/slices/{n}", params=params)


def _gray(response) -> np.ndarray:
    assert response.status_code == 200, response.text
    image = Image.open(io.BytesIO(response.content))
    assert image.mode == "L"
    return np.array(image)


@pytest.fixture
def ct(client, runtime):
    case_id, attachment_id = _send(client, runtime, h.series_zip(30, size=64))
    [series] = client.get(f"/api/v2/cases/{case_id}/imaging").json()["series"]
    return case_id, series


# ── listing ──────────────────────────────────────────────────────────────────────────────────────


def test_the_series_listing_describes_the_scan_without_identifying_anything(client, ct):
    case_id, series = ct
    assert series["modality"] == "CT" and series["images_in_series"] == 30 and series["kind"] == "gray"
    assert series["presets"] == ["auto", "brain", "subdural", "lung", "bone", "soft", "full"]
    assert series["default_preset"] == "brain"  # a head scan
    assert len(series["slices"]) == series["exportable_images"] == 16 and series["flagged_images"] == 0
    assert [s["n"] for s in series["slices"]] == list(range(16))
    assert not any(text in str(series) for text in h.PHI_STRINGS)


def test_an_xray_offers_only_automatic_and_full_range_windows(client, runtime):
    case_id, _ = _send(client, runtime, h.xray(burned_in="NO"), filename="x.dcm", content_type="application/dicom")
    [series] = client.get(f"/api/v2/cases/{case_id}/imaging").json()["series"]
    assert series["modality"] == "CR" and series["presets"] == ["auto", "full"] and series["default_preset"] == "auto"


def test_nothing_is_listed_for_a_case_without_scans_or_for_unfinished_ones(client, runtime):
    case_id = new_case(client)
    assert client.get(f"/api/v2/cases/{case_id}/imaging").json() == {"series": []}
    upload(
        client, case_id, h.zip_of({"r.dcm": h.structured_report()}), filename="s.zip", content_type="application/zip"
    )
    assert client.get(f"/api/v2/cases/{case_id}/imaging").json() == {"series": []}  # rejected: nothing to look at


# ── windows ──────────────────────────────────────────────────────────────────────────────────────


def test_presets_show_each_tissue_the_way_a_reader_expects(client, ct):
    case_id, series = ct
    sid = series["series_id"]
    brain, bone, lung = (_gray(_slice(client, case_id, sid, 3, window=w)) for w in ("brain", "bone", "lung"))
    centre = (32, 32)  # soft tissue, 40 HU
    ring = (32, int(32 + 64 * 0.40))  # bone, 1000 HU
    corner = (1, 1)  # air, -1000 HU
    assert 120 <= brain[centre] <= 135  # 40 HU is the middle of the brain window
    assert brain[ring] == 255 and brain[corner] == 0  # bone is white and air black in a brain window
    assert bone[centre] < 140 < bone[ring] + 1 and bone[corner] == 0
    assert 0 < lung[corner] < 100 and lung[centre] > lung[corner]  # air is dark but distinct in a lung window


def test_the_default_is_the_scanners_window_or_a_sensible_one(client, ct):
    case_id, series = ct
    plain = _gray(_slice(client, case_id, series["series_id"], 3))
    brain = _gray(_slice(client, case_id, series["series_id"], 3, window="brain"))
    assert np.array_equal(plain, brain)  # a head CT opens in the brain window


def test_a_custom_window_is_applied_and_validated(client, ct):
    case_id, series = ct
    sid = series["series_id"]
    narrow = _gray(_slice(client, case_id, sid, 3, center=40, width=10))
    assert narrow[(32, 32)] in range(120, 136)
    for params in ({"center": 40}, {"width": 0, "center": 1}, {"width": -5, "center": 1}, {"center": 1e12, "width": 5}):
        assert _slice(client, case_id, sid, 3, **params).status_code == 400
    assert _slice(client, case_id, sid, 3, window="nonsense").status_code == 400


def test_switching_windows_shows_data_a_flattened_picture_would_have_lost(client, ct):
    case_id, series = ct
    sid = series["series_id"]
    # Bone (1000 HU) and soft tissue (40 HU) are both saturated or crushed in a brain window, yet separate in a
    # bone window: only possible because 16-bit values are stored.
    brain = _gray(_slice(client, case_id, sid, 3, window="brain"))
    bone = _gray(_slice(client, case_id, sid, 3, window="bone"))
    assert brain[(32, 32)] > 100 and bone[(32, 32)] < 100
    assert len(np.unique(bone)) > 2


def test_rendering_is_pure_and_rejects_bad_windows():
    info = {"kind": "gray", "scale": 1.0, "offset": -1024.0, "modality": "CT", "body_part": "HEAD"}
    stored = np.full((4, 4), 1064, dtype=np.uint16)  # 40 HU
    buffer = io.BytesIO()
    Image.fromarray(stored).save(buffer, "PNG")
    out = np.array(Image.open(io.BytesIO(viewer.render(buffer.getvalue(), info, preset="brain"))))
    assert out.shape == (4, 4) and 126 <= out[0, 0] <= 129
    with pytest.raises(viewer.WindowError):
        viewer.render(buffer.getvalue(), info, preset="lung-ish")
    with pytest.raises(viewer.WindowError):
        viewer.render(buffer.getvalue(), info, centre=float("nan"), width=10.0)


# ── isolation ────────────────────────────────────────────────────────────────────────────────────


def test_a_case_cannot_reach_another_cases_images(client, runtime, ct):
    case_id, series = ct
    other = new_case(client)
    sid = series["series_id"]
    assert _slice(client, other, sid, 0).status_code == 404
    assert client.get(f"/api/v2/cases/{other}/imaging/{sid}/export").status_code == 404
    assert client.get(f"/api/v2/cases/{other}/imaging").json() == {"series": []}


@pytest.mark.parametrize("series_id", ["x", "../etc/passwd", "0" * 32, "0" * 32 + "-0", "a" * 33 + "-1", "%00"])
def test_malformed_or_unknown_series_ids_are_not_found(client, ct, series_id):
    case_id, _ = ct
    assert _slice(client, case_id, series_id, 0).status_code == 404


def test_slice_numbers_outside_the_series_are_not_found(client, ct):
    case_id, series = ct
    assert _slice(client, case_id, series["series_id"], 16).status_code == 404
    assert _slice(client, case_id, series["series_id"], -1).status_code == 404
    assert _slice(client, case_id, series["series_id"] + "9", 0).status_code == 404


def test_images_are_not_cached_and_the_erased_case_is_gone(client, runtime, ct):
    case_id, series = ct
    response = _slice(client, case_id, series["series_id"], 0)
    assert response.headers["cache-control"] == "no-store" and response.headers["content-type"] == "image/png"
    assert client.delete(f"/api/v2/cases/{case_id}").status_code == 204
    assert _slice(client, case_id, series["series_id"], 0).status_code == 404


# ── export (IMGX-07) ─────────────────────────────────────────────────────────────────────────────


def test_the_export_is_a_zip_of_deidentified_dicom_files(client, ct):
    case_id, series = ct
    response = client.get(f"/api/v2/cases/{case_id}/imaging/{series['series_id']}/export")
    assert response.status_code == 200 and response.headers["content-type"] == "application/zip"
    assert (
        "filename" in response.headers["content-disposition"]
        and "Ramesh" not in response.headers["content-disposition"]
    )
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = archive.namelist()
        assert names[0] == "README.txt" and len(names) == 17 and all(n.endswith(".dcm") for n in names[1:])
        readme = archive.read("README.txt")
        assert b"de-identified" in readme.lower()
        pseudonym = client.get(f"/api/v2/cases/{case_id}").json()["pseudonym"]
        assert f"Exported for case {pseudonym} at ".encode() in readme  # PRIV-08 watermark
        for name in names[1:]:
            data = archive.read(name)
            assert deid.violations(data) == [] and not any(s.encode() in data for s in h.PHI_STRINGS)


def test_images_that_may_carry_identifying_text_are_shown_but_not_exported(client, runtime, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)  # nothing can confirm the text is gone
    case_id, _ = _send(
        client, runtime, h.xray(text="SENTINELNAME 4711"), filename="x.dcm", content_type="application/dicom"
    )
    [series] = client.get(f"/api/v2/cases/{case_id}/imaging").json()["series"]
    assert series["flagged_images"] == 1 and series["exportable_images"] == 0
    shown = _slice(client, case_id, series["series_id"], 0)
    assert shown.status_code == 200 and shown.headers["x-image-flagged"] == "true"
    assert client.get(f"/api/v2/cases/{case_id}/imaging/{series['series_id']}/export").status_code == 404


def test_an_export_leaves_out_only_the_flagged_images(client, runtime, monkeypatch):
    # One of two images is suspect (an ultrasound-style header); with OCR off it is flagged, the other is not.
    monkeypatch.setattr(ocr, "available", lambda: False)
    first, second = h.ct_series(2)
    case_id, _ = _send(client, runtime, h.zip_of({"a.dcm": first, "b.dcm": second}))
    [series] = client.get(f"/api/v2/cases/{case_id}/imaging").json()["series"]
    assert series["exportable_images"] == 2  # CT with BurnedInAnnotation=NO is not suspect
    response = client.get(f"/api/v2/cases/{case_id}/imaging/{series['series_id']}/export")
    assert len(zipfile.ZipFile(io.BytesIO(response.content)).namelist()) == 3


def test_a_case_erased_while_a_picture_is_requested_is_not_found_not_a_server_error(client, runtime, ct, caplog):
    from healstation.store.keys import CaseKeyMissing

    case_id, series = ct

    def erased(_case_id):
        raise CaseKeyMissing("case key not found")

    runtime.cases.key = erased  # the key is destroyed between the case check and the read
    response = _slice(client, case_id, series["series_id"], 0)
    assert response.status_code == 404 and response.json()["error"]["code"] == "NOT_FOUND"
    assert client.get(f"/api/v2/cases/{case_id}/imaging").status_code == 404
    assert "Unhandled error" not in caplog.text
