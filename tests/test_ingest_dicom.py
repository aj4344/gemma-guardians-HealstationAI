"""IMGX-01, IMGX-02, IMGX-05: a scan upload is read inside a sandbox, hostile archives are refused, and a long
series is reduced to a handful of key images."""

import io
import stat
import struct
import time
import zipfile

import numpy as np
import pytest
from PIL import Image
from pydicom import dcmread

from healstation.ingest.dicom import archive, series
from healstation.settings import Settings
from tests import dicom_helpers as h

LIMITS = archive.Limits(max_entries=20, max_total_bytes=16 << 20, max_entry_bytes=4 << 20, max_ratio=100)


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "data", kek_use_keyring=False, kek_auto_create=False)


def _zip(entries: dict[str, bytes]) -> io.BytesIO:
    return io.BytesIO(h.zip_of(entries))


def _upload(data: bytes, settings, *, is_zip=True) -> series.Upload:
    return series.Upload(io.BytesIO(data), is_zip, settings)


def _dcm(index=0, **kw) -> bytes:
    return h.ct_slice(index, 4, **kw)


# ── archives (IMGX-01) ───────────────────────────────────────────────────────────────────────────


def test_a_plain_series_archive_lists_its_files():
    entries = archive.inspect(_zip({f"a/{i}.dcm": _dcm(i) for i in range(4)}), LIMITS)
    assert len(entries) == 4


@pytest.mark.parametrize("name", ["../../evil.dcm", "/etc/evil.dcm", "a/../../evil.dcm", "C:\\evil.dcm", "\\\\host\\x"])
def test_names_that_climb_out_or_are_absolute_are_refused(name):
    with pytest.raises(archive.ArchiveRejected) as caught:
        archive.inspect(_zip({"ok.dcm": _dcm(), name: _dcm(1)}), LIMITS)
    assert caught.value.code == "ZIP_PATH_TRAVERSAL"


def test_a_symlink_entry_is_refused():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        link = zipfile.ZipInfo("link.dcm")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(link, "/etc/passwd")
    with pytest.raises(archive.ArchiveRejected) as caught:
        archive.inspect(buffer, LIMITS)
    assert caught.value.code == "ZIP_PATH_TRAVERSAL"


def test_an_encrypted_entry_is_refused():
    data = bytearray(h.zip_of({"secret.dcm": b"x" * 40}))
    for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):  # the encryption bit, in both headers
        at = data.find(signature)
        data[at + offset] |= 0x1
    with pytest.raises(archive.ArchiveRejected) as caught:
        archive.inspect(io.BytesIO(bytes(data)), LIMITS)
    assert caught.value.code == "CORRUPT_FILE"


def test_too_many_entries_are_refused_by_the_directory_alone():
    with pytest.raises(archive.ArchiveRejected) as caught:
        archive.inspect(_zip({f"{i}.dcm": b"x" for i in range(LIMITS.max_entries + 1)}), LIMITS)
    assert caught.value.code == "ZIP_BOMB"


def test_a_directory_that_claims_millions_of_entries_is_refused_before_it_is_loaded():
    data = bytearray(h.zip_of({"a.dcm": _dcm()}))
    at = data.rfind(b"PK\x05\x06")
    struct.pack_into("<HH", data, at + 8, 60000, 60000)  # entries on this disk, entries in total
    with pytest.raises(archive.ArchiveRejected) as caught:
        archive.inspect(io.BytesIO(bytes(data)), LIMITS)
    assert caught.value.code == "ZIP_BOMB"


def test_a_highly_compressed_entry_is_refused_by_ratio():
    # 3 MiB of zeros deflates to a few kB: far more than 100:1.
    with pytest.raises(archive.ArchiveRejected) as caught:
        archive.inspect(_zip({"bomb.dcm": b"\x00" * (3 << 20)}), LIMITS)
    assert caught.value.code == "ZIP_BOMB"


def test_an_entry_larger_than_the_per_file_cap_is_refused():
    big = np.random.default_rng(1).integers(0, 255, 5 << 20, dtype=np.uint8).tobytes()
    with pytest.raises(archive.ArchiveRejected) as caught:
        archive.inspect(_zip({"big.dcm": big}), LIMITS)
    assert caught.value.code == "ZIP_BOMB"


def test_the_total_uncompressed_size_is_capped():
    rng = np.random.default_rng(2)
    parts = {f"{i}.dcm": rng.integers(0, 255, 3 << 20, dtype=np.uint8).tobytes() for i in range(6)}
    with pytest.raises(archive.ArchiveRejected) as caught:
        archive.inspect(_zip(parts), LIMITS)
    assert caught.value.code == "ZIP_BOMB"


def test_a_nested_archive_is_refused_when_it_is_read():
    inner = h.zip_of({"x.dcm": _dcm()})
    buffer = _zip({"ok.dcm": _dcm(), "inner.bin": inner})
    entries = archive.inspect(buffer, LIMITS)
    with pytest.raises(archive.ArchiveRejected) as caught:
        list(archive.iter_files(buffer, entries, LIMITS))
    assert caught.value.code == "UNSUPPORTED_TYPE"


def test_files_that_are_not_dicom_are_skipped_not_trusted():
    buffer = _zip({"README.txt": b"hello", "a.dcm": _dcm(), "thumb.jpg": b"\xff\xd8\xff" + b"0" * 200})
    entries = archive.inspect(buffer, LIMITS)
    assert [order for order, _ in archive.iter_files(buffer, entries, LIMITS)] == [1]


def test_garbage_and_truncated_archives_are_corrupt_not_a_crash():
    for data in (b"PK\x03\x04 not a zip", h.zip_of({"a.dcm": _dcm()})[:-30]):
        with pytest.raises(archive.ArchiveRejected) as caught:
            archive.inspect(io.BytesIO(data), LIMITS)
        assert caught.value.code in {"CORRUPT_FILE", "ZIP_BOMB"}


# ── reading in the sandbox (IMGX-02) ─────────────────────────────────────────────────────────────


def _survey(data, settings, **kw):
    upload = _upload(data, settings, **kw)
    upload.prepare()
    return upload, series.run_survey(upload, settings, timeout=60)


def test_a_zip_is_grouped_into_series_with_the_modality(settings):
    _, survey = _survey(h.series_zip(6), settings)
    [only] = survey.series
    assert only.modality == "CT" and only.count == 6 and survey.skipped_non_image == 0


def test_two_series_in_one_zip_stay_apart(settings):
    first, second = h.ct_series(4), h.ct_series(3)
    files = {f"a{i}.dcm": d for i, d in enumerate(first)} | {f"b{i}.dcm": d for i, d in enumerate(second)}
    _, survey = _survey(h.zip_of(files), settings)
    assert sorted(s.count for s in survey.series) == [3, 4]


def test_a_structured_report_is_not_an_image(settings):
    with pytest.raises(series.DicomRejected) as caught:
        _survey(h.zip_of({"report.dcm": h.structured_report()}), settings)
    assert caught.value.code == "DICOM_UNSUPPORTED_SOP"


def test_a_report_next_to_images_is_skipped(settings):
    files = {"report.dcm": h.structured_report(), **{f"{i}.dcm": d for i, d in enumerate(h.ct_series(3))}}
    _, survey = _survey(h.zip_of(files), settings)
    assert survey.skipped_non_image == 1 and survey.series[0].count == 3


def test_a_single_dcm_file_works_without_a_zip(settings):
    _, survey = _survey(h.xray(), settings, is_zip=False)
    assert survey.series[0].modality == "CR"


def test_a_zip_with_no_dicom_in_it_is_refused(settings):
    with pytest.raises(series.DicomRejected) as caught:
        _survey(h.zip_of({"a.txt": b"hello"}), settings)
    assert caught.value.code == "CORRUPT_FILE"


def test_a_header_that_claims_a_huge_picture_is_refused_before_decoding(settings):
    ds = dcmread(io.BytesIO(h.ct_slice(0, 1)))
    ds.Rows = ds.Columns = 30000  # 900 million pixels, with a few kB of pixel data
    with pytest.raises(series.DicomRejected) as caught:
        _survey(h.write(ds), settings, is_zip=False)
    assert caught.value.code == "IMAGE_TOO_LARGE"


def test_a_truncated_pixel_buffer_is_corrupt_not_a_crash(settings):
    data = h.ct_slice(0, 1)
    with pytest.raises(series.DicomRejected) as caught:
        upload = _upload(data[:-2000], settings, is_zip=False)
        upload.prepare()
        series.run_render(
            upload, series.run_survey(upload, settings, timeout=60).series[0].images, settings, timeout=60
        )
    assert caught.value.code in {"CORRUPT_FILE", "DICOM_UNSUPPORTED_SYNTAX"}


def test_a_scan_whose_decoder_runs_out_of_memory_is_stopped_by_the_limit(settings):
    # The same file reads with the normal budget and fails when the budget is tiny: the limit is really applied.
    data = h.series_zip(3)
    assert _survey(data, settings)[1].series
    tight = Settings(
        data_dir=settings.data_dir, kek_use_keyring=False, kek_auto_create=False, dicom_worker_memory_mb=48
    )
    with pytest.raises(series.DicomRejected):
        _survey(data, tight)


def _render(data, settings, count=3, **kw):
    upload, survey = _survey(data, settings, **kw)
    chosen = series.pick_key_images(survey.series[0].images, count)
    return series.run_render(upload, chosen, settings, timeout=60)


def test_a_ct_slice_keeps_its_real_values_in_a_16_bit_picture(settings):
    [first, *_] = _render(h.series_zip(4), settings, count=1)
    assert first.kind == "gray"
    image = Image.open(io.BytesIO(first.png))
    assert image.mode.startswith("I;16") or image.mode == "I"
    values = np.array(image).astype(np.float64) * first.scale + first.offset
    # Air is -1000 HU, soft tissue 40 HU: the rescale slope and intercept were applied and are recoverable.
    assert values.min() == pytest.approx(-1000, abs=2) and 30 < np.median(values[30:34, 30:34]) < 50


def test_the_header_facts_come_back_as_plain_validated_numbers(settings):
    [first, *_] = _render(h.series_zip(4), settings, count=1)
    meta = first.meta
    assert meta["modality"] == "CT" and meta["body_part"] == "HEAD"
    assert meta["pixel_spacing"] == [0.7, 0.7] and meta["slice_thickness"] == 5.0
    assert all(not isinstance(value, str) or len(value) < 80 for value in meta.values() if value is not None)
    dumped = repr(meta)
    assert not any(s in dumped for s in h.PHI_STRINGS)


def test_a_jpeg2000_compressed_slice_is_decoded(settings):
    [first] = _render(h.jpeg2000_ct(), settings, count=1, is_zip=False)
    assert first.width == 64 and first.kind == "gray"


def test_monochrome1_is_shown_the_right_way_round(settings):
    [normal] = _render(h.xray(burned_in="NO"), settings, count=1, is_zip=False)
    [inverted] = _render(h.xray(burned_in="NO", monochrome1=True), settings, count=1, is_zip=False)
    a = np.array(Image.open(io.BytesIO(normal.png))).astype(float)
    b = np.array(Image.open(io.BytesIO(inverted.png))).astype(float)
    assert np.corrcoef(a.ravel(), b.ravel())[0, 1] < -0.99


def test_a_multi_frame_file_yields_one_image_per_frame(settings):
    ds = dcmread(io.BytesIO(h.ct_slice(0, 1)))
    frame = ds.PixelData
    ds.NumberOfFrames = 3
    ds.PixelData = frame * 3
    _, survey = _survey(h.write(ds), settings, is_zip=False)
    assert survey.series[0].count == 3


def test_an_rgb_ultrasound_is_kept_in_colour(settings):
    ds = dcmread(io.BytesIO(h.ct_slice(0, 1, size=32)))
    ds.SOPClassUID = h.US_SOP
    ds.file_meta.MediaStorageSOPClassUID = h.US_SOP
    ds.Modality = "US"
    ds.SamplesPerPixel = 3
    ds.PhotometricInterpretation = "RGB"
    ds.PlanarConfiguration = 0
    ds.BitsAllocated = ds.BitsStored = 8
    ds.HighBit = 7
    ds.PixelRepresentation = 0
    ds.PixelData = np.full((32, 32, 3), (200, 40, 40), dtype=np.uint8).tobytes()
    del ds.RescaleIntercept, ds.RescaleSlope
    [rendered] = _render(h.write(ds), settings, count=1, is_zip=False)
    assert rendered.kind == "rgb" and Image.open(io.BytesIO(rendered.png)).mode == "RGB"


# ── key images (IMGX-05) ─────────────────────────────────────────────────────────────────────────


def _images(count, spike=None):
    return [
        series.Image(order=i, file=i, frame=0, position=float(i), variance=100.0 if i == spike else 1.0)
        for i in range(count)
    ]


def test_a_short_series_is_kept_whole():
    assert len(series.pick_key_images(_images(5), 16)) == 5


def test_a_long_series_is_reduced_to_the_limit_in_order_and_covers_both_ends():
    chosen = series.pick_key_images(_images(300), 16)
    positions = [image.position for image in chosen]
    assert len(chosen) == 16 and positions == sorted(positions)
    assert positions[0] == 0 and positions[-1] == 299
    gaps = np.diff(positions)
    assert gaps.max() < 60  # no part of the series is left unseen


def test_the_most_varied_slice_is_always_among_the_key_images():
    chosen = series.pick_key_images(_images(300, spike=137), 16)
    assert 137 in {image.position for image in chosen}


def test_the_survey_picks_up_the_slice_that_stands_out(settings):
    upload, survey = _survey(h.series_zip(40, size=64, bright_at=23), settings)
    chosen = series.pick_key_images(survey.series[0].images, 6)
    brightest = max(survey.series[0].images, key=lambda image: image.variance)
    assert brightest in chosen


def test_a_three_hundred_slice_ct_is_reduced_within_the_time_budget(settings):
    data = h.series_zip(300, size=256, bright_at=151)
    started = time.monotonic()
    upload, survey = _survey(data, settings)
    chosen = series.pick_key_images(survey.series[0].images, settings.max_key_slices)
    rendered = series.run_render(upload, chosen, settings, timeout=60)
    assert len(rendered) == settings.max_key_slices and survey.series[0].count == 300
    assert time.monotonic() - started < 60  # IMGX-05 (measured on this machine, not the reference hardware)
