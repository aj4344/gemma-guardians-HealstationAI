"""
Measure how often the app gets urgency wrong, against two doctors' labels.

    python evaluation/run.py sheets   # (re)make the blank label sheets
    python evaluation/run.py freeze   # fix the cases, then send the sheets
    python evaluation/run.py run      # needs both filled sheets and Ollama

See evaluation/README.md for the file formats and how the scores are worked out.
"""
import argparse
import csv
import datetime
import hashlib
import json
import math
import random
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

CASE_COLUMNS = ["case_id", "situation_id", "language", "text", "written_as", "status"]
LABEL_COLUMNS = ["case_id", "text", "level", "comment"]
DOCTORS = ("doctor1", "doctor2")
LEVELS = ("emergency", "soon", "minor")
LANGUAGES = ("en", "hi", "mr")
SETUPS = ("model", "rules", "both")
SETUP_NAMES = {"model": "AI model alone", "rules": "Rules alone", "both": "Both together (the app)"}
NO_ANSWER = "no answer"
ABOUT_YOU = "about_you"
ABOUT_YOU_TEXT = "Are you related to the developer of this app? Write yes or no in the level column."
# The app's urgency words, in the doctors' words.
APP_LEVELS = {"high": "emergency", "medium": "soon", "low": "minor"}


class Refused(Exception):
    """The run must not go ahead. The message says what is missing."""


# ── Files ────────────────────────────────────────────────────────────────────

def _read_csv(path, columns, errors="strict"):
    with open(path, newline="", encoding="utf-8-sig", errors=errors) as handle:
        rows = list(csv.DictReader(handle))
    if not rows or any(column not in rows[0] for column in columns):
        raise Refused(f"{path.name} must have these columns: {', '.join(columns)}")
    return rows


def _write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def load_cases(path):
    cases = [{column: row[column] for column in CASE_COLUMNS} for row in _read_csv(Path(path), CASE_COLUMNS)]
    if len({case["case_id"] for case in cases}) != len(cases):
        raise Refused("case_id must be different for every case")
    for case in cases:
        if case["language"] not in LANGUAGES or case["written_as"] not in LEVELS:
            raise Refused(f"{case['case_id']}: unknown language or level")
    return cases


def cases_hash(cases):
    """Fingerprint of the case contents. Line endings and the file encoding mark do not count."""
    content = json.dumps([[case[column] for column in CASE_COLUMNS] for case in cases], ensure_ascii=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _label_files(base):
    return sorted((base / "labels").glob("*.csv"))


def make_sheets(base):
    """One blank sheet per doctor, each in its own shuffled order."""
    cases = load_cases(base / "cases.csv")
    about = f"{ABOUT_YOU_TEXT} (sheet {cases_hash(cases)[:8]})"
    for name in DOCTORS:
        shuffled = list(cases)
        random.Random(name).shuffle(shuffled)
        rows = [[ABOUT_YOU, about, "", ""]] + [[case["case_id"], case["text"], "", ""] for case in shuffled]
        _write_csv(base / "blank_sheets" / f"{name}.csv", LABEL_COLUMNS, rows)


def freeze(base):
    if _label_files(base):
        raise Refused("A doctor has already labelled these cases, so they cannot be frozen again.")
    fingerprint = cases_hash(load_cases(base / "cases.csv"))
    record = base / "cases.sha256"
    if record.exists() and record.read_text(encoding="utf-8").split()[0] != fingerprint:
        raise Refused(
            "The cases were already frozen and have changed since. If no doctor has seen the sheets, "
            f"delete {record.name} and freeze again."
        )
    if not record.exists():
        record.write_text(f"{fingerprint}  frozen {datetime.date.today().isoformat()}\n", encoding="utf-8")
    make_sheets(base)
    return fingerprint


def check_frozen(base):
    cases = load_cases(base / "cases.csv")
    record = base / "cases.sha256"
    if not record.exists():
        raise Refused("The cases are not frozen yet. Check them, then run: python evaluation/run.py freeze")
    if record.read_text(encoding="utf-8").split()[0] != cases_hash(cases):
        raise Refused("cases.csv has changed since it was frozen, so the labels no longer belong to it.")
    return cases


def load_labels(base, name, cases):
    """One doctor's levels by case id, and whether they are related to the developer."""
    path = base / "labels" / f"{name}.csv"
    if not path.exists():
        raise Refused(f"Missing the label sheet of {name}: {path}")
    # Excel may rewrite Hindi and Marathi in another encoding. Only the ids and
    # answers are used, and those are plain ASCII.
    rows = {row["case_id"].strip(): row for row in _read_csv(path, ["case_id", "text", "level"], errors="replace")}

    about = rows.pop(ABOUT_YOU, None)
    related = (about or {}).get("level", "").strip().lower()
    if related not in ("yes", "no"):
        raise Refused(f"{name}: the {ABOUT_YOU} row must say yes or no (related to the developer?)")
    if cases_hash(cases)[:8] not in about["text"]:
        raise Refused(f"{name}: this sheet was made from a different version of the cases")

    levels = {case_id: (row.get("level") or "").strip().lower() for case_id, row in rows.items()}
    wanted = [case["case_id"] for case in cases]
    bad = [case_id for case_id in wanted if levels.get(case_id) not in LEVELS]
    if bad:
        raise Refused(f"{name}: write emergency, soon or minor for: {', '.join(bad)}")
    return {case_id: levels[case_id] for case_id in wanted}, related


# ── Running the three setups ─────────────────────────────────────────────────

def check_model():
    """Stop early if Ollama or the model is missing, so no half-empty result is written."""
    sys.path.insert(0, str(ROOT))
    import api
    import requests

    if not api.ENABLE_LOCAL_TRIAGE:
        raise Refused("ENABLE_LOCAL_TRIAGE is off, so the AI model would not be tested.")
    tags_url = api.LOCAL_GEMMA_URL.split("/api/")[0] + "/api/tags"
    try:
        models = requests.get(tags_url, timeout=10).json().get("models", [])
    except Exception as error:
        raise Refused(f"Ollama does not answer at {tags_url}. Start it first.") from error
    for model in models:
        if model.get("name") == api.LOCAL_GEMMA_MODEL:
            return {"model": api.LOCAL_GEMMA_MODEL, "digest": model.get("digest", "")}
    raise Refused(f"The model {api.LOCAL_GEMMA_MODEL} is not installed. Run: ollama pull {api.LOCAL_GEMMA_MODEL}")


def predict_all(cases):
    """
    Each setup goes through the app's own code. The model is asked once per case,
    and "both" uses that same reply, so the two differ only by the rules.
    """
    sys.path.insert(0, str(ROOT))
    import api
    from fastapi import BackgroundTasks

    ask_model, text_only = api._run_local_gemma_triage, api.TEXT_ONLY_MODE
    answers = {setup: {} for setup in SETUPS}

    def app_level(case):
        request = api.ConsultationRequest(patient_text=case["text"], language=case["language"])
        reply = api.get_consultation(request, BackgroundTasks())
        # After a technical failure the app gives a fixed reply: that is not an assessment.
        return NO_ANSWER if reply["triage_source"] == "error_fallback" else APP_LEVELS[reply["urgency_level"]]

    try:
        api.TEXT_ONLY_MODE = True  # no spoken replies during the test
        for number, case in enumerate(cases, 1):
            print(f"{number}/{len(cases)} {case['case_id']}", flush=True)
            reply = ask_model(case["text"], case["language"])
            urgency = api.parse_urgency((reply or {}).get("urgency"))
            answers["model"][case["case_id"]] = APP_LEVELS.get(urgency, NO_ANSWER)

            api._run_local_gemma_triage = lambda *args, **kwargs: reply
            answers["both"][case["case_id"]] = app_level(case)
            api._run_local_gemma_triage = lambda *args, **kwargs: None
            answers["rules"][case["case_id"]] = app_level(case)
    finally:
        api._run_local_gemma_triage, api.TEXT_ONLY_MODE = ask_model, text_only
    return answers


# ── Scores ───────────────────────────────────────────────────────────────────

def cohen_kappa(first, second):
    """Agreement beyond chance. None when both used one and the same level throughout."""
    total = len(first)
    observed = sum(a == b for a, b in zip(first, second)) / total
    expected = sum((first.count(level) / total) * (second.count(level) / total) for level in LEVELS)
    return None if expected == 1 else (observed - expected) / (1 - expected)


def wilson(rate, n, z=1.959964):
    """95% interval for a proportion seen on n independent observations."""
    if not n:
        return None
    centre = (rate + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(rate * (1 - rate) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [max(0.0, centre - half), min(1.0, centre + half)]


def _rate(wrong, out_of, situation_of):
    """
    The three language versions of a situation are linked, so the interval
    counts situations, not cases, as the independent observations.
    """
    situations = len({situation_of[case_id] for case_id in out_of})
    rate = len(wrong) / len(out_of) if out_of else None
    return {
        "count": len(wrong), "out_of": len(out_of), "situations": situations,
        "rate": rate, "interval": wilson(rate, situations) if out_of else None,
    }


def _errors(cases, truth, answer):
    """Missed emergencies and false alarms over these cases."""
    situation_of = {case["case_id"]: case["situation_id"] for case in cases}
    urgent = [c for c in situation_of if truth.get(c) == "emergency"]
    others = [c for c in situation_of if truth.get(c) in ("soon", "minor")]
    return {
        "missed": _rate([c for c in urgent if answer[c] != "emergency"], urgent, situation_of),
        "false_alarms": _rate([c for c in others if answer[c] == "emergency"], others, situation_of),
    }


def _kappa_interval(cases, first, second, resamples=2000):
    """Bootstrap that redraws whole situations."""
    groups = {}
    for case in cases:
        groups.setdefault(case["situation_id"], []).append(case["case_id"])
    groups, rng, values = list(groups.values()), random.Random(0), []
    for _ in range(resamples):
        ids = [case_id for group in rng.choices(groups, k=len(groups)) for case_id in group]
        value = cohen_kappa([first[i] for i in ids], [second[i] for i in ids])
        if value is not None:
            values.append(value)
    values.sort()
    return [values[int(0.025 * len(values))], values[int(0.975 * len(values)) - 1]] if values else None


def score(cases, labels, answers):
    first, second = labels["doctor1"], labels["doctor2"]
    ids = [case["case_id"] for case in cases]
    # Where the doctors differ, the more urgent level is taken as the answer.
    reference = {i: min(first[i], second[i], key=LEVELS.index) for i in ids}
    agreed = {i: first[i] for i in ids if first[i] == second[i]}

    report = {
        "agreement": {
            "same_label": len(agreed), "out_of": len(ids),
            "kappa": cohen_kappa([first[i] for i in ids], [second[i] for i in ids]),
            "interval": _kappa_interval(cases, first, second),
        },
        "reference": {level: sum(reference[i] == level for i in ids) for level in LEVELS},
        "setups": {},
    }
    for setup in SETUPS:
        answer = answers[setup]
        result = _errors(cases, reference, answer)
        result["both_doctors_agree"] = _errors(cases, agreed, answer)
        result["by_language"] = {
            language: _errors([c for c in cases if c["language"] == language], reference, answer)
            for language in LANGUAGES
        }
        result["no_answer"] = sum(answer[i] == NO_ANSWER for i in ids)
        result["confusion"] = {
            true: {said: sum(reference[i] == true and answer[i] == said for i in ids)
                   for said in LEVELS + (NO_ANSWER,)}
            for true in LEVELS
        }
        result["missed_list"] = [
            {"case_id": c["case_id"], "language": c["language"], "text": c["text"],
             "doctor1": first[c["case_id"]], "doctor2": second[c["case_id"]], "answer": answer[c["case_id"]]}
            for c in cases
            if reference[c["case_id"]] == "emergency" and answer[c["case_id"]] != "emergency"
        ]
        report["setups"][setup] = result
    return report


# ── Report ───────────────────────────────────────────────────────────────────

def _cell(rate):
    if rate["rate"] is None:
        return "no such cases"
    low, high = rate["interval"]
    return f"{rate['count']}/{rate['out_of']} = {rate['rate']:.0%} ({low:.0%} to {high:.0%})"


def _markdown(report):
    agreement = report["agreement"]
    kappa = "not defined" if agreement["kappa"] is None else f"{agreement['kappa']:.2f}"
    if agreement["interval"]:
        kappa += f" (95% interval {agreement['interval'][0]:.2f} to {agreement['interval'][1]:.2f})"
    lines = [
        "# Evaluation result",
        "",
        "Made-up cases written by the developer, who also wrote the rules. This is not clinical validation.",
        "",
        f"- Run on {report['date']}, code {report['commit']}, cases {report['cases_sha256'][:8]}",
        f"- Model: {report['model'].get('model')} {report['model'].get('digest', '')[:12]}",
        *[f"- {name}: related to the developer: {info['related']}" for name, info in report["doctors"].items()],
        f"- Doctors gave the same level in {agreement['same_label']}/{agreement['out_of']} cases; Cohen's kappa {kappa}",
        f"- Reference (the more urgent label): {report['reference']}",
        "",
        "Rates have 95% intervals that treat the language versions of one situation as linked.",
        "",
        "| Setup | Missed emergencies | False alarms | No answer |",
        "|---|---|---|---|",
    ]
    setups = report["setups"]
    lines += [f"| {SETUP_NAMES[s]} | {_cell(r['missed'])} | {_cell(r['false_alarms'])} | {r['no_answer']} |"
              for s, r in setups.items()]
    for title, pick in [("By language", "by_language"), ("Only cases where both doctors agree", "both_doctors_agree")]:
        lines += ["", f"## {title}", "", "| Setup | Cases | Missed emergencies | False alarms |", "|---|---|---|---|"]
        for s, r in setups.items():
            groups = r[pick] if pick == "by_language" else {"agreed": r[pick]}
            lines += [f"| {SETUP_NAMES[s]} | {name} | {_cell(g['missed'])} | {_cell(g['false_alarms'])} |"
                      for name, g in groups.items()]
    lines += ["", "## Levels given", "", "| Setup | Doctors said | " + " | ".join(LEVELS + (NO_ANSWER,)) + " |",
              "|---|---|---|---|---|---|"]
    lines += [f"| {SETUP_NAMES[s]} | {true} | " + " | ".join(str(n) for n in row.values()) + " |"
              for s, r in setups.items() for true, row in r["confusion"].items()]
    for s, r in setups.items():
        lines += ["", f"## Every missed emergency: {SETUP_NAMES[s]}", ""]
        lines += [f"- {m['case_id']} ({m['language']}), answered **{m['answer']}**, doctors said "
                  f"{m['doctor1']} / {m['doctor2']}: {m['text']}" for m in r["missed_list"]] or ["None."]
    return "\n".join(lines) + "\n"


def _commit():
    try:
        out = subprocess.run(["git", "describe", "--always", "--dirty"], cwd=ROOT,
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def evaluate(base, predictor, model_check):
    # Every check comes before the system sees a single case.
    cases = check_frozen(base)
    loaded = {name: load_labels(base, name, cases) for name in DOCTORS}
    model = model_check()
    answers = predictor(cases)

    report = score(cases, {name: levels for name, (levels, _) in loaded.items()}, answers)
    report.update(
        date=datetime.date.today().isoformat(), commit=_commit(), cases_sha256=cases_hash(cases), model=model,
        doctors={name: {"related": related} for name, (_, related) in loaded.items()},
    )
    results = base / "results"
    _write_csv(results / "answers.csv", ["case_id", *SETUPS],
               [[c["case_id"], *[answers[s][c["case_id"]] for s in SETUPS]] for c in cases])
    (results / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (results / "report.md").write_text(_markdown(report), encoding="utf-8")
    print(f"Written: {results / 'report.md'}")


def main(argv=None, base=HERE, predictor=predict_all, model_check=check_model):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["sheets", "freeze", "run"])
    command = parser.parse_args(argv).command
    base = Path(base)
    if command == "sheets":
        if _label_files(base):
            raise Refused("A doctor has already filled in a sheet. Do not make new ones.")
        make_sheets(base)
        print(f"Blank sheets written to {base / 'blank_sheets'}")
    elif command == "freeze":
        print(f"Cases frozen: {freeze(base)}. Send blank_sheets/ and doctor_instructions.md to the doctors.")
    else:
        evaluate(base, predictor, model_check)


if __name__ == "__main__":
    try:
        main()
    except Refused as reason:
        sys.exit(f"Not run. {reason}")
