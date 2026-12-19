"""Evaluate the triage pipeline on the labelled vignettes and apply the release gate (QA-02, QA-03).

    python scripts/eval_triage.py                      # live model (Ollama must be running)
    python scripts/eval_triage.py --rules-only         # the deterministic rules and classifier, no model
    python scripts/eval_triage.py --vignettes eval/vignettes --out eval/reports

Exit status: 0 gate PASS, 1 gate FAIL, 2 NOT_EVALUABLE (too little reviewed data, or no live model),
3 the model was required but is not available, 64 bad arguments or invalid vignettes.
Reports contain case ids and labels only, never symptom text.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from healstation.evaluation import gate, metrics, report, runner, vignettes  # noqa: E402
from healstation.triage import model_health  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vignettes", type=Path, default=ROOT / "eval" / "vignettes")
    parser.add_argument("--out", type=Path, default=ROOT / "eval" / "reports")
    parser.add_argument("--rules-only", action="store_true", help="do not call the AI model")
    parser.add_argument("--limit", type=int, default=None, help="only the first N vignettes (smoke runs)")
    args = parser.parse_args(argv)

    try:
        rows, digests = vignettes.load(args.vignettes)
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 64
    if args.limit:
        rows = rows[: args.limit]

    if not args.rules_only:
        state = model_health.check(force=True)["state"]
        if state != "ready":
            print(f"The AI model is not available ({state}). Start Ollama, or use --rules-only.", file=sys.stderr)
            return 3

    results = [runner.run_case(row, use_model=not args.rules_only) for row in rows]
    summary = metrics.summarize(results)
    facts = metrics.dataset_facts(rows)
    verdict = gate.decide(summary, facts, model_used=not args.rules_only)
    data = report.build(results, summary, facts, verdict, digests=digests, rules_only=args.rules_only)
    folder = report.write(data, args.out)

    print(report.markdown(data))
    print(f"Report written to {folder}")
    return gate.EXIT_CODES[verdict["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
