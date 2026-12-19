"""The evaluation report: a JSON record and a short Markdown summary. Neither contains symptom text."""

from __future__ import annotations

import json
import platform
from datetime import datetime, timezone
from pathlib import Path

from healstation import __version__
from healstation.evaluation import gate
from healstation.jobs.assessment import versions


def build(results: list[dict], summary: dict, facts: dict, verdict: dict, *, digests: dict, rules_only: bool) -> dict:
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "app_version": __version__,
        "python": platform.python_version(),
        "mode": "rules_only" if rules_only else "live_model",
        "versions": versions(),
        "vignette_files": digests,
        "dataset": facts,
        "summary": summary,
        "gate": verdict,
        # ids and labels only: enough to find the case in the vignette file, nothing a patient said
        "cases": [
            {k: r[k] for k in ("id", "language", "category", "expected", "fast_path", "assessment", "final", "source")}
            for r in results
        ],
    }


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def markdown(report: dict) -> str:
    s, g, d = report["summary"], report["gate"], report["dataset"]
    lines = [
        f"# Triage evaluation — {report['generated_at']}",
        "",
        f"**Gate verdict: {g['verdict']}**  ·  mode: `{report['mode']}`  ·  app {report['app_version']}",
        "",
    ]
    if g["blockers"]:
        lines += ["This run cannot support a release decision:", *[f"- {b}" for b in g["blockers"]], ""]
    lines += [
        f"Dataset: {d['n']} vignettes ({', '.join(f'{k} {v}' for k, v in sorted(d['per_language'].items()))}); "
        f"{d['reviewed']} reviewed, {d['unreviewed']} not.",
        "",
        "| Check | Value | Limit | OK |",
        "|---|---|---|---|",
    ]
    for c in g["checks"]:
        value = c["value"]
        shown = _pct(value) if c["name"] in {"sensitivity_high", "under_triage_rate"} else value
        lines.append(f"| {c['name']} | {shown} | {c['limit']} | {'yes' if c['ok'] else '**NO**'} |")
    lines += [
        "",
        f"Over-triage: {_pct(s['over_triage_rate'])}  ·  model valid-output rate: {_pct(s['model']['valid_rate'])}"
        f" ({s['model']['responded']}/{s['model']['attempted']})",
        "",
        "| Language | n | red flags | sensitivity(HIGH) | under-triage |",
        "|---|---|---|---|---|",
    ]
    for lang, group in s["per_language"].items():
        lines.append(
            f"| {lang} | {group['n']} | {group['red_flag_n']} | {_pct(group['sensitivity_high'])} |"
            f" {_pct(group['under_triage_rate'])} |"
        )
    lat = s["latency_ms"]
    lines += [
        "",
        f"Latency (ms) — fast path p50/p95/max: {lat['fast_path']['p50']}/{lat['fast_path']['p95']}/{lat['fast_path']['max']}"
        f"; full p50/p95/max: {lat['full']['p50']}/{lat['full']['p95']}/{lat['full']['max']}",
    ]
    if s["missed_red_flags"]:
        lines += ["", "Red-flag cases not rated HIGH: " + ", ".join(s["missed_red_flags"])]
    if s["inv_violations"]:
        lines += ["", "**Invariant violations:** " + ", ".join(s["inv_violations"])]
    lines += ["", f"Targets: sensitivity(HIGH) {gate.SENSITIVITY_MIN} (target {gate.SENSITIVITY_TARGET}), "
              f"under-triage <= {gate.UNDER_TRIAGE_MAX:.0%}, language gap <= {gate.LANGUAGE_GAP_MAX_PP} pp.", ""]  # fmt: skip
    return "\n".join(lines)


def write(report: dict, directory: Path) -> Path:
    stamp = report["generated_at"].replace(":", "").replace("-", "")[:15]
    folder = directory / stamp
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (folder / "report.md").write_text(markdown(report), encoding="utf-8")
    return folder
