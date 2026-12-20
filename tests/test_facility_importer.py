"""scripts/import_facilities.py: a registry extract in, a validated facility list out (CASE-06)."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

from healstation.facilities import load
from healstation.facilities.importer import (
    ImportErrorReport,
    build,
    departments,
    main,
    operator_type,
    resolve_columns,
    tri_state,
)

ROOT = Path(__file__).resolve().parent.parent
META = {
    "name": "Synthetic extract",
    "version": "v1",
    "source": "made up for the tests",
    "licence": "none",
    "as_of": "2026-11-30",
    "verified": False,
}

HEADER = [
    "Facility ID",
    "Facility Name",
    "State",
    "District",
    "Lat",
    "Long",
    "Ownership",
    "Emergency",
    "ICU",
    "Specialties",
]


def write_csv(path: Path, rows: list[list[str]], header: list[str] | None = None) -> Path:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header or HEADER)
        writer.writerows(rows)
    return path


@pytest.fixture
def extract(tmp_path):
    return write_csv(
        tmp_path / "extract.csv",
        [
            [
                "HF1",
                "Alpha District Hospital",
                "Goa",
                "North Goa",
                "15.5",
                "73.8",
                "Govt",
                "Yes",
                "No",
                "Cardiology; Eye",
            ],
            ["HF2", "Beta Clinic", "Goa", "South Goa", "15.3", "74.0", "Private", "", "", "Skin, Bone"],
            ["HF3", "", "Goa", "North Goa", "15.5", "73.8", "Govt", "Yes", "", ""],  # no name
            ["HF4", "Gamma Centre", "Goa", "North Goa", "", "", "Govt", "Yes", "", ""],  # no coordinates
            ["HF5", "Delta Hospital", "Goa", "North Goa", "73.8", "15.5", "Govt", "Yes", "", ""],  # swapped
            ["HF1", "Alpha Again", "Goa", "North Goa", "15.5", "73.8", "Govt", "Yes", "", ""],  # duplicate id
            [
                "HF6",
                "Epsilon Hospital",
                "Goa",
                "North Goa",
                "15.6",
                "73.9",
                "Trust",
                "maybe",
                "Unknown",
                "Witchcraft, ENT",
            ],
        ],
    )


def built(path, **kw):
    return build(path, **{**META, **kw})


def test_a_registry_extract_becomes_a_valid_list(extract, tmp_path):
    document, report = built(extract)
    out = tmp_path / "facilities.json"
    out.write_text(json.dumps(document), encoding="utf-8")
    data = load(out)  # the loader the server uses accepts it
    assert [f.id for f in data.facilities] == ["HF1", "HF2", "HF6"]
    assert data.meta.name == "Synthetic extract" and data.meta.as_of == "2026-11-30"
    assert report["rows"] == 7 and report["imported"] == 3
    assert report["skipped_no_name"] == 1
    assert report["skipped_no_coordinates"] == 1
    assert report["skipped_outside_india"] == 1
    assert report["skipped_duplicate_id"] == 1


def test_only_what_the_source_states_is_claimed(extract):
    by_id = {f["id"]: f for f in built(extract)[0]["facilities"]}
    alpha, beta, epsilon = by_id["HF1"], by_id["HF2"], by_id["HF6"]
    assert alpha["emergency"] is True and alpha["icu"] is False  # stated yes and no
    assert beta["emergency"] is None and beta["icu"] is None  # blank: unknown, not "no"
    assert epsilon["emergency"] is None and epsilon["icu"] is None  # "maybe" and "Unknown"
    for field in ("trauma", "cardiac", "stroke", "is_24x7"):  # the extract has no such column
        assert all(f[field] is None for f in by_id.values())


def test_words_are_mapped_and_unknowns_are_dropped_and_counted(extract):
    document, report = built(extract)
    by_id = {f["id"]: f for f in document["facilities"]}
    assert by_id["HF1"]["departments"] == ["cardiology", "ophthalmology"]
    assert by_id["HF2"]["departments"] == ["dermatology", "orthopedics"]
    assert by_id["HF6"]["departments"] == ["ent"]
    assert report["department_not_recognised"] == 1
    assert report["capability_not_understood"] == 1  # "maybe"
    assert by_id["HF1"]["operator_type"] == "government"
    assert by_id["HF2"]["operator_type"] == "private"
    assert by_id["HF6"]["operator_type"] == "charitable"


def test_the_list_says_when_it_was_checked_only_if_the_operator_says_so(extract):
    assert built(extract)[0]["meta"]["verified"] is False
    assert built(extract, verified=True)[0]["meta"]["verified"] is True


def test_a_list_cannot_be_called_verified_without_a_date(extract):
    with pytest.raises(ImportErrorReport, match="as_of"):
        built(extract, verified=True, as_of="")


def test_nothing_about_a_person_is_read(tmp_path):
    path = write_csv(
        tmp_path / "x.csv",
        [
            [
                "HF1",
                "Alpha Hospital",
                "Goa",
                "North Goa",
                "15.5",
                "73.8",
                "Govt",
                "Yes",
                "",
                "",
                "Dr Someone",
                "4.9",
                "500",
            ]
        ],
        header=[*HEADER, "Doctor Name", "Rating", "Fee"],
    )
    text = json.dumps(built(path)[0])
    assert "Someone" not in text and "4.9" not in text and "500" not in text
    assert "Doctor Name" not in built(path)[1]["columns_used"].values()


def test_an_id_is_made_when_the_source_has_none_and_is_stable(tmp_path):
    header = ["Name", "Latitude", "Longitude"]
    path = write_csv(tmp_path / "x.csv", [["Alpha Hospital", "15.5", "73.8"]], header=header)
    first = built(path)[0]["facilities"][0]["id"]
    assert first.startswith("imp-alpha-hospital-")
    assert built(path)[0]["facilities"][0]["id"] == first


def test_columns_can_be_named_explicitly(tmp_path):
    path = write_csv(
        tmp_path / "x.csv",
        [["Alpha", "15.5", "73.8", "Yes"]],
        header=["Place", "Northing", "Easting", "Casualty open"],
    )
    document, _ = built(path, overrides={"name": "Place", "latitude": "Northing", "longitude": "Easting"})
    facility = document["facilities"][0]
    assert facility["name"] == "Alpha" and facility["latitude"] == 15.5
    assert facility["emergency"] is None  # "Casualty open" is not a known name for it, so it is not guessed


def test_missing_required_columns_are_reported_with_the_columns_found(tmp_path):
    path = write_csv(tmp_path / "x.csv", [["a", "b"]], header=["Alpha", "Beta"])
    with pytest.raises(ImportErrorReport, match="no column found for name.*Alpha, Beta"):
        built(path)
    with pytest.raises(ImportErrorReport, match="--map name=Nope"):
        built(path, overrides={"name": "Nope"})
    with pytest.raises(ImportErrorReport, match="unknown field"):
        built(path, overrides={"rating": "Alpha"})


def test_an_extract_with_no_usable_rows_writes_nothing(tmp_path):
    path = write_csv(tmp_path / "x.csv", [["", "", "", "", "", "", "", "", "", ""]])
    with pytest.raises(ImportErrorReport, match="no usable rows"):
        built(path)


def test_json_input_is_accepted(tmp_path):
    path = tmp_path / "x.json"
    path.write_text(
        json.dumps({"facilities": [{"name": "Alpha", "latitude": 15.5, "longitude": 73.8, "emergency": True}]}),
        encoding="utf-8",
    )
    assert built(path)[0]["facilities"][0]["emergency"] is True
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ImportErrorReport):
        built(path)


def test_unreadable_input_is_a_clear_error(tmp_path):
    with pytest.raises(ImportErrorReport, match="cannot read"):
        built(tmp_path / "missing.csv")


@pytest.mark.parametrize(
    ("value", "expected"),
    [("Yes", (True, True)), (" y ", (True, True)), ("TRUE", (True, True)), ("1", (True, True)), ("No", (False, True)),
     ("0", (False, True)), ("", (None, True)), (None, (None, True)), ("N/A", (None, True)), ("unknown", (None, True)),
     ("maybe", (None, False)), (True, (True, True)), (False, (False, True))],
)  # fmt: skip
def test_tri_state_words(value, expected):
    assert tri_state(value) == expected


def test_operator_words():
    assert operator_type("Government") == "government"
    assert operator_type("PRIVATE") == "private"
    assert operator_type("NGO") == "charitable"
    assert operator_type("Railways") == "other"
    assert operator_type("") is None and operator_type(None) is None


def test_department_lists_split_on_common_separators():
    assert departments("Cardiology|Eye/ENT, Skin;Bone") == (
        ["cardiology", "ophthalmology", "ent", "dermatology", "orthopedics"],
        0,
    )
    assert departments(["Heart", "Magic"]) == (["cardiology"], 1)
    assert departments(None) == ([], 0) and departments("") == ([], 0)


def test_column_aliases_are_matched_ignoring_case_and_punctuation():
    columns = resolve_columns(["HFR_ID", "Facility-Name", "LATITUDE", "Lng"])
    assert columns == {"id": "HFR_ID", "name": "Facility-Name", "latitude": "LATITUDE", "longitude": "Lng"}


# ── The command line ──────────────────────────────────────────────────────────

ARGS = ["--name", "Synthetic", "--source", "made up", "--licence", "none", "--as-of", "2026-11-30"]


def test_the_command_writes_a_list_the_server_accepts(extract, tmp_path, capsys):
    out = tmp_path / "out" / "facilities.json"
    assert main([str(extract), "--output", str(out), *ARGS]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["imported"] == 3 and report["written"] == str(out)
    assert load(out).meta.version == "2026-11-30"  # defaults to the as-of date
    assert not list(out.parent.glob(".facilities-*"))  # no temporary file left behind


def test_a_failed_import_writes_nothing_and_exits_non_zero(tmp_path, capsys):
    path = write_csv(tmp_path / "x.csv", [["a", "b"]], header=["Alpha", "Beta"])
    out = tmp_path / "facilities.json"
    assert main([str(path), "--output", str(out), *ARGS]) == 1
    assert not out.exists()
    assert "import failed" in capsys.readouterr().err


def test_a_bad_date_is_a_usage_error(extract, tmp_path):
    with pytest.raises(SystemExit) as exc:
        main(
            [
                str(extract),
                "--output",
                str(tmp_path / "o.json"),
                "--name",
                "n",
                "--source",
                "s",
                "--licence",
                "l",
                "--as-of",
                "yesterday",
            ]
        )
    assert exc.value.code == 2


def test_the_script_runs_from_the_command_line(extract, tmp_path):
    out = tmp_path / "facilities.json"
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "import_facilities.py"), str(extract), "--output", str(out), *ARGS],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert load(out).facilities
