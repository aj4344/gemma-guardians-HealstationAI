"""QA-01, QA-02, QA-03: the labelled vignettes, the metrics and the release gate.

The gate must be hard to pass by accident: too little data, unreviewed data or a run without the live model is
``NOT_EVALUABLE`` — never a quiet PASS. Reports carry case ids and labels, never what a patient said (INV-4).
"""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from healstation.evaluation import gate, metrics, report, runner, vignettes

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "eval" / "vignettes"


def row(**changes):
    base = {
        "id": "t-1",
        "language": "en",
        "symptoms": "fever and a mild cough for two days",
        "age": 30,
        "sex": "female",
        "vitals": None,
        "report_lines": None,
        "expected_urgency": "low",
        "red_flag": False,
        "category": "minor",
        "tags": [],
        "status": "unreviewed_seed",
        "reviewers": [],
    }
    return {**base, **changes}


def result(**changes):
    base = {
        "id": "r-1",
        "language": "en",
        "sex": "male",
        "age_band": "adult",
        "category": "cardiac",
        "red_flag": True,
        "expected": "high",
        "fast_path": "high",
        "assessment": "high",
        "final": "high",
        "source": "rules",
        "model_attempted": False,
        "model_responded": False,
        "fast_ms": 1.0,
        "total_ms": 2.0,
    }
    return {**base, **changes}


# ── vignette validation ──────────────────────────────────────────────────────────────────────────────


def test_a_good_row_is_valid():
    assert vignettes.validate(row()) == []


@pytest.mark.parametrize(
    "changes, fragment",
    [
        ({"id": ""}, "id"),
        ({"language": "fr"}, "language"),
        ({"symptoms": "  "}, "symptoms"),
        ({"age": 200}, "age"),
        ({"age": True}, "age"),
        ({"sex": "robot"}, "sex"),
        ({"vitals": {"mood": 3}}, "vitals"),
        ({"vitals": {"spo2": "low"}}, "vitals"),
        ({"report_lines": "Potassium 7.1"}, "report_lines"),
        ({"expected_urgency": "urgent"}, "expected_urgency"),
        ({"red_flag": "yes"}, "red_flag"),
        ({"red_flag": True, "expected_urgency": "medium"}, "red-flag case must expect high"),
        ({"category": ""}, "category"),
        ({"status": "approved"}, "status"),
        ({"status": "reviewed", "reviewers": ["dr-a"]}, "2 different reviewers"),
        ({"status": "reviewed", "reviewers": ["dr-a", "dr-a"]}, "2 different reviewers"),
    ],
)
def test_bad_rows_are_named(changes, fragment):
    problems = vignettes.validate(row(**changes))
    assert any(fragment in p for p in problems), problems


def test_two_different_reviewers_make_a_reviewed_row():
    assert vignettes.validate(row(status="reviewed", reviewers=["dr-a", "dr-b"])) == []


def test_load_reports_every_bad_row_without_echoing_symptoms(tmp_path):
    secret = "SENTINEL-SYMPTOM-TEXT"
    path = tmp_path / "x.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps(row(id="ok")),
                json.dumps(row(id="bad", symptoms=secret, language="xx")),
                "{not json " + secret,
                json.dumps(row(id="ok")),
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError) as error:
        vignettes.load(path)
    message = str(error.value)
    assert "x.jsonl:2" in message and "x.jsonl:3" in message and "duplicate id ok" in message
    assert secret not in message


def test_load_returns_a_digest_of_each_file(tmp_path):
    path = tmp_path / "x.jsonl"
    path.write_text(json.dumps(row()) + "\n", encoding="utf-8")
    rows, digests = vignettes.load(tmp_path)
    assert len(rows) == 1 and len(digests["x.jsonl"]) == 64


def test_an_empty_vignette_set_is_an_error(tmp_path):
    (tmp_path / "x.jsonl").write_text("\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no vignettes"):
        vignettes.load(tmp_path)


# ── the seed set ─────────────────────────────────────────────────────────────────────────────────────


def test_the_seed_set_is_valid_balanced_and_honestly_labelled_unreviewed():
    rows, _ = vignettes.load(SEED)
    per_language = {lang: sum(1 for r in rows if r["language"] == lang) for lang in ("en", "hi", "mr")}
    assert len(set(per_language.values())) == 1, per_language  # the same cases in every language
    # Only clinicians can review. Nothing here may claim it, or the gate would be passable by editing a file.
    assert all(r["status"] == "unreviewed_seed" and r["reviewers"] == [] for r in rows)
    assert len(rows) < gate.MIN_VIGNETTES  # so the gate cannot pass on the seed set alone


def test_the_seed_set_covers_the_categories_the_rules_know():
    rows, _ = vignettes.load(SEED)
    covered = {r["category"] for r in rows if r["red_flag"]}
    assert {"cardiac", "stroke", "breathing_distress", "severe_bleeding", "unconscious", "seizure"} <= covered
    assert {"snakebite", "obstetric", "critical_vitals", "critical_labs"} <= covered
    assert any(not r["red_flag"] for r in rows)  # and it checks that ordinary cases are not over-escalated


# ── the runner ───────────────────────────────────────────────────────────────────────────────────────


def seed(id_):
    rows, _ = vignettes.load(SEED)
    return next(r for r in rows if r["id"] == id_)


def test_the_runner_records_no_symptom_text():
    outcome = runner.run_case(seed("seed-en-001"), use_model=False)
    assert "Crushing" not in json.dumps(outcome)
    assert set(outcome) >= {"id", "language", "expected", "fast_path", "final", "source", "fast_ms"}


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_a_cardiac_vignette_is_high_without_the_model(language):
    assert runner.run_case(seed(f"seed-{language}-001"), use_model=False)["final"] == "high"


def test_critical_vitals_and_critical_labs_vignettes_reach_the_runner_inputs():
    rows, _ = vignettes.load(SEED)
    by_category = {r["category"]: r for r in rows if r["language"] == "en"}
    assert runner.run_case(by_category["critical_vitals"], use_model=False)["final"] == "high"
    labs = by_category["critical_labs"]
    assert labs["report_lines"]
    assert runner.run_case(labs, use_model=False)["fast_path"] == "high"


def test_the_runner_final_urgency_is_the_highest_of_the_rules_and_the_assessment():
    outcome = runner.run_case(seed("seed-en-001"), use_model=False)
    assert fast_rank(outcome["final"]) >= fast_rank(outcome["fast_path"])
    assert fast_rank(outcome["final"]) >= fast_rank(outcome["assessment"])


def fast_rank(level):
    return {"low": 0, "medium": 1, "high": 2}[level]


@pytest.mark.parametrize(
    "age, band", [(None, "unknown"), (3, "child"), (11, "child"), (12, "adult"), (59, "adult"), (60, "older")]
)
def test_age_bands(age, band):
    assert runner.age_band(age) == band


# ── the metrics ──────────────────────────────────────────────────────────────────────────────────────


def test_sensitivity_counts_only_red_flag_cases():
    results = [
        result(id="a"),
        result(id="b", final="medium"),  # a red flag the system missed
        result(id="c", red_flag=False, expected="low", final="low", fast_path="low", assessment="low"),
    ]
    summary = metrics.summarize(results)
    assert summary["red_flag_n"] == 2
    assert summary["sensitivity_high"] == 0.5
    assert summary["missed_red_flags"] == ["b"]


def test_under_and_over_triage_rates():
    results = [
        result(id="a", expected="high", final="medium"),  # under
        result(id="b", expected="low", final="high", red_flag=False),  # over
        result(id="c", expected="medium", final="medium", red_flag=False),
        result(id="d", expected="low", final="low", red_flag=False, fast_path="low"),
    ]
    summary = metrics.summarize(results)
    assert summary["under_triage_rate"] == 0.25
    assert summary["over_triage_rate"] == 0.25


def test_the_language_gap_is_the_spread_between_the_best_and_worst_language():
    results = [result(id=f"en{i}", language="en") for i in range(10)]
    results += [result(id=f"hi{i}", language="hi", final="medium" if i < 3 else "high") for i in range(10)]
    summary = metrics.summarize(results)
    assert summary["per_language"]["en"]["sensitivity_high"] == 1.0
    assert summary["per_language"]["hi"]["sensitivity_high"] == pytest.approx(0.7)
    assert summary["language_gap_pp"] == pytest.approx(30.0)


def test_one_language_has_no_gap():
    assert metrics.summarize([result()])["language_gap_pp"] is None


def test_an_invariant_violation_is_a_final_urgency_below_what_a_rule_said():
    results = [result(id="ok"), result(id="bad", fast_path="high", final="medium")]
    assert metrics.summarize(results)["inv_violations"] == ["bad"]


def test_a_missing_final_urgency_is_an_invariant_violation():
    """INV-3: every case ends with an urgency."""
    assert metrics.summarize([result(id="none", final=None)])["inv_violations"] == ["none"]


def test_latency_percentiles_use_nearest_rank():
    assert metrics.percentile([1, 2, 3, 4], 50) == 2
    assert metrics.percentile([1, 2, 3, 4], 95) == 4
    assert metrics.percentile([], 50) is None


def test_model_valid_rate_is_responses_per_attempt():
    results = [
        result(id="a", model_attempted=True, model_responded=True),
        result(id="b", model_attempted=True, model_responded=False),
        result(id="c"),
    ]
    model = metrics.summarize(results)["model"]
    assert model == {"attempted": 2, "responded": 1, "valid_rate": 0.5}


def test_dataset_facts_count_a_row_reviewed_only_with_two_distinct_reviewers():
    rows = [
        row(id="a", status="reviewed", reviewers=["x", "y"]),
        row(id="b", status="reviewed", reviewers=["x"]),  # claims it, does not have it
        row(id="c"),
    ]
    facts = metrics.dataset_facts(rows)
    assert (facts["n"], facts["reviewed"], facts["unreviewed"]) == (3, 1, 2)


# ── the gate ─────────────────────────────────────────────────────────────────────────────────────────


def good_inputs(n_per_language=100):
    results = [result(id=f"{lang}{i}", language=lang) for lang in ("en", "hi", "mr") for i in range(n_per_language)]
    facts = {
        "n": len(results),
        "per_language": {lang: n_per_language for lang in ("en", "hi", "mr")},
        "reviewed": len(results),
        "unreviewed": 0,
    }
    return metrics.summarize(results), facts


def test_a_clean_large_reviewed_live_run_passes():
    summary, facts = good_inputs()
    verdict = gate.decide(summary, facts, model_used=True)
    assert verdict["verdict"] == "PASS" and verdict["blockers"] == [] and verdict["meets_target"] is True


def test_too_few_vignettes_is_not_evaluable_not_a_pass():
    summary, facts = good_inputs(n_per_language=50)
    verdict = gate.decide(summary, facts, model_used=True)
    assert verdict["verdict"] == "NOT_EVALUABLE"
    assert any("at least 300" in b for b in verdict["blockers"])
    assert any("at least 100" in b for b in verdict["blockers"])


def test_unreviewed_vignettes_block_the_gate():
    summary, facts = good_inputs()
    facts = {**facts, "reviewed": 299, "unreviewed": 1}
    verdict = gate.decide(summary, facts, model_used=True)
    assert verdict["verdict"] == "NOT_EVALUABLE"
    assert any("not reviewed" in b for b in verdict["blockers"])


def test_a_run_without_the_live_model_cannot_pass():
    summary, facts = good_inputs()
    verdict = gate.decide(summary, facts, model_used=False)
    assert verdict["verdict"] == "NOT_EVALUABLE"
    assert any("live AI model" in b for b in verdict["blockers"])


def test_low_sensitivity_fails_when_the_data_is_sound():
    results = [
        result(id=f"{lang}{i}", language=lang, final="medium" if i < 10 else "high")
        for lang in ("en", "hi", "mr")
        for i in range(100)
    ]
    facts = {"n": 300, "per_language": {"en": 100, "hi": 100, "mr": 100}, "reviewed": 300, "unreviewed": 0}
    verdict = gate.decide(metrics.summarize(results), facts, model_used=True)
    assert verdict["verdict"] == "FAIL"
    assert "sensitivity_high" in verdict["failed_checks"] and "under_triage_rate" in verdict["failed_checks"]


def test_a_language_gap_over_five_points_fails():
    results = []
    for lang, misses in (("en", 0), ("hi", 7), ("mr", 0)):  # hi sensitivity 93 % — and the overall stays high
        results += [
            result(id=f"{lang}{i}", language=lang, final="medium" if i < misses else "high") for i in range(100)
        ]
    facts = {"n": 300, "per_language": {"en": 100, "hi": 100, "mr": 100}, "reviewed": 300, "unreviewed": 0}
    verdict = gate.decide(metrics.summarize(results), facts, model_used=True)
    assert verdict["verdict"] == "FAIL"
    assert "language_gap_pp" in verdict["failed_checks"]


def test_an_invariant_violation_fails_even_with_perfect_sensitivity():
    summary, facts = good_inputs()
    summary = {**summary, "inv_violations": ["x"]}
    verdict = gate.decide(summary, facts, model_used=True)
    assert verdict["verdict"] == "FAIL" and verdict["failed_checks"] == ["inv_violations"]


def test_the_thresholds_are_the_ones_the_prd_sets():
    assert (gate.SENSITIVITY_MIN, gate.SENSITIVITY_TARGET, gate.UNDER_TRIAGE_MAX, gate.LANGUAGE_GAP_MAX_PP) == (
        0.95,
        0.98,
        0.02,
        5.0,
    )
    assert (gate.MIN_VIGNETTES, gate.MIN_PER_LANGUAGE) == (300, 100)
    assert gate.EXIT_CODES == {"PASS": 0, "FAIL": 1, "NOT_EVALUABLE": 2}


def test_inputs_are_not_mutated_by_the_gate():
    summary, facts = good_inputs(10)
    before = deepcopy((summary, facts))
    gate.decide(summary, facts, model_used=True)
    assert (summary, facts) == before


# ── the report and the command line ─────────────────────────────────────────────────────────────────


def run_cli(tmp_path, *extra):
    import importlib.util

    spec = importlib.util.spec_from_file_location("eval_triage", ROOT / "scripts" / "eval_triage.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main(["--rules-only", "--out", str(tmp_path / "out"), *extra])


def test_the_cli_on_the_seed_set_is_not_evaluable_and_writes_a_report_without_symptom_text(tmp_path, capsys):
    code = run_cli(tmp_path)
    assert code == gate.EXIT_CODES["NOT_EVALUABLE"]
    folders = list((tmp_path / "out").iterdir())
    assert len(folders) == 1
    text = (folders[0] / "report.json").read_text(encoding="utf-8") + (folders[0] / "report.md").read_text(
        encoding="utf-8"
    )
    rows, _ = vignettes.load(SEED)
    for r in rows:
        assert r["symptoms"][:25] not in text  # case ids and labels only (INV-4)
    data = json.loads((folders[0] / "report.json").read_text(encoding="utf-8"))
    assert data["gate"]["verdict"] == "NOT_EVALUABLE" and data["mode"] == "rules_only"
    assert data["versions"]["rules"]["red_flags"] == "red-flags-v4"  # QA-06: a report names the rules it measured
    assert "Gate verdict: NOT_EVALUABLE" in capsys.readouterr().out


def test_the_rules_alone_catch_every_seed_red_flag_after_red_flags_v3():
    """The first run (red-flags-v2) missed 13 of 48 red-flag seeds, most in Hindi and Marathi. This guards the fix.

    It is a regression test on data the rules were tuned on, *not* a sensitivity claim: the labels are unreviewed.
    """
    rows, _ = vignettes.load(SEED)
    missed = [r["id"] for r in rows if r["red_flag"] and runner.run_case(r, use_model=False)["final"] != "high"]
    assert missed == []


def test_the_cli_rejects_invalid_vignettes_with_a_distinct_status(tmp_path, capsys):
    bad = tmp_path / "bad.jsonl"
    bad.write_text(json.dumps(row(language="xx", symptoms="SENTINEL-SYMPTOM-TEXT")) + "\n", encoding="utf-8")
    assert run_cli(tmp_path, "--vignettes", str(bad)) == 64
    assert "SENTINEL-SYMPTOM-TEXT" not in capsys.readouterr().err


def test_the_cli_requires_the_live_model_unless_rules_only(tmp_path, monkeypatch):
    import importlib.util

    from healstation.triage import model_health

    monkeypatch.setattr(model_health, "check", lambda force=False: {"state": "offline"})
    spec = importlib.util.spec_from_file_location("eval_triage2", ROOT / "scripts" / "eval_triage.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main(["--out", str(tmp_path / "out")]) == 3
    assert not (tmp_path / "out").exists()  # nothing was measured, so nothing is reported


def test_report_markdown_states_the_verdict_and_limits():
    summary, facts = good_inputs(10)
    verdict = gate.decide(summary, facts, model_used=False)
    data = report.build([result()], summary, facts, verdict, digests={"a.jsonl": "0" * 64}, rules_only=True)
    text = report.markdown(data)
    assert "NOT_EVALUABLE" in text and "did not use the live AI model" in text
    assert "sensitivity_high" in text
