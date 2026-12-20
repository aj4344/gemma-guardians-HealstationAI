"""CASE-05: first aid while waiting is fixed, versioned, offline text in three languages — labelled a draft until a
clinician is named, suggested only after a HIGH result, and only for the types the safety rules recognised."""

import re

import pytest

from healstation.firstaid import content
from healstation.triage import fast_path, guardrails, toxin
from tests.helpers import new_case, record_consent

DEVANAGARI = re.compile(r"[\u0900-\u097F]")
DOSE = re.compile(r"\b\d+(\.\d+)?\s*(mg|mcg|µg|ml|iu|units?)\b|मि\.?\s?ग्रा|मिलीग्राम|मि\.?\s?ली", re.IGNORECASE)
LANGUAGES = ("en", "hi", "mr")


def _all(language):
    return content.all_guides(language)


# ── the content ──────────────────────────────────────────────────────────────────────────────────


def test_every_emergency_type_the_prd_names_has_a_guide():
    assert set(content.PRD_TYPES) <= set(content.guide_ids())
    assert len(content.PRD_TYPES) == 11


@pytest.mark.parametrize("language", LANGUAGES)
def test_each_guide_is_complete_in_each_language(language):
    for guide in _all(language):
        assert guide["title"].strip(), guide["id"]
        assert len(guide["steps"]) >= 3, guide["id"]
        assert len(guide["avoid"]) >= 1, guide["id"]
        assert all(isinstance(line, str) and line.strip() for line in guide["steps"] + guide["avoid"]), guide["id"]


@pytest.mark.parametrize("language", ["hi", "mr"])
def test_hindi_and_marathi_are_real_translations_not_copies_of_english(language):
    english = {g["id"]: g for g in _all("en")}
    for guide in _all(language):
        assert guide["steps"] != english[guide["id"]]["steps"], guide["id"]
        assert DEVANAGARI.search(" ".join(guide["steps"] + guide["avoid"] + [guide["title"]])), guide["id"]
        # Hindi and Marathi must not be the same text either (a copy-paste between the two would pass the test above).
    hindi = {g["id"]: g for g in _all("hi")}
    marathi = {g["id"]: g for g in _all("mr")}
    assert sum(hindi[i]["steps"] == marathi[i]["steps"] for i in hindi) == 0


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_guide_sends_the_helper_to_the_emergency_number(language):
    for guide in _all(language):
        assert "108" in " ".join(guide["steps"]), guide["id"]


def test_no_guide_prescribes_a_medicine_dose():
    for language in LANGUAGES:
        for guide in _all(language):
            text = " ".join(guide["steps"] + guide["avoid"])
            assert not DOSE.search(text), (guide["id"], language)


def test_the_folk_remedies_that_do_harm_are_ruled_out():
    by_id = {g["id"]: " ".join(g["avoid"]).lower() for g in _all("en")}
    assert "ice" in by_id["burns"] and "butter" in by_id["burns"] and "toothpaste" in by_id["burns"]
    assert "cut" in by_id["snakebite"] and "suck" in by_id["snakebite"]
    assert "vomit" in by_id["poisoning"]
    assert "mouth" in by_id["seizure"]


def test_the_text_is_marked_a_draft_until_a_reviewer_is_recorded():
    meta = content.meta()
    assert meta["status"] == "draft" and meta["reviewed_by"] is None and meta["reviewed_on"] is None
    assert meta["reviewed"] is False
    assert meta["version"]


def test_reviewed_needs_both_the_status_and_a_name(monkeypatch):
    base = dict(content.table())
    monkeypatch.setattr(content, "table", lambda: {**base, "status": "reviewed", "reviewed_by": None})
    assert content.meta()["reviewed"] is False
    monkeypatch.setattr(content, "table", lambda: {**base, "status": "draft", "reviewed_by": "Dr A"})
    assert content.meta()["reviewed"] is False
    monkeypatch.setattr(content, "table", lambda: {**base, "status": "reviewed", "reviewed_by": "Dr A"})
    assert content.meta()["reviewed"] is True


# ── choosing guides ──────────────────────────────────────────────────────────────────────────────


def test_every_category_the_safety_rules_can_name_has_a_guide_or_a_stated_reason_not_to():
    categories = set(guardrails.RED_FLAG_KEYWORDS) | set(toxin.TOXIN_FAST_LANE_KEYWORDS)
    unmapped = categories - set(content.CATEGORY_TO_GUIDE)
    assert unmapped == {"self_harm"}, "a new rule category needs a first-aid guide, or a reason it has none"
    assert set(content.CATEGORY_TO_GUIDE.values()) <= set(content.guide_ids())


def test_suggestions_follow_the_order_the_rules_matched_without_repeats_and_are_capped():
    assert content.suggest(["snakebite"]) == ["snakebite"]
    assert content.suggest(["ingestion", "exposure", "inhalation"]) == ["poisoning"]
    assert content.suggest(["stroke", "cardiac", "stroke"]) == ["stroke", "cardiac"]
    assert content.suggest(["cardiac", "stroke", "seizure", "snakebite"]) == ["cardiac", "stroke", "seizure"]
    assert content.suggest(["self_harm", "critical_vitals", "critical_labs", "image_assist", "nonsense"]) == []


def test_a_real_assessment_names_the_right_guide():
    rules = fast_path.evaluate("He was bitten by a snake on the leg", "en", {})
    assert content.categories_in({"fast_path": rules}) == ["snakebite"]
    assert content.suggestions_for({"urgency": "high", "fast_path": rules}) == ("high", ["snakebite"])
    poisoned = fast_path.evaluate("child swallowed pesticide from a bottle", "en", {})
    assert content.suggestions_for({"urgency": "high", "fast_path": poisoned})[1] == ["poisoning"]


def test_only_a_high_result_brings_first_aid():
    block = {"matched_categories": ["cardiac"]}
    record = {"fast_path": {"emergency_action_block": block}}
    assert content.suggestions_for({**record, "urgency": "medium"}) == ("medium", [])
    assert content.suggestions_for({**record, "urgency": None}) == (None, [])
    assert content.suggestions_for({**record, "urgency": "low"}) == ("low", [])
    assert content.suggestions_for({**record, "urgency": "high"}) == ("high", ["cardiac"])
    # The fast path alone is enough while the full result is still running (INV-1).
    assert content.suggestions_for({"urgency": None, "fast_path": {"urgency": "high", **record["fast_path"]}})[1]


def test_a_high_result_with_no_recognised_type_gets_no_made_up_guide():
    vitals_only = fast_path.evaluate("feels unwell", "en", {"spo2": 70})
    assert vitals_only["urgency"] == "high"
    assert content.suggestions_for({"urgency": "high", "fast_path": vitals_only}) == ("high", [])


# ── the API ──────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_library_is_static_and_says_whether_it_has_been_reviewed(client, language):
    reply = client.get("/api/v2/first-aid", params={"language": language})
    assert reply.status_code == 200
    body = reply.json()
    assert body["language"] == language and body["emergency_number"] == "108"
    assert body["status"] == "draft" and body["reviewed"] is False and body["reviewed_by"] is None
    assert [g["id"] for g in body["guides"]] == content.guide_ids()
    assert reply.headers["cache-control"] == "no-store"


def test_an_unknown_language_is_refused(client):
    assert client.get("/api/v2/first-aid", params={"language": "fr"}).status_code == 422


def test_a_case_with_no_assessment_has_no_suggestion_and_is_not_called_low(client, runtime):
    case = new_case(client)
    record_consent(client, case)
    reply = client.get(f"/api/v2/cases/{case}/first-aid")
    assert reply.status_code == 409 and reply.json()["error"]["code"] == "NO_ASSESSMENT"


def _store(runtime, case, text, *, vitals=None, complete=None):
    rules = fast_path.evaluate(text, "en", vitals or {})
    assessment_id = runtime.assessments.create(case, rules, "digest")
    if complete:
        runtime.assessments.complete(case, assessment_id, complete)
    return assessment_id


def test_the_case_route_suggests_for_the_latest_assessment(client, runtime):
    case = new_case(client)
    record_consent(client, case)
    first = _store(runtime, case, "crushing chest pain with sweating")
    body = client.get(f"/api/v2/cases/{case}/first-aid").json()
    assert body == {"assessment_id": first, "urgency": "high", "suggested": ["cardiac"]}
    second = _store(runtime, case, "bitten by a snake on the foot")
    body = client.get(f"/api/v2/cases/{case}/first-aid").json()
    assert body["assessment_id"] == second and body["suggested"] == ["snakebite"]


def test_the_case_route_says_nothing_after_a_quiet_assessment(client, runtime):
    case = new_case(client)
    record_consent(client, case)
    _store(runtime, case, "a mild itch on the arm since yesterday")
    body = client.get(f"/api/v2/cases/{case}/first-aid").json()
    assert body["urgency"] is None and body["suggested"] == []


def test_the_case_route_never_echoes_what_the_patient_said(client, runtime):
    case = new_case(client)
    record_consent(client, case)
    _store(runtime, case, "crushing chest pain after quarrelling with zebra-striped neighbour")
    text = client.get(f"/api/v2/cases/{case}/first-aid").text
    assert "zebra" not in text and "quarrel" not in text
