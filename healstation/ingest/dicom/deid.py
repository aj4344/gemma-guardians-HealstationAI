"""De-identified DICOM output (IMGX-03, INV-7).

De-identification here is *reconstruction from an allowlist*, not deletion from the original: the sandboxed reader
passes on only validated technical numbers and short codes (see ``worker.py``), and the file written below is built
from nothing else. A tag that was never copied cannot survive, whatever private or vendor-specific attributes the
scanner put in the original. This is compatible with the DICOM PS3.15 Annex E Basic Application Level
Confidentiality Profile (identifying attributes removed or emptied, UIDs replaced, dates removed, private tags
dropped, burned-in annotations dealt with) and stricter in that unknown attributes are dropped rather than kept.

A self-check parses the finished file and refuses it (``DICOM_DEID_FAILED``) if any attribute from PRD Appendix C
carries a value, any date or time is present, or any private tag or sequence content remains.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import math
import re

import numpy as np
from pydicom import dcmread
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.sequence import Sequence
from pydicom.uid import UID, ExplicitVRLittleEndian, generate_uid
from pydicom.valuerep import format_number_as_ds

METHOD = "HealStation allowlist, PS3.15 Basic Profile"  # a Long String value: at most 64 characters
UID_RE = re.compile(r"^[0-9]+(\.[0-9]+)*$")
SC_SOP = "1.2.840.10008.5.1.4.1.1.7"

# PRD Appendix C: attributes that must not survive. Values are checked as empty; a tag is also absent unless it is a
# Type 2 attribute that readers expect to be present.
APPENDIX_C_TAGS = {
    (0x0010, 0x0010): "Patient's Name",
    (0x0010, 0x0020): "Patient ID",
    (0x0010, 0x0021): "Issuer of Patient ID",
    (0x0010, 0x0030): "Patient's Birth Date",
    (0x0010, 0x0032): "Patient's Birth Time",
    (0x0010, 0x1000): "Other Patient IDs",
    (0x0010, 0x1001): "Other Patient Names",
    (0x0010, 0x1040): "Patient's Address",
    (0x0010, 0x2154): "Patient's Telephone Numbers",
    (0x0010, 0x1060): "Patient's Mother's Birth Name",
    (0x0010, 0x1090): "Medical Record Locator",
    (0x0010, 0x2160): "Ethnic Group",
    (0x0010, 0x4000): "Patient Comments",
    (0x0008, 0x0050): "Accession Number",
    (0x0008, 0x0080): "Institution Name",
    (0x0008, 0x0081): "Institution Address",
    (0x0008, 0x0090): "Referring Physician's Name",
    (0x0008, 0x1010): "Station Name",
    (0x0008, 0x1040): "Institutional Department Name",
    (0x0008, 0x1050): "Performing Physician's Name",
    (0x0008, 0x1070): "Operators' Name",
    (0x0008, 0x1048): "Physician(s) of Record",
    (0x0020, 0x0010): "Study ID",
    (0x0018, 0x1000): "Device Serial Number",
    (0x0040, 0x0275): "Request Attributes Sequence",
    (0x0008, 0x103E): "Series Description",
    (0x0008, 0x1030): "Study Description",
    (0x0018, 0x1030): "Protocol Name",
}
DATE_TIME_VRS = {"DA", "TM", "DT"}


class DeidFailed(Exception):
    code = "DICOM_DEID_FAILED"


def new_uid(secret: bytes, kind: str, original: str | None) -> str:
    """A replacement UID that is the same wherever the same original appears in the same case (so slices of one
    series stay together, and a re-upload lines up) and cannot be reversed or linked outside it."""
    if not original or not UID_RE.match(original):
        return str(generate_uid(prefix="2.25."))
    digest = hmac.new(secret, f"{kind}:{original}".encode(), hashlib.sha256).hexdigest()
    return str(generate_uid(prefix="2.25.", entropy_srcs=[digest]))


def _ds(value: float) -> str:
    return format_number_as_ds(float(value))


def build(
    meta: dict,
    pixels: np.ndarray,
    *,
    kind: str,
    scale: float,
    offset: float,
    uids: dict[str, str],
    instance_number: int,
    pixels_masked: bool,
    burned_in_remaining: bool,
) -> bytes:
    """One de-identified single-frame DICOM file. ``pixels`` is uint16 (gray) or uint8 RGB."""
    sop = meta.get("sop_class") or SC_SOP
    file_meta = FileMetaDataset()
    file_meta.MediaStorageSOPClassUID = UID(sop)
    file_meta.MediaStorageSOPInstanceUID = UID(uids["instance"])
    file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    file_meta.ImplementationClassUID = UID("2.25.221958395143339207311183339287379470403")
    ds = FileDataset(None, {}, file_meta=file_meta, preamble=b"\x00" * 128)

    ds.SOPClassUID = UID(sop)
    ds.SOPInstanceUID = UID(uids["instance"])
    ds.StudyInstanceUID = UID(uids["study"])
    ds.SeriesInstanceUID = UID(uids["series"])
    if uids.get("frame_of_reference"):
        ds.FrameOfReferenceUID = UID(uids["frame_of_reference"])
    ds.Modality = meta["modality"]
    if meta.get("body_part"):
        ds.BodyPartExamined = meta["body_part"]

    # Attributes readers expect to find, present and empty.
    for keyword in (
        "PatientName",
        "PatientID",
        "PatientBirthDate",
        "PatientSex",
        "StudyDate",
        "StudyTime",
        "AccessionNumber",
        "ReferringPhysicianName",
        "StudyID",
    ):
        setattr(ds, keyword, "")
    ds.PatientIdentityRemoved = "YES"
    ds.DeidentificationMethod = METHOD
    codes = [("113100", "Basic Application Confidentiality Profile")]
    if pixels_masked:
        codes.append(("113101", "Clean Pixel Data Option"))
    items = []
    for value, meaning in codes:
        item = Dataset()
        item.CodeValue, item.CodingSchemeDesignator, item.CodeMeaning = value, "DCM", meaning
        items.append(item)
    ds.DeidentificationMethodCodeSequence = Sequence(items)

    ds.InstanceNumber = int(instance_number)
    ds.SeriesNumber = 1
    ds.BurnedInAnnotation = "YES" if burned_in_remaining else "NO"
    for keyword, key in (("SliceThickness", "slice_thickness"), ("SpacingBetweenSlices", "spacing_between_slices")):
        if meta.get(key) is not None:
            setattr(ds, keyword, _ds(meta[key]))
    if meta.get("pixel_spacing"):
        ds.PixelSpacing = [_ds(v) for v in meta["pixel_spacing"]]
    if meta.get("orientation"):
        ds.ImageOrientationPatient = [_ds(v) for v in meta["orientation"]]
    if meta.get("position"):
        ds.ImagePositionPatient = [_ds(v) for v in meta["position"]]

    ds.Rows, ds.Columns = int(pixels.shape[0]), int(pixels.shape[1])
    if kind == "gray":
        ds.SamplesPerPixel = 1
        ds.PhotometricInterpretation = "MONOCHROME2"
        ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 16, 15, 0
        ds.RescaleIntercept = _ds(offset)
        ds.RescaleSlope = _ds(scale)
        if meta.get("window_center") is not None and meta.get("window_width"):
            ds.WindowCenter = _ds(meta["window_center"])
            ds.WindowWidth = _ds(meta["window_width"])
        ds.PixelData = np.ascontiguousarray(pixels, dtype="<u2").tobytes()
    else:
        ds.SamplesPerPixel = 3
        ds.PhotometricInterpretation = "RGB"
        ds.PlanarConfiguration = 0
        ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 8, 8, 7, 0
        ds.PixelData = np.ascontiguousarray(pixels, dtype=np.uint8).tobytes()

    buffer = io.BytesIO()
    ds.save_as(buffer, enforce_file_format=True)
    data = buffer.getvalue()
    verify(data)
    return data


def violations(data: bytes) -> list[str]:
    """What is wrong with a supposedly de-identified file (empty when it is clean). Names attributes, never values."""
    ds = dcmread(io.BytesIO(data))
    found: list[str] = []

    def walk(dataset: Dataset, depth: int) -> None:
        for element in dataset:
            tag = (element.tag.group, element.tag.element)
            if element.tag.is_private:
                found.append(f"private tag {element.tag}")
            elif element.VR in DATE_TIME_VRS and element.value not in ("", None):
                found.append(f"date/time {element.tag}")
            elif tag in APPENDIX_C_TAGS and element.VR != "SQ" and element.value not in ("", None, []):
                found.append(f"{APPENDIX_C_TAGS[tag]} {element.tag}")
            elif tag in APPENDIX_C_TAGS and element.VR == "SQ" and len(element.value):
                found.append(f"{APPENDIX_C_TAGS[tag]} {element.tag}")
            if element.VR == "SQ" and depth < 4:
                for item in element.value:
                    walk(item, depth + 1)

    walk(ds, 0)
    if str(ds.get("PatientIdentityRemoved", "")) != "YES":
        found.append("PatientIdentityRemoved is not YES")
    return found


def verify(data: bytes) -> None:
    problems = violations(data)
    if problems:
        raise DeidFailed("; ".join(problems[:5]))


def clean_meta(raw: dict) -> dict:
    """Validate everything the child sent about one image. Anything unexpected rejects the scan: the child is the
    component that touched the hostile file, so its output is checked rather than trusted."""

    def number(value, low, high, *, allow_none=True):
        if value is None and allow_none:
            return None
        if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
            raise DeidFailed("number")
        if not low <= value <= high:
            raise DeidFailed("range")
        return float(value)

    def uid(value):
        if value is None:
            return None
        if not isinstance(value, str) or not UID_RE.match(value) or len(value) > 64:
            raise DeidFailed("uid")
        return value

    def numbers(value, count, low, high):
        if value is None:
            return None
        if not isinstance(value, list) or len(value) != count:
            raise DeidFailed("numbers")
        return [number(v, low, high, allow_none=False) for v in value]

    modality = raw.get("modality")
    if modality not in {"CT", "MR", "CR", "DX", "MG", "US", "XA", "RF", "NM", "PT", "OT", "SC", "ES", "XC", "OP", "IO"}:
        raise DeidFailed("modality")
    body = raw.get("body_part")
    if body is not None and not (isinstance(body, str) and re.fullmatch(r"[A-Z]{2,16}", body)):
        raise DeidFailed("body part")
    burned = raw.get("burned_in")
    if burned not in (None, "YES", "NO"):
        raise DeidFailed("burned in")
    return {
        "modality": modality,
        "body_part": body,
        "sop_class": uid(raw.get("sop_class")),
        "transfer_syntax": uid(raw.get("transfer_syntax")),
        "study_uid": uid(raw.get("study_uid")),
        "series_uid": uid(raw.get("series_uid")),
        "instance_uid": uid(raw.get("instance_uid")),
        "frame_of_reference_uid": uid(raw.get("frame_of_reference_uid")),
        "instance_number": number(raw.get("instance_number"), -1e9, 1e9),
        "slice_thickness": number(raw.get("slice_thickness"), 0.001, 1000),
        "spacing_between_slices": number(raw.get("spacing_between_slices"), 0.001, 1000),
        "pixel_spacing": numbers(raw.get("pixel_spacing"), 2, 0.001, 1000),
        "orientation": numbers(raw.get("orientation"), 6, -1.01, 1.01),
        "position": numbers(raw.get("position"), 3, -1e5, 1e5),
        "window_center": number(raw.get("window_center"), -1e7, 1e7),
        "window_width": number(raw.get("window_width"), 0, 1e7),
        "acquisition_s": number(raw.get("acquisition_s"), 0, 86401),
        "burned_in": burned,
        "rows": int(number(raw.get("rows"), 1, 100000, allow_none=False)),
        "cols": int(number(raw.get("cols"), 1, 100000, allow_none=False)),
        "photometric": raw.get("photometric") if raw.get("photometric") in _PHOTOMETRIC else _bad("photometric"),
    }


_PHOTOMETRIC = {"MONOCHROME1", "MONOCHROME2", "RGB", "YBR_FULL", "YBR_FULL_422", "YBR_ICT", "YBR_RCT"}


def _bad(what: str):
    raise DeidFailed(what)
