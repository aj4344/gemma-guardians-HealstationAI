"""
Checks for the evaluation tool, using FAKE cases and FAKE labels only.

Nothing here runs the system on evaluation/cases.csv: that must not happen
before both doctors have labelled the cases.
"""
import csv
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evaluation import run  # noqa: E402

LANGUAGES = ("en", "hi", "mr")
E, S, M = "emergency", "soon", "minor"


def _write(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def _fake_folder(base, situations=(E, E, S, M)):
    """Four FAKE situations in three languages: F00..F11."""
    rows = []
    for number, level in enumerate(situations):
        for offset, language in enumerate(LANGUAGES):
            rows.append([f"F{number * 3 + offset:02d}", f"FS{number}", language,
                         f"FAKE CASE {number} {language}", level, "FAKE"])
    _write(base / "cases.csv", run.CASE_COLUMNS, rows)
    return run.load_cases(base / "cases.csv")


def _fake_labels(base, name, cases, levels=None, related="no"):
    levels = levels or {c["case_id"]: c["written_as"] for c in cases}
    if not (base / "blank_sheets" / f"{name}.csv").exists():
        run.main(["sheets"], base=base)
    with open(base / "blank_sheets" / f"{name}.csv", newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        row["level"] = related if row["case_id"] == run.ABOUT_YOU else levels[row["case_id"]]
    _write(base / "labels" / f"{name}.csv", run.LABEL_COLUMNS,
           [[row[column] for column in run.LABEL_COLUMNS] for row in rows])


def _everyone_right(cases):
    return {setup: {c["case_id"]: c["written_as"] for c in cases} for setup in run.SETUPS}


def _run(base, predictor=_everyone_right):
    run.main(["run"], base=base, predictor=predictor, model_check=lambda: {"model": "FAKE"})
    return json.loads((base / "results" / "report.json").read_text(encoding="utf-8"))


@pytest.fixture
def ready(tmp_path):
    cases = _fake_folder(tmp_path)
    run.main(["freeze"], base=tmp_path)
    _fake_labels(tmp_path, "doctor1", cases)
    _fake_labels(tmp_path, "doctor2", cases)
    return tmp_path, cases


# ── Refusing to run ──────────────────────────────────────────────────────────

def test_refuses_before_the_cases_are_frozen(tmp_path):
    cases = _fake_folder(tmp_path)
    _fake_labels(tmp_path, "doctor1", cases)
    _fake_labels(tmp_path, "doctor2", cases)
    with pytest.raises(run.Refused, match="freeze"):
        _run(tmp_path)


@pytest.mark.parametrize("missing", ["doctor1", "doctor2"])
def test_refuses_without_two_label_sheets(ready, missing):
    base, _ = ready
    (base / "labels" / f"{missing}.csv").unlink()
    with pytest.raises(run.Refused, match=missing):
        _run(base)


@pytest.mark.parametrize("bad", ["", "maybe"])
def test_refuses_an_unfinished_label_sheet(ready, bad):
    base, cases = ready
    levels = {c["case_id"]: c["written_as"] for c in cases}
    levels["F03"] = bad
    _fake_labels(base, "doctor2", cases, levels)
    with pytest.raises(run.Refused, match="F03"):
        _run(base)


def test_refuses_without_the_related_answer(ready):
    base, cases = ready
    _fake_labels(base, "doctor1", cases, related="")
    with pytest.raises(run.Refused, match="related"):
        _run(base)


def test_refuses_when_cases_changed_after_freezing(ready):
    base, _ = ready
    path = base / "cases.csv"
    path.write_text(path.read_text(encoding="utf-8-sig").replace("FAKE CASE 0 en", "edited"), encoding="utf-8-sig")
    with pytest.raises(run.Refused, match="changed"):
        _run(base)


def test_refuses_labels_made_from_an_older_sheet(ready):
    base, cases = ready
    path = base / "labels" / "doctor1.csv"
    version = run.cases_hash(cases)[:8]
    path.write_text(path.read_text(encoding="utf-8-sig").replace(version, "00000000"), encoding="utf-8-sig")
    with pytest.raises(run.Refused, match="sheet"):
        _run(base)


def test_frozen_cases_cannot_be_quietly_refrozen(tmp_path):
    _fake_folder(tmp_path)
    run.main(["freeze"], base=tmp_path)
    _fake_folder(tmp_path, situations=(E, S, S, M))
    with pytest.raises(run.Refused, match="already frozen"):
        run.main(["freeze"], base=tmp_path)


def test_line_endings_do_not_change_the_fingerprint(tmp_path):
    cases = _fake_folder(tmp_path)
    path = tmp_path / "cases.csv"
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    assert run.cases_hash(run.load_cases(path)) == run.cases_hash(cases)


def test_cannot_refreeze_once_a_doctor_has_labelled(ready):
    base, _ = ready
    with pytest.raises(run.Refused, match="label"):
        run.main(["freeze"], base=base)


def test_the_system_is_not_run_when_refusing(ready):
    base, _ = ready
    (base / "labels" / "doctor2.csv").unlink()

    def must_not_run(cases):
        raise AssertionError("the system was run on the cases")

    with pytest.raises(run.Refused):
        _run(base, predictor=must_not_run)


# ── Blank sheets ─────────────────────────────────────────────────────────────

def test_blank_sheets_are_shuffled_and_show_no_answers(tmp_path):
    cases = _fake_folder(tmp_path)
    run.main(["freeze"], base=tmp_path)
    orders = []
    for name in run.DOCTORS:
        with open(tmp_path / "blank_sheets" / f"{name}.csv", newline="", encoding="utf-8-sig") as handle:
            rows = list(csv.DictReader(handle))
        assert list(rows[0]) == run.LABEL_COLUMNS
        assert rows[0]["case_id"] == run.ABOUT_YOU
        assert all(r["level"] == "" and r["comment"] == "" for r in rows)
        order = [r["case_id"] for r in rows[1:]]
        assert sorted(order) == sorted(c["case_id"] for c in cases)
        assert order != [c["case_id"] for c in cases]
        orders.append(order)
    assert orders[0] != orders[1]


# ── Scores ───────────────────────────────────────────────────────────────────

def test_kappa():
    assert run.cohen_kappa([E, E, S, M], [E, E, S, M]) == 1.0
    # Observed 0.5, expected 0.5: no better than chance.
    assert run.cohen_kappa([E, E, M, M], [E, M, E, M]) == pytest.approx(0.0)
    assert run.cohen_kappa([E, E], [E, E]) is None


def test_interval_is_not_empty_when_nothing_was_missed():
    low, high = run.wilson(0.0, 9)
    assert low == 0.0 and 0.2 < high < 0.4


def test_missed_emergencies_false_alarms_and_languages(ready):
    base, _ = ready

    def predictor(cases):
        answers = _everyone_right(cases)
        answers["rules"]["F01"] = M          # emergency, Hindi: missed
        answers["rules"]["F09"] = E          # minor, English: false alarm
        answers["model"]["F00"] = run.NO_ANSWER
        return answers

    report = _run(base, predictor)
    rules = report["setups"]["rules"]
    assert (rules["missed"]["count"], rules["missed"]["out_of"], rules["missed"]["situations"]) == (1, 6, 2)
    assert (rules["false_alarms"]["count"], rules["false_alarms"]["out_of"]) == (1, 6)
    assert rules["by_language"]["hi"]["missed"]["count"] == 1
    assert rules["by_language"]["en"]["false_alarms"]["count"] == 1
    assert rules["by_language"]["mr"]["missed"]["count"] == 0
    assert [m["case_id"] for m in rules["missed_list"]] == ["F01"]
    assert report["setups"]["model"]["no_answer"] == 1
    assert report["setups"]["model"]["missed"]["count"] == 1
    assert report["setups"]["both"]["missed"]["count"] == 0
    low, high = rules["missed"]["interval"]
    assert 0 <= low < rules["missed"]["rate"] < high <= 1
    text = (base / "results" / "report.md").read_text(encoding="utf-8")
    assert "FAKE CASE 0 hi" in text


def test_the_more_urgent_label_is_the_reference(ready):
    base, cases = ready
    levels = {c["case_id"]: c["written_as"] for c in cases}
    levels["F06"] = E          # doctor 2 says emergency, doctor 1 says soon
    _fake_labels(base, "doctor2", cases, levels)
    report = _run(base)
    assert report["setups"]["rules"]["missed"]["out_of"] == 7
    assert [m["case_id"] for m in report["setups"]["rules"]["missed_list"]] == ["F06"]
    assert report["agreement"]["same_label"] == 11
    assert report["agreement"]["kappa"] < 1


def test_report_says_when_a_doctor_is_related(ready):
    base, cases = ready
    _fake_labels(base, "doctor1", cases, related="yes")
    report = _run(base)
    assert report["doctors"]["doctor1"]["related"] == "yes"
    assert "related to the developer: yes" in (base / "results" / "report.md").read_text(encoding="utf-8")


def test_all_three_setups_run_on_fake_text(monkeypatch):
    """The real wiring, with a stand-in for the model and FAKE sentences."""
    import api

    monkeypatch.setattr(api, "_run_local_gemma_triage", lambda *a, **k: {
        "urgency": "low", "reasons": ["r"], "actions": ["a"], "specialist": "general", "confidence": 0.9,
        "doctor_response": "ok",
    })
    cases = [{"case_id": "F00", "situation_id": "FS0", "language": "en", "text": "chest pain and sweating",
              "written_as": E, "status": "FAKE"}]
    answers = run.predict_all(cases)
    assert answers == {"model": {"F00": M}, "rules": {"F00": E}, "both": {"F00": E}}


# ── The real kit ─────────────────────────────────────────────────────────────

def test_case_file_has_the_promised_mix():
    cases = run.load_cases(ROOT / "evaluation" / "cases.csv")
    assert len(cases) == 60
    situations = {}
    for case in cases:
        situations.setdefault(case["situation_id"], []).append(case)
    assert len(situations) == 20
    assert all(sorted(c["language"] for c in group) == list(LANGUAGES) for group in situations.values())
    mix = [group[0]["written_as"] for group in situations.values()]
    assert (mix.count(E), mix.count(S), mix.count(M)) == (9, 5, 6)
    assert all(c["status"].startswith("written by developer") for c in cases)


def test_blank_sheets_in_the_kit_match_the_cases_and_hold_no_answers():
    folder = ROOT / "evaluation"
    cases = run.load_cases(folder / "cases.csv")
    for name in run.DOCTORS:
        with open(folder / "blank_sheets" / f"{name}.csv", newline="", encoding="utf-8-sig") as handle:
            rows = list(csv.DictReader(handle))
        assert all(row["level"] == "" and row["comment"] == "" for row in rows)
        assert {r["case_id"]: r["text"] for r in rows[1:]} == {c["case_id"]: c["text"] for c in cases}
        assert run.cases_hash(cases)[:8] in rows[0]["text"], "run: python evaluation/run.py sheets"
