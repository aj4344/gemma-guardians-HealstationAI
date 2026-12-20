"""The facility list the product routes patients with (CASE-06, CASE-07).

One JSON file holds the facilities and a ``meta`` block that says where the list came from, how fresh it is and
whether anybody has checked it. The loader is strict on purpose:

* A capability (emergency room, ICU, ...) is ``true``, ``false`` or ``null``. ``null`` means *not known*, and the
  product never turns it into a "yes" (INV-8). Nothing here may be invented to fill a gap.
* A facility has no field for a person: no doctor name, rating, fee or qualification. A field the loader does not
  know is refused, so such data cannot slip in through an import.
* Coordinates must lie in India's bounding box, so a swapped latitude/longitude or a stray ``0,0`` is caught.

``verified`` is a property of the *dataset* (an operator attests that it was checked against a source); no
facility is ever shown as verified on its own.
"""

from __future__ import annotations

import json
import logging
import math
import threading
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1
PACKAGED_PATH = Path(__file__).resolve().parent / "data" / "facilities.json"

#: Latitude and longitude bounds of India including its islands (south, north, west, east), in degrees.
INDIA_BBOX = (6.0, 37.5, 68.0, 98.0)

CAPABILITIES = ("emergency", "icu", "trauma", "cardiac", "stroke")
DEPARTMENTS = (
    "cardiology",
    "dermatology",
    "endocrinology",
    "ent",
    "general_medicine",
    "gynecology",
    "nephrology",
    "neurology",
    "ophthalmology",
    "orthopedics",
    "pediatrics",
    "psychiatry",
    "pulmonology",
    "urology",
    "vascular_surgery",
)
OPERATOR_TYPES = ("government", "private", "charitable", "other")

_FACILITY_FIELDS = {
    "id",
    "name",
    "city",
    "state",
    "district",
    "address",
    "latitude",
    "longitude",
    "phone",
    "is_24x7",
    "operator_type",
    "departments",
    *CAPABILITIES,
}
_META_FIELDS = {"schema", "name", "version", "source", "licence", "as_of", "verified", "note"}
_MAX_TEXT = 300


class FacilityDataError(ValueError):
    """The facility file cannot be used; the message lists what is wrong and where."""


@dataclass(frozen=True)
class Facility:
    id: str
    name: str
    latitude: float
    longitude: float
    city: str | None = None
    state: str | None = None
    district: str | None = None
    address: str | None = None
    phone: str | None = None
    is_24x7: bool | None = None
    operator_type: str | None = None
    emergency: bool | None = None
    icu: bool | None = None
    trauma: bool | None = None
    cardiac: bool | None = None
    stroke: bool | None = None
    departments: tuple[str, ...] = ()


@dataclass(frozen=True)
class DatasetMeta:
    name: str
    version: str
    source: str
    licence: str
    as_of: str | None
    verified: bool
    note: str

    def public(self) -> dict[str, Any]:
        """What a client may be told about the list: where it came from and that it may be wrong."""
        return {
            "name": self.name,
            "version": self.version,
            "source": self.source,
            "licence": self.licence,
            "as_of": self.as_of,
            "verified": self.verified,
            "note": self.note,
        }


@dataclass(frozen=True)
class Dataset:
    meta: DatasetMeta
    facilities: tuple[Facility, ...]


# ── Validation ────────────────────────────────────────────────────────────────


def _text(value: Any, where: str, problems: list[str], *, required: bool = False) -> str | None:
    if value is None or value == "":
        if required:
            problems.append(f"{where} is required")
        return None
    if not isinstance(value, str):
        problems.append(f"{where} must be text")
        return None
    value = value.strip()
    if not value:
        if required:
            problems.append(f"{where} is required")
        return None
    if len(value) > _MAX_TEXT:
        problems.append(f"{where} is longer than {_MAX_TEXT} characters")
        return None
    return value


def _tri_state(value: Any, where: str, problems: list[str]) -> bool | None:
    if value is None or isinstance(value, bool):
        return value
    problems.append(f"{where} must be true, false or null (unknown), not {value!r}")
    return None


def _coordinate(value: Any, where: str, low: float, high: float, problems: list[str]) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        problems.append(f"{where} must be a number")
        return 0.0
    if not low <= value <= high:
        problems.append(f"{where} {value} is outside India ({low} to {high}); latitude and longitude swapped?")
        return 0.0
    return float(value)


def _facility(raw: Any, index: int, seen: set[str], problems: list[str]) -> Facility | None:
    label = f"facility #{index + 1}"
    if not isinstance(raw, dict):
        problems.append(f"{label} must be an object")
        return None
    unknown = sorted(set(raw) - _FACILITY_FIELDS)
    if unknown:
        # Not a place for ratings, fees or a doctor's name: a field this loader does not know is refused.
        problems.append(f"{label} has fields the list does not allow: {', '.join(unknown)}")
    before = len(problems)
    fid = _text(raw.get("id"), f"{label} id", problems, required=True)
    name = _text(raw.get("name"), f"{label} name", problems, required=True)
    if fid is not None:
        label = f"facility {fid!r}"
        if fid in seen:
            problems.append(f"{label} appears twice")
        seen.add(fid)
    south, north, west, east = INDIA_BBOX
    latitude = _coordinate(raw.get("latitude"), f"{label} latitude", south, north, problems)
    longitude = _coordinate(raw.get("longitude"), f"{label} longitude", west, east, problems)

    operator = _text(raw.get("operator_type"), f"{label} operator_type", problems)
    if operator is not None and operator not in OPERATOR_TYPES:
        problems.append(f"{label} operator_type must be one of {', '.join(OPERATOR_TYPES)}")
        operator = None

    departments: list[str] = []
    listed = raw.get("departments", [])
    if not isinstance(listed, list):
        problems.append(f"{label} departments must be a list")
    else:
        for department in listed:
            if department not in DEPARTMENTS:
                problems.append(f"{label} lists an unknown department {department!r}")
            elif department not in departments:
                departments.append(department)

    flags = {key: _tri_state(raw.get(key), f"{label} {key}", problems) for key in CAPABILITIES}
    if len(problems) > before or fid is None or name is None:
        return None
    return Facility(
        id=fid,
        name=name,
        latitude=latitude,
        longitude=longitude,
        city=_text(raw.get("city"), f"{label} city", problems),
        state=_text(raw.get("state"), f"{label} state", problems),
        district=_text(raw.get("district"), f"{label} district", problems),
        address=_text(raw.get("address"), f"{label} address", problems),
        phone=_text(raw.get("phone"), f"{label} phone", problems),
        is_24x7=_tri_state(raw.get("is_24x7"), f"{label} is_24x7", problems),
        operator_type=operator,
        departments=tuple(sorted(departments)),
        **flags,
    )


def _meta(raw: Any, problems: list[str]) -> DatasetMeta | None:
    if not isinstance(raw, dict):
        problems.append("meta must be an object")
        return None
    unknown = sorted(set(raw) - _META_FIELDS)
    if unknown:
        problems.append(f"meta has fields the list does not allow: {', '.join(unknown)}")
    if raw.get("schema") != SCHEMA_VERSION:
        problems.append(f"meta schema must be {SCHEMA_VERSION}, not {raw.get('schema')!r}")
    before = len(problems)
    name = _text(raw.get("name"), "meta name", problems, required=True)
    version = _text(raw.get("version"), "meta version", problems, required=True)
    source = _text(raw.get("source"), "meta source", problems, required=True)
    licence = _text(raw.get("licence"), "meta licence", problems, required=True)
    note = _text(raw.get("note"), "meta note", problems) or ""
    as_of = _text(raw.get("as_of"), "meta as_of", problems)
    if as_of is not None:
        try:
            date.fromisoformat(as_of)
        except ValueError:
            problems.append("meta as_of must be a date such as 2026-11-30")
    verified = raw.get("verified", False)
    if not isinstance(verified, bool):
        problems.append("meta verified must be true or false")
    elif verified and as_of is None:
        problems.append("meta verified is true but as_of is empty: say when it was checked")
    if len(problems) > before or None in (name, version, source, licence):
        return None
    return DatasetMeta(
        name=name or "",
        version=version or "",
        source=source or "",
        licence=licence or "",
        as_of=as_of,
        verified=bool(verified),
        note=note,
    )


def parse(payload: Any) -> Dataset:
    """Validate an already-parsed document. Raises :class:`FacilityDataError` listing every problem found."""
    problems: list[str] = []
    if not isinstance(payload, dict):
        raise FacilityDataError("the facility list must be a JSON object with 'meta' and 'facilities'")
    extra = sorted(set(payload) - {"meta", "facilities"})
    if extra:
        problems.append(f"unexpected top-level keys: {', '.join(extra)}")
    meta = _meta(payload.get("meta"), problems)
    rows = payload.get("facilities")
    facilities: list[Facility] = []
    if not isinstance(rows, list):
        problems.append("facilities must be a list")
    else:
        seen: set[str] = set()
        for index, raw in enumerate(rows):
            facility = _facility(raw, index, seen, problems)
            if facility is not None:
                facilities.append(facility)
    if problems or meta is None:
        shown = problems[:20]
        more = f" (and {len(problems) - 20} more)" if len(problems) > 20 else ""
        raise FacilityDataError("facility list rejected: " + "; ".join(shown) + more)
    return Dataset(meta=meta, facilities=tuple(facilities))


def load(path: Path | str) -> Dataset:
    """Read and validate a facility file."""
    path = Path(path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise FacilityDataError(f"cannot read the facility list {path.name}: {exc.strerror or exc}") from None
    except ValueError as exc:
        raise FacilityDataError(f"the facility list {path.name} is not valid JSON: {exc}") from None
    return parse(payload)


# ── The list in use ───────────────────────────────────────────────────────────

_cache_lock = threading.Lock()
_cache: tuple[tuple[str, int, int], Dataset] | None = None


def configured_path() -> Path:
    """The operator's list (``FACILITIES_FILE``) when set, otherwise the one shipped with the product."""
    import config

    configured = str(getattr(config, "FACILITIES_FILE", "") or "").strip()
    return Path(configured).expanduser() if configured else PACKAGED_PATH


def active_dataset(path: Path | str | None = None) -> Dataset:
    """The list currently in use, re-read only when the file changes."""
    global _cache
    target = Path(path) if path is not None else configured_path()
    try:
        stat = target.stat()
    except OSError as exc:
        raise FacilityDataError(f"cannot read the facility list {target.name}: {exc.strerror or exc}") from None
    key = (str(target), stat.st_mtime_ns, stat.st_size)
    with _cache_lock:
        if _cache is not None and _cache[0] == key:
            return _cache[1]
    dataset = load(target)
    with _cache_lock:
        _cache = (key, dataset)
    return dataset
