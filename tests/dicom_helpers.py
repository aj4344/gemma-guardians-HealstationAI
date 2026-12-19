"""Synthetic DICOM scans for tests. Every file carries identifying data on purpose, so that de-identification
(IMGX-03) can be shown to remove it. Nothing here is a real patient."""

from __future__ import annotations

import io
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.sequence import Sequence
from pydicom.uid import (
    ExplicitVRLittleEndian,
    JPEG2000Lossless,
    generate_uid,
)

CT_SOP = "1.2.840.10008.5.1.4.1.1.2"
CR_SOP = "1.2.840.10008.5.1.4.1.1.1"
US_SOP = "1.2.840.10008.5.1.4.1.1.6.1"
SR_SOP = "1.2.840.10008.5.1.4.1.1.88.11"

# What the scanner would put in the headers. A de-identified output must contain none of it.
PHI = {
    "name": "SENTINELFAMILY^SENTINELGIVEN",
    "id": "MRN-SENTINEL-4711",
    "birth": "19700101",
    "institution": "SENTINEL GENERAL HOSPITAL",
    "physician": "DR^SENTINELDOC",
    "accession": "ACC-SENTINEL-99",
    "station": "SENTINELSTATION",
    "address": "12 SENTINEL ROAD",
    "serial": "SN-SENTINEL-1",
}
PHI_STRINGS = [
    "SENTINELFAMILY",
    "SENTINELGIVEN",
    "MRN-SENTINEL-4711",
    "19700101",
    "SENTINEL GENERAL",
    "SENTINELDOC",
    "ACC-SENTINEL-99",
    "SENTINELSTATION",
    "12 SENTINEL ROAD",
    "SN-SENTINEL-1",
    "20250102",
]


def _base(sop_class: str, modality: str, study_uid: str, series_uid: str, syntax=ExplicitVRLittleEndian) -> FileDataset:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = sop_class
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = syntax
    meta.ImplementationClassUID = generate_uid()
    ds = FileDataset(None, {}, file_meta=meta, preamble=b"\x00" * 128)
    ds.SOPClassUID = sop_class
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID = study_uid
    ds.SeriesInstanceUID = series_uid
    ds.Modality = modality
    ds.PatientName = PHI["name"]
    ds.PatientID = PHI["id"]
    ds.PatientBirthDate = PHI["birth"]
    ds.PatientSex = "M"
    ds.OtherPatientIDs = "OTHER-SENTINEL"
    ds.PatientAddress = PHI["address"]
    ds.InstitutionName = PHI["institution"]
    ds.ReferringPhysicianName = PHI["physician"]
    ds.PerformingPhysicianName = PHI["physician"]
    ds.OperatorsName = PHI["physician"]
    ds.AccessionNumber = PHI["accession"]
    ds.StationName = PHI["station"]
    ds.DeviceSerialNumber = PHI["serial"]
    ds.StudyID = "STUDYID-SENTINEL"
    ds.StudyDate = "20250102"
    ds.StudyTime = "101500"
    ds.SeriesDate = "20250102"
    ds.AcquisitionDate = "20250102"
    ds.ContentDate = "20250102"
    ds.SeriesDescription = "SENTINEL PROTOCOL NAME"
    ds.StudyDescription = "SENTINEL STUDY NAME"
    ds.add_new((0x0009, 0x0010), "LO", "SENTINEL PRIVATE CREATOR")  # a private tag
    ds.add_new((0x0009, 0x1001), "LO", "SENTINEL-PRIVATE-VALUE")
    item = Dataset()
    item.RequestedProcedureID = "REQ-SENTINEL"
    ds.add_new((0x0040, 0x0275), "SQ", Sequence([item]))
    return ds


def _pixels(ds: FileDataset, array: np.ndarray, *, signed: bool = False) -> None:
    ds.Rows, ds.Columns = array.shape[:2]
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated = 16
    ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 1 if signed else 0
    ds.PixelData = array.astype(np.int16 if signed else np.uint16).tobytes()


def ct_slice(
    index: int = 0,
    count: int = 1,
    *,
    size: int = 64,
    study_uid: str | None = None,
    series_uid: str | None = None,
    syntax=ExplicitVRLittleEndian,
    bright: int | None = None,
) -> bytes:
    """One axial CT slice: a disc of soft tissue (40 HU) in air (-1000 HU), with bone (1000 HU) in a ring.
    ``bright`` adds a lesion of that HU so one slice stands out."""
    study_uid = study_uid or "1.2.826.0.1.3680043.8.498.1"
    series_uid = series_uid or "1.2.826.0.1.3680043.8.498.2"
    ds = _base(CT_SOP, "CT", study_uid, series_uid, syntax)
    y, x = np.mgrid[:size, :size]
    radius = np.hypot(y - size / 2, x - size / 2)
    hu = np.full((size, size), -1000, dtype=np.int16)
    hu[radius < size * 0.42] = 40
    hu[(radius > size * 0.38) & (radius < size * 0.42)] = 1000
    if bright is not None:
        hu[(radius < size * 0.1)] = bright
    ds.RescaleIntercept = -1024
    ds.RescaleSlope = 1
    stored = (hu + 1024).astype(np.uint16)
    _pixels(ds, stored)
    ds.InstanceNumber = index + 1
    ds.SliceThickness = 5.0
    ds.PixelSpacing = [0.7, 0.7]
    ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
    ds.ImagePositionPatient = [-100.0, -100.0, float(index) * 5.0]
    ds.BodyPartExamined = "HEAD"
    ds.WindowCenter = 40
    ds.WindowWidth = 80
    ds.AcquisitionTime = f"10{index // 60:02d}{index % 60:02d}.000000"
    ds.BurnedInAnnotation = "NO"
    return write(ds, syntax)


def write(ds: FileDataset, syntax=ExplicitVRLittleEndian) -> bytes:
    buffer = io.BytesIO()
    ds.save_as(buffer, enforce_file_format=True)
    return buffer.getvalue()


def ct_series(count: int = 8, *, size: int = 64, bright_at: int | None = None) -> list[bytes]:
    study, series = generate_uid(), generate_uid()
    return [
        ct_slice(i, count, size=size, study_uid=study, series_uid=series, bright=300 if i == bright_at else None)
        for i in range(count)
    ]


def xray(
    *, text: str | None = None, burned_in: str | None = "YES", size: int = 256, monochrome1: bool = False
) -> bytes:
    """A chest-style radiograph; ``text`` is drawn into the pixels like an annotation burned in by the machine."""
    ds = _base(CR_SOP, "CR", generate_uid(), generate_uid())
    y, x = np.mgrid[:size, :size]
    image = (3000 + 800 * np.sin(x / 9.0) * np.cos(y / 11.0) + 20 * x / size).astype(np.float32)
    image = np.clip(image, 0, 4095)
    if text:
        canvas = Image.fromarray((image / 4095 * 255).astype(np.uint8))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle([0, 0, size, 40], fill=0)
        draw.text((6, 4), text, fill=255, font=ImageFont.load_default(size=26))
        image = np.asarray(canvas).astype(np.float32) / 255 * 4095
    ds.PhotometricInterpretation = "MONOCHROME1" if monochrome1 else "MONOCHROME2"
    ds.BodyPartExamined = "CHEST"
    if burned_in:
        ds.BurnedInAnnotation = burned_in
    _pixels(ds, image)
    if monochrome1:
        ds.PhotometricInterpretation = "MONOCHROME1"
    return write(ds)


def structured_report() -> bytes:
    """A DICOM file that is not an image (a structured report)."""
    ds = _base(SR_SOP, "SR", generate_uid(), generate_uid())
    return write(ds)


def jpeg2000_ct() -> bytes:
    """A CT slice stored with JPEG 2000 compression (needs the pylibjpeg handlers)."""
    from pydicom import dcmread

    ds = dcmread(io.BytesIO(ct_slice(0, 1)))
    ds.compress(JPEG2000Lossless)
    return write(ds)


def zip_of(files: dict[str, bytes], *, method=zipfile.ZIP_DEFLATED) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", method) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def series_zip(count: int = 8, **kwargs) -> bytes:
    return zip_of({f"IM{i:04d}.dcm": data for i, data in enumerate(ct_series(count, **kwargs))})
