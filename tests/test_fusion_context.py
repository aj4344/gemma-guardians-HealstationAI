"""FUS-01 (the clinical context and its sources) and RES-08 (what the model is shown fits its window)."""

import pytest

import config
from healstation.fusion import context as fusion
from healstation.jobs import assessment
from healstation.triage import fast_path, model_client
from healstation.triage.prompts import GEMMA_SYSTEM_PROMPT, build_local_gemma_prompt
from tests.helpers import new_case, text_pdf, upload

LAB_LINES = [
    "Reported on: 18/03/2026",
    "Potassium 7.1 mmol/L 3.5 - 5.1",
    "Sodium 140 mmol/L 135 - 145",
    "Haemoglobin 9.5 g/dL 12 - 15.5",
]


def lab(key, value_text, unit, page=1, **extra):
    return {
        "key": key,
        "value": float(value_text),
        "value_text": value_text,
        "unit": unit,
        "page": page,
        "flag": None,
        "critical": False,
        **extra,
    }


def report(attachment_id, *results, on="2026-03-18"):
    return {"attachment_id": attachment_id, "report_date": on, "pages": 1, "results": list(results)}


def build(reports=(), **overrides):
    args = {
        "symptoms": "cough for two days",
        "symptom_sources": ["typed"],
        "vitals_text": "",
        "language": "en",
        "age": 40,
        "sex": "female",
        "fast_path": {"reasons": []},
        "reports": list(reports),
        "max_age_days": 30,
    }
    return fusion.build_context(**{**args, **overrides})


ABNORMAL = lab("potassium", "7.1", "mmol/L", critical=True, flag="high", ref_text="3.5 - 5.1")
LOW_HB = lab("haemoglobin", "9.5", "g/dL", flag="low", ref_text="12 - 15.5", page=2)
NORMAL_NA = lab("sodium", "140", "mmol/L", ref_text="135 - 145")


# ── FUS-01: every item says where it came from ───────────────────────────────────


def test_every_kind_of_input_carries_its_source():
    fast = fast_path.evaluate("crushing chest pain", "en", {"spo2": 80}, symptom_sources=["transcript"])
    context = build(
        [report("a1", ABNORMAL, LOW_HB, NORMAL_NA)],
        symptoms="crushing chest pain",
        symptom_sources=["typed", "transcript"],
        vitals_text="SpO2 80%",
        fast_path=fast,
    )
    by_kind = {kind: context.of(kind) for kind in fusion.PRIORITY}
    assert by_kind["symptoms"][0].sources == ["typed", "transcript"]
    assert by_kind["vitals"][0].sources == ["vitals"]
    assert {tuple(item.sources) for item in by_kind["safety"]} == {("transcript",), ("vitals",)}
    assert [item.sources for item in by_kind["labs_abnormal"]] == [["report:a1:p1"], ["report:a1:p2"]]
    assert by_kind["documents"][0].sources == ["report:a1"]
    assert by_kind["labs_normal"][0].sources == ["report:a1"]
    assert {"typed", "transcript", "vitals", "report:a1:p1", "report:a1:p2", "report:a1"} <= set(context.sources())


def test_sources_are_listed_once_in_first_seen_order():
    context = build([report("a1", ABNORMAL, LOW_HB)], symptom_sources=["transcript"])
    assert context.sources() == ["transcript", "report:a1:p1", "report:a1:p2", "report:a1"]


def test_critical_results_come_before_other_abnormal_ones_and_are_marked():
    context = build([report("a1", LOW_HB, ABNORMAL)])
    lines = [item.text for item in context.of("labs_abnormal")]
    assert lines[0].startswith("Potassium 7.1 mmol/L (CRITICAL, high, range 3.5 - 5.1)")
    assert lines[1].startswith("Haemoglobin 9.5 g/dL (low, range 12 - 15.5)")


def test_empty_inputs_add_nothing_and_symptoms_and_safety_are_required():
    context = build(vitals_text="  ", fast_path={"reasons": [{"text": "Possible heart attack", "sources": ["typed"]}]})
    assert context.of("vitals") == [] and context.of("documents") == []
    assert all(item.required for item in context.items)
    assert [item.kind for item in context.attachments()] == ["safety"]


# ── RES-08: the budget ───────────────────────────────────────────────────────────


def many_reports(count, results_each=12):
    results = [
        lab("haemoglobin", f"{9 + i / 10:.1f}", "g/dL", page=1 + i // 4, flag="low", ref_text="12 - 15.5")
        for i in range(results_each)
    ]
    return [report(f"r{n}", *results) for n in range(count)]


def test_everything_is_kept_when_it_fits():
    context = build([report("a1", ABNORMAL, LOW_HB, NORMAL_NA)])
    kept, dropped = fusion.fit(context, 10_000)
    assert dropped == [] and {item.kind for item in kept} == {"labs_abnormal", "documents", "labs_normal"}


def test_the_lowest_priority_goes_first_and_what_was_dropped_is_recorded():
    context = build([report("a1", ABNORMAL, LOW_HB, NORMAL_NA)])
    abnormal_tokens = sum(i.tokens for i in context.of("labs_abnormal"))
    kept, dropped = fusion.fit(context, abnormal_tokens)
    assert {item.kind for item in kept} == {"labs_abnormal"}
    assert [d["kind"] for d in dropped] == ["documents", "labs_normal"]
    assert dropped[0]["sources"] == ["report:a1"] and dropped[0]["estimated_tokens"] > 0


def test_a_small_low_priority_item_never_jumps_ahead_of_a_dropped_larger_one():
    context = build([report("a1", ABNORMAL, LOW_HB, NORMAL_NA)])
    items = sorted(context.attachments(), key=lambda i: fusion.PRIORITY[i.kind])
    first_two = items[0].tokens + items[1].tokens
    assert items[2].tokens > 1  # the third does not fit by a margin…
    kept, dropped = fusion.fit(context, first_two + items[2].tokens - 1)
    assert [i.kind for i in kept] == [i.kind for i in items[:2]]
    # …and the (smaller) fourth is dropped with it rather than slipped in behind
    assert [d["kind"] for d in dropped] == [i.kind for i in items[2:]]


def test_required_items_are_kept_even_over_budget():
    fast = fast_path.evaluate("crushing chest pain", "en")
    context = build([report("a1", ABNORMAL)], fast_path=fast)
    kept, dropped = fusion.fit(context, 0)
    assert {i.kind for i in kept} == {"safety"} and {d["kind"] for d in dropped} == {"labs_abnormal", "documents"}


def test_ten_reports_stay_within_the_budget_and_the_overflow_is_listed():
    context = build(many_reports(10))
    budget = 300
    kept, dropped = fusion.fit(context, budget)
    assert sum(i.tokens for i in kept) <= budget
    assert dropped, "ten reports cannot fit in 300 tokens"
    # strict order: nothing kept has a lower priority than something dropped
    worst_kept = max(fusion.PRIORITY[i.kind] for i in kept)
    assert all(fusion.PRIORITY[d["kind"]] >= worst_kept for d in dropped)
    rendered = fusion.render(kept)
    assert fusion.estimate_tokens(rendered) < budget * 1.5  # the "- [sources]" prefixes are the only addition


def test_the_estimate_is_high_for_devanagari_and_zero_for_nothing():
    assert fusion.estimate_tokens("") == 0
    assert fusion.estimate_tokens("छाती में दर्द") > fusion.estimate_tokens("chest pain here")


def test_render_cites_sources_and_is_none_when_empty():
    context = build([report("a1", ABNORMAL)])
    kept, _ = fusion.fit(context, 10_000)
    assert (
        fusion.render(kept).splitlines()[0] == "- [report:a1:p1] Potassium 7.1 mmol/L (CRITICAL, high, range 3.5 - 5.1)"
    )
    assert fusion.render([]) is None


# ── the prompt ───────────────────────────────────────────────────────────────────


def test_the_prompt_is_unchanged_without_documents_and_cites_them_with():
    plain = build_local_gemma_prompt("cough", "en")
    assert "report" not in plain.lower() and build_local_gemma_prompt("cough", "en", documents=None) == plain
    with_documents = build_local_gemma_prompt("cough", "en", documents="- [report:a1:p1] Potassium 7.1 mmol/L")
    assert "Potassium 7.1 mmol/L" in with_documents and with_documents.startswith(plain[:20])


def test_the_instructions_tell_the_model_what_critical_means_and_not_to_invent_values():
    assert "CRITICAL" in GEMMA_SYSTEM_PROMPT and "never invent" in GEMMA_SYSTEM_PROMPT.lower()


# ── through a real assessment job ────────────────────────────────────────────────


def _case_with_report(client, runtime, lines=LAB_LINES):
    case_id = new_case(client)
    response = upload(client, case_id, text_pdf(lines), filename="lab.pdf", content_type="application/pdf")
    runtime.queue.wait(response.json()["job_id"], timeout=60)
    return case_id, response.json()["attachment_id"]


@pytest.fixture(autouse=True)
def today(monkeypatch):
    """Pin 'today' where report dates are compared, so the fixtures do not age."""
    from datetime import date

    from healstation.labs import summary

    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 3, 20)

    monkeypatch.setattr(summary, "date", FixedDate)
    monkeypatch.setattr("healstation.labs.parser.date", FixedDate)


@pytest.fixture
def seen(monkeypatch):
    """Records what the (stubbed) model is given."""
    calls = []

    def model(text, language, **kwargs):
        calls.append({"text": text, **kwargs})
        return {
            "urgency": "medium",
            "reasons": ["r"],
            "actions": ["a"],
            "specialist": "general",
            "confidence": 0.9,
            "doctor_response": "ok",
        }

    monkeypatch.setattr(model_client, "run_local_gemma_triage", model)
    return calls


def _assess(client, runtime, case_id, text="mild cough"):
    body = client.post(f"/api/v2/cases/{case_id}/assess", json={"symptoms_confirmed": text}).json()
    return runtime.queue.result(runtime.queue.wait(body["job_id"], timeout=60))


def test_the_model_is_shown_the_reports_that_fit_with_their_sources(client, runtime, monkeypatch, seen):
    monkeypatch.setattr(assessment, "LOCAL_GEMMA_NUM_CTX", 8192)
    case_id, attachment_id = _case_with_report(client, runtime)
    result = _assess(client, runtime, case_id)
    documents = seen[0]["documents"]
    assert f"[report:{attachment_id}:p1] Potassium 7.1 mmol/L (CRITICAL" in documents
    assert result["context_truncated"] == [] and f"report:{attachment_id}:p1" in result["context"]["sources"]
    assert result["context"]["budget_tokens"] > 0


def test_a_case_without_reports_sends_the_model_nothing_extra(client, runtime, seen):
    result = _assess(client, runtime, new_case(client))
    assert seen[0]["documents"] is None
    assert result["context_truncated"] == [] and result["context"]["sources"] == ["typed"]


def test_with_the_default_window_the_overflow_is_recorded_not_silently_lost(client, runtime, monkeypatch, seen):
    """LOCAL_GEMMA_NUM_CTX defaults to 1024; the instructions alone use more than half of it."""
    monkeypatch.setattr(assessment, "LOCAL_GEMMA_NUM_CTX", 1024)
    case_id, attachment_id = _case_with_report(client, runtime)
    result = _assess(client, runtime, case_id)
    # the safety finding is required, so the model is always told of it; the report's own lines did not fit
    assert "— critical" in seen[0]["documents"] and "CRITICAL, high" not in seen[0]["documents"]
    assert {d["kind"] for d in result["context_truncated"]} >= {"labs_abnormal", "documents"}
    # the rules saw the whole report whatever the model was shown (INV-1)
    assert result["urgency"] == "high" and result["reasons"][0]["sources"] == [f"report:{attachment_id}:p1"]


def test_the_model_budget_leaves_room_for_the_instructions_and_the_answer(monkeypatch):
    monkeypatch.setattr(assessment, "LOCAL_GEMMA_NUM_CTX", 4096)
    monkeypatch.setattr(assessment, "LOCAL_GEMMA_NUM_PREDICT", 1400)
    payload = {"symptoms": "cough", "vitals": {}}
    budget = assessment._model_budget(payload, "")
    assert 0 < budget <= 4096 - 1400 - fusion.estimate_tokens(GEMMA_SYSTEM_PROMPT)
    monkeypatch.setattr(assessment, "LOCAL_GEMMA_NUM_CTX", 512)
    assert assessment._model_budget(payload, "") == 0


def test_the_stored_assessment_records_the_schema_and_prompt_versions(client, runtime, seen):
    from healstation.triage import schema
    from healstation.triage.prompts import PROMPT_VERSION

    versions = _assess(client, runtime, new_case(client))["versions"]
    assert versions["prompt"] == PROMPT_VERSION == "triage-v2"
    assert versions["output_schema"] == schema.SCHEMA_VERSION


def test_default_window_constant_is_what_the_docs_say():
    assert config.LOCAL_GEMMA_NUM_CTX >= 1024
