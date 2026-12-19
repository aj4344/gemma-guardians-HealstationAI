"""Phase 3 exit: the de-identifier and the whole scan pipeline against a public DICOM corpus.

The corpus is the test data that ships inside pydicom (real files from several vendors: CT, MR, ultrasound,
secondary captures, compressed and big-endian variants, damaged files, reports and radiotherapy objects). Only files
that are already on disk are used, so the test needs no network.

For every file the pipeline must either refuse it with a reason or keep nothing but de-identified derivatives: no
Appendix C attribute, no date, no private tag, and none of the identity strings that the original carried."""

import io
import warnings
from pathlib import Path

import pydicom
import pytest
from pydicom import dcmread

from healstation.ingest import ocr
from healstation.ingest.dicom import deid, process, series
from healstation.settings import Settings

CORPUS = sorted(p for p in (Path(pydicom.__file__).parent / "data" / "test_files").glob("*.dcm"))
SECRET = b"c" * 32
IDENTITY = (
    "PatientName",
    "PatientID",
    "PatientBirthDate",
    "PatientAddress",
    "OtherPatientIDs",
    "InstitutionName",
    "InstitutionAddress",
    "ReferringPhysicianName",
    "PerformingPhysicianName",
    "OperatorsName",
    "AccessionNumber",
    "StudyID",
    "StationName",
)
NO_IDENTITY_WORDS = {"", "None", "ANON", "ANONYMOUS", "NA", "N/A", "UNKNOWN"}


@pytest.fixture(scope="module")
def settings(tmp_path_factory):
    return Settings(data_dir=tmp_path_factory.mktemp("d") / "data", kek_use_keyring=False, kek_auto_create=False)


def identity_strings(path: Path) -> set[str]:
    """What the original says about the patient and the place: any of it surviving would be a leak."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            ds = dcmread(path, force=True)
        except Exception:
            return set()
    found = set()
    for keyword in IDENTITY:
        for part in str(ds.get(keyword, "")).replace("^", " ").split():
            if len(part) >= 4 and part.upper() not in NO_IDENTITY_WORDS:
                found.add(part)
    return found


def run(path: Path, settings):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return process.process(
            series.Upload(io.BytesIO(path.read_bytes()), False, settings), settings, SECRET, timeout=lambda: 120.0
        )


def test_the_corpus_is_there():
    assert len(CORPUS) >= 60, "pydicom's bundled test files are missing"


@pytest.fixture(scope="module")
def outcomes(settings):
    """``{name: Processed | reason code}`` for every file of the corpus."""
    done: dict[str, object] = {}
    for path in CORPUS:
        try:
            done[path.name] = run(path, settings)
        except (series.DicomRejected, deid.DeidFailed) as refused:
            done[path.name] = refused.code
    return done


def test_every_file_is_read_or_refused_with_a_reason_and_none_crashes(outcomes):
    assert len(outcomes) == len(CORPUS)  # a crash would have failed the fixture
    refused = {name: code for name, code in outcomes.items() if isinstance(code, str)}
    assert all(code.startswith(("DICOM_", "IMAGE_", "CORRUPT_")) for code in refused.values()), refused
    read = [name for name in outcomes if name not in refused]
    assert len(read) >= 20, f"only {len(read)} files were read; refused: {refused}"
    for expected in ("CT_small.dcm", "MR_small.dcm", "JPEG2000.dcm", "MR_small_RLE.dcm"):
        assert expected in read, f"{expected}: {refused.get(expected)}"


def test_reports_and_radiotherapy_objects_are_refused_not_kept(outcomes):
    for name in ("reportsi.dcm", "rtdose.dcm", "rtplan.dcm"):
        assert outcomes.get(name) == "DICOM_UNSUPPORTED_SOP", (name, outcomes.get(name))
    # rtstruct.dcm is damaged in pydicom's own corpus: refused as corrupt, which is just as safe.
    assert outcomes.get("rtstruct.dcm") in {"DICOM_UNSUPPORTED_SOP", "CORRUPT_FILE"}


def test_nothing_identifying_survives_in_anything_that_is_kept(outcomes):
    checked = leaks = 0
    for path in CORPUS:
        result = outcomes[path.name]
        if isinstance(result, str):
            continue
        secrets = identity_strings(path)
        for group in result.series:
            for image in group.images:
                checked += 1
                assert deid.violations(image.dicom) == [], (path.name, deid.violations(image.dicom))
                everything = image.dicom + repr(image.info).encode() + repr(result.summary()).encode()
                for text in secrets:
                    if text.encode() in everything:
                        leaks += 1
                        pytest.fail(f"{path.name}: {text!r} survived de-identification")
    assert checked >= 20 and leaks == 0


def test_the_kept_files_are_valid_dicom_without_dates_or_private_tags(outcomes):
    for path in CORPUS:
        result = outcomes[path.name]
        if isinstance(result, str):
            continue
        for group in result.series:
            for image in group.images:
                ds = dcmread(io.BytesIO(image.dicom))
                assert ds.PatientIdentityRemoved == "YES" and ds.get("PatientName", "") in ("", None)
                assert not [e for e in ds if e.tag.is_private], path.name


def test_the_key_images_stay_within_the_budget(outcomes, settings):
    for name, result in outcomes.items():
        if isinstance(result, str):
            continue
        for group in result.series:
            assert len(group.images) <= settings.max_key_slices, name
            for image in group.images:
                assert len(image.png) < 8 * 1024 * 1024, name


@pytest.mark.skipif(not ocr.available(), reason="tesseract is not installed")
def test_pictures_without_a_declaration_are_still_checked_for_text_where_it_is_likely(outcomes):
    """Ultrasound and secondary captures are the usual carriers of burned-in text: each is either cleaned or flagged,
    never passed on silently."""
    for name, result in outcomes.items():
        if isinstance(result, str):
            continue
        for group in result.series:
            if group.images and group.images[0].info["modality"] in {"US", "OT", "SC"}:
                for image in group.images:
                    assert isinstance(image.info["may_contain_identifying_text"], bool), name
