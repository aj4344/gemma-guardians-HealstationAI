"""The facility list, hospital routing and the specialty directory (CASE-06, CASE-07, CASE-09; INV-8)."""

from __future__ import annotations

import asyncio
import copy
import importlib.util
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import config
from emergency_triage import HospitalRoutingService, HospitalSearchRequest
from healstation.config_check import problems, warnings
from healstation.facilities import FacilityDataError, active_dataset, load, parse
from healstation.facilities import dataset as dataset_module
from healstation.facilities.dataset import CAPABILITIES, DEPARTMENTS, INDIA_BBOX, PACKAGED_PATH
from healstation.facilities.directory import find_by_department, find_in_city
from healstation.facilities.eta import estimate_minutes, label, speed_kmh
from healstation.facilities.search import department_for, haversine_km, nearby
from healstation.settings import Settings

ROOT = Path(__file__).resolve().parent.parent


def facility(**overrides):
    base = {
        "id": "t-1",
        "name": "Test District Hospital",
        "city": "Testville",
        "latitude": 19.0,
        "longitude": 73.0,
        "phone": "000-0000",
        "is_24x7": None,
        "operator_type": "government",
        "emergency": True,
        "icu": None,
        "trauma": None,
        "cardiac": None,
        "stroke": None,
        "departments": [],
    }
    base.update(overrides)
    return base


def document(*facilities, verified=False, as_of=None):
    return {
        "meta": {
            "schema": 1,
            "name": "Synthetic test list",
            "version": "t1",
            "source": "made up for the tests",
            "licence": "none",
            "as_of": as_of,
            "verified": verified,
            "note": "",
        },
        "facilities": list(facilities),
    }


def synthetic(*facilities, **kw):
    return parse(document(*facilities, **kw))


# ── The list shipped with the product ─────────────────────────────────────────


def test_shipped_list_loads_and_says_it_is_unchecked():
    data = load(PACKAGED_PATH)
    assert len(data.facilities) >= 30
    meta = data.meta
    assert meta.verified is False
    assert meta.as_of is None
    assert "not" in meta.source.lower() and "registry" in meta.source.lower()
    ids = [f.id for f in data.facilities]
    assert len(ids) == len(set(ids))


def test_shipped_list_names_no_person_and_holds_no_doctor_fields():
    text = PACKAGED_PATH.read_text(encoding="utf-8")
    raw = json.loads(text)
    for row in raw["facilities"]:
        assert not re.search(r"\b(dr|prof|mbbs|md|dm|frcp)\b\.?", row["name"], re.IGNORECASE), row["name"]
    for key in ("rating", "review", "fee", "qualification", "experience", "availability", "next_available"):
        assert key not in text.lower().replace('"note"', ""), key


def test_shipped_list_never_claims_a_capability_is_absent():
    # The prototype list only holds what its sources stated as present; "no" would be a claim nobody made.
    for row in json.loads(PACKAGED_PATH.read_text(encoding="utf-8"))["facilities"]:
        for key in (*CAPABILITIES, "is_24x7"):
            assert row[key] in (True, None), (row["id"], key)


def test_shipped_list_is_inside_india_and_uses_known_departments():
    south, north, west, east = INDIA_BBOX
    for f in load(PACKAGED_PATH).facilities:
        assert south <= f.latitude <= north and west <= f.longitude <= east
        assert set(f.departments) <= set(DEPARTMENTS)


def test_the_named_doctor_module_is_gone():
    assert importlib.util.find_spec("healstation.directory") is None
    assert not (ROOT / "healstation" / "directory").exists()


# ── Validation: a bad list is refused, with the reason ───────────────────────


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda d: d["facilities"][0].update(rating=4.8), "rating"),
        (lambda d: d["facilities"][0].update(doctor="Someone"), "doctor"),
        (lambda d: d["facilities"].append(copy.deepcopy(d["facilities"][0])), "appears twice"),
        (lambda d: d["facilities"][0].update(latitude=73.0, longitude=19.0), "outside India"),
        (lambda d: d["facilities"][0].update(latitude=0, longitude=0), "outside India"),
        (lambda d: d["facilities"][0].update(latitude="19.0"), "must be a number"),
        (lambda d: d["facilities"][0].update(latitude=float("nan")), "must be a number"),
        (lambda d: d["facilities"][0].update(emergency="yes"), "true, false or null"),
        (lambda d: d["facilities"][0].update(icu=1), "true, false or null"),
        (lambda d: d["facilities"][0].update(departments=["witchcraft"]), "unknown department"),
        (lambda d: d["facilities"][0].update(departments="cardiology"), "must be a list"),
        (lambda d: d["facilities"][0].update(operator_type="cult"), "operator_type"),
        (lambda d: d["facilities"][0].update(name=" "), "name is required"),
        (lambda d: d["facilities"][0].update(name="x" * 400), "longer than"),
        (lambda d: d["meta"].update(verified=True), "as_of is empty"),
        (lambda d: d["meta"].update(as_of="30/11/2026"), "as_of must be a date"),
        (lambda d: d["meta"].update(schema=2), "schema must be 1"),
        (lambda d: d["meta"].update(secret="x"), "fields the list does not allow"),
        (lambda d: d.update(extra=1), "unexpected top-level"),
        (lambda d: d.update(facilities={}), "must be a list"),
    ],
)
def test_a_bad_list_is_rejected(mutate, expected):
    doc = document(facility())
    mutate(doc)
    with pytest.raises(FacilityDataError, match=expected):
        parse(doc)


def test_a_list_that_is_not_an_object_is_rejected():
    with pytest.raises(FacilityDataError):
        parse([])


def test_every_problem_is_listed_not_just_the_first():
    doc = document(facility(latitude=0), facility(id="t-2", emergency="yes"))
    with pytest.raises(FacilityDataError) as exc:
        parse(doc)
    assert "outside India" in str(exc.value) and "true, false or null" in str(exc.value)


def test_unknown_stays_unknown():
    data = synthetic(facility(icu=None, trauma=False))
    f = data.facilities[0]
    assert f.icu is None and f.trauma is False and f.cardiac is None


def test_load_reports_unreadable_and_invalid_files_without_a_traceback(tmp_path):
    with pytest.raises(FacilityDataError, match="cannot read"):
        load(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(FacilityDataError, match="not valid JSON"):
        load(bad)


def test_the_active_list_is_re_read_when_the_file_changes(tmp_path):
    path = tmp_path / "list.json"
    path.write_text(json.dumps(document(facility(name="First Hospital"))), encoding="utf-8")
    assert active_dataset(path).facilities[0].name == "First Hospital"
    assert active_dataset(path) is active_dataset(path)
    path.write_text(json.dumps(document(facility(name="Second Hospital Renamed"))), encoding="utf-8")
    assert active_dataset(path).facilities[0].name == "Second Hospital Renamed"


def test_the_configured_file_is_used_and_empty_means_the_packaged_list(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "FACILITIES_FILE", "")
    assert dataset_module.configured_path() == PACKAGED_PATH
    path = tmp_path / "mine.json"
    path.write_text(json.dumps(document(facility(name="Configured Hospital"))), encoding="utf-8")
    monkeypatch.setattr(config, "FACILITIES_FILE", str(path))
    assert active_dataset().facilities[0].name == "Configured Hospital"


# ── Search ────────────────────────────────────────────────────────────────────


def test_haversine_matches_a_known_distance():
    # Mumbai to Pune is about 120 km in a straight line.
    assert 115 < haversine_km(19.0760, 72.8777, 18.5204, 73.8567) < 125
    assert haversine_km(19.0, 73.0, 19.0, 73.0) == 0


def test_nearby_is_sorted_and_respects_the_radius():
    data = synthetic(
        facility(id="far", name="Far", latitude=19.3, longitude=73.0),
        facility(id="near", name="Near", latitude=19.01, longitude=73.0),
        facility(id="out", name="Out", latitude=21.0, longitude=73.0),
    )
    hits = nearby(data, 19.0, 73.0, 50)
    assert [h.facility.id for h in hits] == ["near", "far"]
    assert all(h.distance_km <= 50 for h in hits)


def test_unknown_emergency_status_is_not_sent_a_patient():
    data = synthetic(
        facility(id="yes", emergency=True),
        facility(id="unknown", emergency=None),
        facility(id="no", emergency=False),
    )
    assert [h.facility.id for h in nearby(data, 19.0, 73.0, 5, emergency_only=True)] == ["yes"]


def test_department_search_needs_the_department_to_be_listed():
    data = synthetic(
        facility(id="a", departments=["cardiology"]),
        facility(id="b", departments=[]),
    )
    assert [h.facility.id for h in nearby(data, 19.0, 73.0, 5, department="cardiology")] == ["a"]
    assert nearby(data, 19.0, 73.0, 5, department="neurology") == []


@pytest.mark.parametrize(
    ("text", "department"),
    [
        ("cardiologist", "cardiology"),
        ("  Cardiologist ", "cardiology"),
        ("Gynaecologist", "gynecology"),
        ("orthopaedic", "orthopedics"),
        ("general", "general_medicine"),
        ("ENT", "ent"),
        ("paediatrician", "pediatrics"),
        ("witch doctor", None),
        ("", None),
        (None, None),
    ],
)
def test_specialty_words_map_to_departments(text, department):
    assert department_for(text) == department


def test_every_alias_points_at_a_known_department():
    from healstation.facilities.search import SPECIALTY_ALIASES

    assert set(SPECIALTY_ALIASES.values()) <= set(DEPARTMENTS)


def test_directory_entries_are_facilities_not_people():
    entries = asyncio.run(find_by_department("cardiologist", 18.5204, 73.8567))
    assert entries
    assert any("Ruby Hall" in e["name"] for e in entries)
    allowed = {
        "id", "name", "specialty", "department", "hospital", "clinic_name", "address", "city", "phone", "latitude",
        "longitude", "distance_km", "distance", "distance_text", "is_24x7", "operator_type", "emergency", "source",
        "data_type", "verified", "verification_note", "last_updated",
    }  # fmt: skip
    for entry in entries:
        assert set(entry) <= allowed
        assert entry["verified"] is False
        assert entry["data_type"] == "facility_listing"
        assert entry["last_updated"] is None
    assert [e["distance_km"] for e in entries] == sorted(e["distance_km"] for e in entries)


def test_directory_honours_radius_limit_and_unknown_specialty():
    here = (18.5204, 73.8567)
    assert asyncio.run(find_by_department("cardiologist", 18.6, 73.86, radius=1000)) == []  # metres
    assert asyncio.run(find_by_department("cardiologist", 18.6, 73.86, radius=50000))
    assert len(asyncio.run(find_by_department("cardiologist", *here, limit=1))) <= 1
    assert asyncio.run(find_by_department("witch doctor", *here)) == []
    assert asyncio.run(find_by_department("cardiologist", *here, limit=-5)) == []


def test_directory_claims_checked_only_when_the_list_is():
    f = facility(departments=["cardiology"])
    unchecked = asyncio.run(find_by_department("cardiology", 19.0, 73.0, dataset=synthetic(f)))
    checked = asyncio.run(
        find_by_department("cardiology", 19.0, 73.0, dataset=synthetic(f, verified=True, as_of="2026-11-30"))
    )
    assert unchecked[0]["verified"] is False and "not been checked" in unchecked[0]["verification_note"]
    assert checked[0]["verified"] is True and checked[0]["last_updated"] == "2026-11-30"


def test_city_search_uses_the_city_and_the_workers_position():
    in_pune = asyncio.run(find_in_city("Pune", "cardiologist"))
    assert in_pune and all(e["city_search"] and e["search_city"] == "Pune" for e in in_pune)
    assert in_pune[0]["city_coordinates"] == {"latitude": 18.5204, "longitude": 73.8567}
    # Measured from the worker when their position is given.
    far = asyncio.run(find_in_city("Pune", "cardiologist", user_latitude=19.076, user_longitude=72.8777))
    assert far[0]["distance_km"] > 100
    assert asyncio.run(find_in_city("Atlantis", "cardiologist")) == []
    assert asyncio.run(find_in_city("Pune", "witch doctor")) == []
    assert asyncio.run(find_in_city("  pune ", "cardiologist"))


# ── Hospital routing ──────────────────────────────────────────────────────────


def route(data, **kw):
    request = HospitalSearchRequest(latitude=19.0, longitude=73.0, radius_km=10, **kw)
    return asyncio.run(HospitalRoutingService(dataset=data).find_emergency_hospitals(request))


def test_routing_returns_only_hospitals_the_list_says_have_an_emergency_room():
    data = synthetic(
        facility(id="er", name="Has ER", emergency=True),
        facility(id="unknown", name="Unknown", emergency=None, latitude=19.001),
        facility(id="no", name="No ER", emergency=False, latitude=19.002),
    )
    assert [h.id for h in route(data)] == ["er"]


def test_routing_never_turns_unknown_into_yes():
    hospitals = route(synthetic(facility(icu=None, cardiac=None, stroke=None, trauma=False, is_24x7=None)))
    h = hospitals[0]
    assert h.has_emergency_room is True
    assert (h.has_icu, h.has_cardiac_care, h.has_stroke_unit, h.is_24x7) == (None, None, None, None)
    assert h.has_trauma_center is False


def test_routing_marks_unchecked_lists_unverified_and_gives_their_age():
    h = route(synthetic(facility()))[0]
    assert h.verified is False and h.data_as_of is None
    assert "Synthetic test list" in h.source
    checked = route(synthetic(facility(), verified=True, as_of="2026-11-30"))[0]
    assert checked.verified is True and checked.data_as_of == "2026-11-30"


def test_unchecked_list_earns_no_verified_bonus():
    unchecked = route(synthetic(facility(latitude=19.05)))[0]
    checked = route(synthetic(facility(latitude=19.05), verified=True, as_of="2026-11-30"))[0]
    assert checked.match_score == unchecked.match_score + 10


def test_travel_time_is_labelled_an_estimate():
    h = route(synthetic(facility(latitude=19.05)))[0]
    assert h.estimated_travel_minutes and h.estimated_travel_minutes % 5 == 0
    assert "estimate" in h.estimated_travel_time.lower()


def test_best_match_needs_the_unit_to_be_stated():
    data = synthetic(
        facility(id="a", name="Near unknown", latitude=19.001, cardiac=None),
        facility(id="b", name="Farther cardiac", latitude=19.05, cardiac=True),
    )
    service = HospitalRoutingService(dataset=data)
    hospitals = route(data, required_capabilities=["emergency_room", "cardiac_care"])
    assert service.get_best_match(hospitals, "cardiac").id == "b"
    # Nobody states a stroke unit: the best match overall, with nothing claimed.
    best = service.get_best_match(hospitals, "stroke")
    assert best.has_stroke_unit is None


def test_distance_limits_and_empty_areas():
    assert route(synthetic(facility(latitude=25.0))) == []
    request = HospitalSearchRequest(latitude=34.15, longitude=77.58, radius_km=10)
    assert asyncio.run(HospitalRoutingService().find_emergency_hospitals(request)) == []


# ── Travel-time estimate (CASE-09) ────────────────────────────────────────────


def test_estimate_grows_with_distance_and_rounds_up():
    values = [estimate_minutes(d, 12) for d in (0, 1, 5, 10, 20, 50)]
    assert values == sorted(values)
    assert values[0] == 5  # never "0 minutes"
    assert all(v % 5 == 0 for v in values)
    # 10 km straight line -> 14 km by road at 30 km/h = 28 min -> 30.
    assert estimate_minutes(10, 12) == 30


def test_estimate_is_slower_at_rush_hour_than_at_night():
    assert estimate_minutes(20, 18) > estimate_minutes(20, 2)
    assert speed_kmh(18) < speed_kmh(2)


@pytest.mark.parametrize("bad", [(-1, 12), (float("nan"), 12), (5, 24), (5, -1)])
def test_estimate_refuses_nonsense(bad):
    with pytest.raises(ValueError):
        estimate_minutes(*bad)


def test_label_says_estimate():
    assert label(25) == "about 25 min (estimate)"


def test_the_product_never_dispatches_an_ambulance():
    from healstation.api.app import create_app

    paths = " ".join(create_app().openapi()["paths"]).lower()
    assert "dispatch" not in paths and "book" not in paths
    pattern = re.compile(r"ambulance.{0,40}dispatch|dispatch\w*.{0,40}ambulance|has been dispatched", re.IGNORECASE)
    sources = [*Path(ROOT, "healstation").rglob("*.py"), *Path(ROOT, "emergency_triage").rglob("*.py")]
    sources += [*Path(ROOT, "frontend", "src").rglob("*.js*")]
    offenders = [str(p) for p in sources if pattern.search(p.read_text(encoding="utf-8", errors="ignore"))]
    assert offenders == []


# ── Configuration ─────────────────────────────────────────────────────────────


def test_a_configured_list_that_cannot_be_loaded_stops_the_server(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(document(facility(latitude=0))), encoding="utf-8")
    found = problems(Settings(facilities_file=str(bad)))
    assert any("FACILITIES_FILE cannot be used" in line and "outside India" in line for line in found)
    assert any("FACILITIES_FILE" in line for line in problems(Settings(facilities_file=str(tmp_path / "gone.json"))))


def test_a_good_configured_list_is_accepted(tmp_path):
    good = tmp_path / "good.json"
    good.write_text(json.dumps(document(facility())), encoding="utf-8")
    assert not any("FACILITIES_FILE" in line for line in problems(Settings(facilities_file=str(good))))
    assert not any("FACILITIES_FILE" in line for line in warnings(Settings(facilities_file=str(good))))


def test_running_on_the_prototype_list_is_warned_about():
    assert any("FACILITIES_FILE is not set" in line for line in warnings(Settings(facilities_file="")))


# ── The v1 endpoints keep their shape and say what the list is ────────────────


@pytest.fixture(scope="module")
def v1():
    from healstation.api.app import create_app

    return TestClient(create_app())


def test_emergency_hospitals_endpoint_reports_the_list_and_unknowns(v1):
    body = v1.post("/api/emergency-hospitals", json={"latitude": 19.076, "longitude": 72.8777, "radius_km": 10}).json()
    assert body["total_found"] >= 1
    assert body["dataset"]["verified"] is False and body["dataset"]["as_of"] is None
    for hospital in body["hospitals"]:
        assert hospital["verified"] is False
        assert hospital["has_emergency_room"] is True
        assert hospital["has_cardiac_care"] in (True, None)
        assert "estimate" in hospital["estimated_travel_time"]


def test_city_search_endpoint_lists_facilities_with_the_list_meta(v1):
    body = v1.post("/api/search-doctors-by-city", json={"city": "Pune", "specialty": "cardiologist"}).json()
    assert body["total_found"] >= 1
    assert body["city_coordinates"] == {"latitude": 18.5204, "longitude": 73.8567}
    assert body["search_params"]["dataset"]["name"]
    assert body["search_params"]["verified"] is False
    assert all(d["rating"] is None and d["verified"] is False for d in body["doctors"])
    assert (
        v1.post("/api/search-doctors-by-city", json={"city": "Atlantis", "specialty": "cardiologist"}).json()["doctors"]
        == []
    )
