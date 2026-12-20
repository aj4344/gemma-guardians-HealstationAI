"""Build a facility list from a registry extract (CASE-06).

    python scripts/import_facilities.py extract.csv --output facilities.json \\
        --name "ABDM Health Facility Registry, Maharashtra" --source "https://..." --licence "..." --as-of 2026-11-30

Reads a CSV (or a JSON list of objects) that the operator downloaded from a public registry such as the ABDM Health
Facility Registry or data.gov.in. The importer never invents anything:

* a capability column that is missing, blank or not understood becomes ``null`` (unknown), not "no" and not "yes";
* a row without a name, or with coordinates that are missing or outside India, is skipped and counted;
* nothing about a person is read, because the list has nowhere to put it;
* ``--verified`` says the operator checked the extract against its source; without it the list is marked unverified.

The result is validated by the same loader the server uses before it is written.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

from healstation.facilities.dataset import (
    CAPABILITIES,
    INDIA_BBOX,
    SCHEMA_VERSION,
    FacilityDataError,
    parse,
)
from healstation.facilities.search import department_for

MAX_ROWS = 200_000

#: Column names a registry might use, by the field they fill. The first one found wins; ``--map`` overrides.
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "id": ("id", "facility_id", "hfr_id", "registry_id", "facility_code"),
    "name": ("name", "facility_name", "hospital_name", "hospital", "facility"),
    "city": ("city", "town", "village", "locality", "location"),
    "state": ("state", "state_name"),
    "district": ("district", "district_name"),
    "address": ("address", "full_address", "street_address"),
    "latitude": ("latitude", "lat", "y"),
    "longitude": ("longitude", "lon", "lng", "long", "x"),
    "phone": ("phone", "telephone", "contact", "contact_number", "mobile"),
    "is_24x7": ("is_24x7", "open_24x7", "open_24_hours", "24x7", "twenty_four_seven"),
    "operator_type": ("operator_type", "ownership", "ownership_type", "owner", "management", "facility_ownership"),
    "emergency": ("emergency", "emergency_room", "has_emergency", "emergency_services", "casualty"),
    "icu": ("icu", "has_icu", "intensive_care"),
    "trauma": ("trauma", "trauma_centre", "trauma_center", "has_trauma"),
    "cardiac": ("cardiac", "cardiac_care", "has_cardiac", "cath_lab"),
    "stroke": ("stroke", "stroke_unit", "has_stroke"),
    "departments": ("departments", "specialties", "specialities", "services", "department"),
}
FIELDS = tuple(COLUMN_ALIASES)

_YES = {"yes", "y", "true", "t", "1", "available", "present", "24x7", "open"}
_NO = {"no", "n", "false", "f", "0", "not available", "absent", "none"}
_GOVERNMENT = {"government", "govt", "public", "state", "central", "municipal", "gov", "state government"}
_PRIVATE = {"private", "corporate", "for profit", "private limited"}
_CHARITABLE = {"charitable", "trust", "ngo", "mission", "non profit", "non-profit", "society"}
_SPLIT = re.compile(r"[;,|/]+")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


class ImportErrorReport(Exception):
    """The input cannot be imported at all; the message says why."""


def _normalise(header: str) -> str:
    return _NON_ALNUM.sub("_", header.strip().lower()).strip("_")


def resolve_columns(headers: Iterable[str], overrides: dict[str, str] | None = None) -> dict[str, str]:
    """Which input column fills which field: explicit ``--map`` choices first, then the usual registry names."""
    by_normal = {_normalise(h): h for h in headers if h}
    chosen: dict[str, str] = {}
    for field, column in (overrides or {}).items():
        if field not in COLUMN_ALIASES:
            raise ImportErrorReport(f"--map names an unknown field {field!r}; fields are {', '.join(FIELDS)}")
        actual = by_normal.get(_normalise(column))
        if actual is None:
            raise ImportErrorReport(f"--map {field}={column}: the input has no column {column!r}")
        chosen[field] = actual
    for field, aliases in COLUMN_ALIASES.items():
        if field in chosen:
            continue
        for alias in aliases:
            if alias in by_normal:
                chosen[field] = by_normal[alias]
                break
    return chosen


def tri_state(value: Any) -> tuple[bool | None, bool]:
    """``(value, understood)``: yes/no words give True/False; blank or unknown gives None."""
    if value is None:
        return None, True
    if isinstance(value, bool):
        return value, True
    text = str(value).strip().lower()
    if not text or text in {"unknown", "na", "n/a", "-", "?", "null", "nil"}:
        return None, True
    if text in _YES:
        return True, True
    if text in _NO:
        return False, True
    return None, False


def operator_type(value: Any) -> str | None:
    text = " ".join(str(value or "").strip().lower().split())
    if not text:
        return None
    if text in _GOVERNMENT:
        return "government"
    if text in _PRIVATE:
        return "private"
    if text in _CHARITABLE:
        return "charitable"
    return "other"


def departments(value: Any) -> tuple[list[str], int]:
    """Known departments in a free-text list, and how many entries were not recognised (and so dropped)."""
    if value is None:
        return [], 0
    parts = value if isinstance(value, list) else _SPLIT.split(str(value))
    found: list[str] = []
    unknown = 0
    for part in parts:
        text = str(part).strip()
        if not text:
            continue
        department = department_for(text)
        if department is None:
            unknown += 1
        elif department not in found:
            found.append(department)
    return found, unknown


def _number(value: Any) -> float | None:
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = " ".join(str(value).split())
    return text[:300] or None


def _stable_id(name: str, latitude: float, longitude: float) -> str:
    slug = _NON_ALNUM.sub("-", name.lower()).strip("-")[:40]
    digest = hashlib.sha256(f"{name.lower()}|{latitude:.4f}|{longitude:.4f}".encode()).hexdigest()[:8]
    return f"imp-{slug}-{digest}"


def convert(rows: Iterable[dict[str, Any]], columns: dict[str, str]) -> tuple[list[dict[str, Any]], Counter]:
    """Facilities built from input rows, and counts of everything that was skipped or not understood."""
    south, north, west, east = INDIA_BBOX
    report: Counter = Counter()
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def cell(row: dict[str, Any], field: str) -> Any:
        column = columns.get(field)
        return row.get(column) if column else None

    for row in rows:
        report["rows"] += 1
        if report["rows"] > MAX_ROWS:
            raise ImportErrorReport(f"more than {MAX_ROWS} rows: split the extract by state")
        name = _clean(cell(row, "name"))
        if name is None:
            report["skipped_no_name"] += 1
            continue
        latitude, longitude = _number(cell(row, "latitude")), _number(cell(row, "longitude"))
        if latitude is None or longitude is None:
            report["skipped_no_coordinates"] += 1
            continue
        if not (south <= latitude <= north and west <= longitude <= east):
            report["skipped_outside_india"] += 1
            continue

        facility: dict[str, Any] = {
            "id": _clean(cell(row, "id")) or _stable_id(name, latitude, longitude),
            "name": name,
            "latitude": latitude,
            "longitude": longitude,
        }
        if facility["id"] in seen:
            report["skipped_duplicate_id"] += 1
            continue
        seen.add(facility["id"])
        for field in ("city", "state", "district", "address", "phone"):
            facility[field] = _clean(cell(row, field))
        facility["operator_type"] = operator_type(cell(row, "operator_type"))
        for field in ("is_24x7", *CAPABILITIES):
            facility[field], understood = tri_state(cell(row, field))
            if not understood:
                report["capability_not_understood"] += 1
        facility["departments"], dropped = departments(cell(row, "departments"))
        report["department_not_recognised"] += dropped
        out.append(facility)
        report["imported"] += 1
    return out, report


def read_rows(path: Path) -> Iterator[dict[str, Any]]:
    suffix = path.suffix.lower()
    try:
        if suffix == ".json":
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                payload = payload.get("facilities", payload.get("data"))
            if not isinstance(payload, list):
                raise ImportErrorReport("a JSON input must be a list of objects")
            for item in payload:
                if isinstance(item, dict):
                    yield item
            return
        with path.open(newline="", encoding="utf-8-sig") as handle:
            yield from csv.DictReader(handle)
    except OSError as exc:
        raise ImportErrorReport(f"cannot read {path.name}: {exc.strerror or exc}") from None
    except (ValueError, csv.Error) as exc:
        raise ImportErrorReport(f"{path.name} is not valid {suffix.lstrip('.') or 'CSV'}: {exc}") from None


def _headers(path: Path) -> list[str]:
    if path.suffix.lower() == ".json":
        first = next(read_rows(path), {})
        return list(first)
    try:
        with path.open(newline="", encoding="utf-8-sig") as handle:
            return next(csv.reader(handle), [])
    except OSError as exc:
        raise ImportErrorReport(f"cannot read {path.name}: {exc.strerror or exc}") from None


def build(
    path: Path,
    *,
    name: str,
    version: str,
    source: str,
    licence: str,
    as_of: str,
    verified: bool,
    note: str = "",
    overrides: dict[str, str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(document, report)``: the validated list ready to write, and what the import did."""
    columns = resolve_columns(_headers(path), overrides)
    for required in ("name", "latitude", "longitude"):
        if required not in columns:
            raise ImportErrorReport(
                f"no column found for {required}; name it with --map {required}=<column> (columns: "
                f"{', '.join(_headers(path)) or 'none'})"
            )
    facilities, counts = convert(read_rows(path), columns)
    if not facilities:
        raise ImportErrorReport("no usable rows: nothing was written")
    document = {
        "meta": {
            "schema": SCHEMA_VERSION,
            "name": name,
            "version": version,
            "source": source,
            "licence": licence,
            "as_of": as_of,
            "verified": verified,
            "note": note
            or (
                "Imported from the source above. Capabilities the source did not state are unknown, not 'no'."
                " Phone the facility to confirm before sending a patient."
            ),
        },
        "facilities": facilities,
    }
    try:
        parse(document)
    except FacilityDataError as exc:
        raise ImportErrorReport(str(exc)) from None
    report = {
        "columns_used": {field: column for field, column in columns.items()},
        "fields_without_a_column": [field for field in FIELDS if field not in columns],
        **dict(counts),
    }
    return document, report


def write(document: dict[str, Any], output: Path) -> None:
    """Write atomically, so a crash never leaves a half-written list where the server would read it."""
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=output.parent, prefix=".facilities-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(document, handle, ensure_ascii=False, indent=1)
            handle.write("\n")
        os.replace(tmp, output)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a facility list from a registry extract (CSV or JSON).")
    parser.add_argument("input", type=Path, help="CSV or JSON file downloaded from a registry")
    parser.add_argument("--output", type=Path, required=True, help="where to write the facility list (JSON)")
    parser.add_argument("--name", required=True, help="a name for the list, e.g. 'ABDM Health Facility Registry, Goa'")
    parser.add_argument("--version", default=None, help="list version (default: the as-of date)")
    parser.add_argument("--source", required=True, help="where the extract came from (a URL or a document name)")
    parser.add_argument("--licence", required=True, help="the licence or terms the source is published under")
    parser.add_argument("--as-of", required=True, help="the date the source was current, YYYY-MM-DD")
    parser.add_argument(
        "--verified",
        action="store_true",
        help="state that you checked the extract against its source (leave off if you did not)",
    )
    parser.add_argument("--note", default="", help="a line shown with the list in the app")
    parser.add_argument("--map", action="append", default=[], metavar="FIELD=COLUMN", help="name a column explicitly")
    args = parser.parse_args(argv)

    try:
        date.fromisoformat(args.as_of)
    except ValueError:
        parser.error("--as-of must be a date such as 2026-11-30")
    overrides: dict[str, str] = {}
    for item in args.map:
        field, _, column = item.partition("=")
        if not field or not column:
            parser.error(f"--map expects FIELD=COLUMN, not {item!r}")
        overrides[field.strip()] = column.strip()

    try:
        document, report = build(
            args.input,
            name=args.name,
            version=args.version or args.as_of,
            source=args.source,
            licence=args.licence,
            as_of=args.as_of,
            verified=args.verified,
            note=args.note,
            overrides=overrides,
        )
        write(document, args.output)
    except ImportErrorReport as exc:
        sys.stderr.write(f"import failed: {exc}\n")
        return 1
    sys.stdout.write(json.dumps({"written": str(args.output), **report}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
