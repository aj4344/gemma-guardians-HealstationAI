# Clinical evaluation (QA-01, QA-02, QA-03)

The triage pipeline is measured against labelled vignettes, and a release gate decides whether the measurements
support shipping. Nothing in this repository can pass that gate yet, on purpose: the labels have to come from
clinicians.

## Running it

```bash
python scripts/eval_triage.py --rules-only     # deterministic rules + classifier; no Ollama needed
python scripts/eval_triage.py                  # the full pipeline with the live model (Ollama must be running)
python scripts/eval_triage.py --vignettes eval/vignettes --out eval/reports --limit 20
```

| Exit status | Meaning |
|---|---|
| 0 | gate **PASS** |
| 1 | gate **FAIL** — the data is sound and a number is outside its limit |
| 2 | **NOT_EVALUABLE** — too little data, unreviewed data, or the run did not use the live model |
| 3 | the model was required but is not available |
| 64 | bad arguments or invalid vignettes (the message names file and line, never the symptom text) |

Each run writes `report.json` and `report.md` into `eval/reports/<timestamp>/` (git-ignored). Reports contain case
ids and labels, the rule and prompt versions and the SHA-256 of each vignette file — never what a patient said (INV-4).

## Vignette format

JSON Lines, one case per line, validated on load (`healstation/evaluation/vignettes.py`):

```json
{"id": "seed-en-001", "language": "en", "symptoms": "…", "age": 58, "sex": "male",
 "vitals": {"spo2": 78}, "report_lines": ["Potassium 7.1 mmol/L 3.5 - 5.1"],
 "expected_urgency": "high", "red_flag": true, "category": "cardiac", "tags": [],
 "status": "unreviewed_seed", "reviewers": []}
```

A case is `reviewed` only with **two different reviewer ids**. A red-flag case must expect `high`. All of the data is
synthetic: no real patient record belongs in this directory.

## What is measured

- **Sensitivity for HIGH** on the red-flag subset — the share of red-flag cases whose final urgency is HIGH.
- **Under-triage rate** — final urgency below the label; **over-triage rate** — above it.
- Parity by language, age band (child < 12, adult < 60, older) and sex; by clinical category.
- Latency percentiles for the synchronous fast path and the whole assessment.
- Model output validity (responses that passed the schema check, possibly after one repair, per attempt).
- **Invariant violations**: a case whose final urgency is below what a safety rule said (INV-2), or that has no
  urgency at all (INV-3).

The final urgency is computed the way the assessment job computes it: the highest of the fast path (toxin lane,
red-flag rule, critical vitals, critical lab values) and the assessment.

## The gate (QA-03)

| Check | Limit |
|---|---|
| Sensitivity for HIGH, red-flag subset | ≥ 0.95 (target 0.98) |
| Under-triage, all cases | ≤ 2 % |
| Sensitivity gap between languages | ≤ 5 percentage points |
| Invariant violations | 0 |

The verdict is `NOT_EVALUABLE`, whatever the numbers, unless **all** of these hold: ≥ 300 vignettes, ≥ 100 in each of
English, Hindi and Marathi, every one reviewed by two clinicians, and the run used the live model. A gate that could be
passed by a small, unreviewed or rules-only run would say nothing about the product.

Any change to the model, the prompt, the rule tables or a threshold must re-run the gate (`RULES_VERSION`,
`PROMPT_VERSION` and the model digest are recorded in every report and every assessment).

## The seed set and what it showed

`eval/vignettes/seed.jsonl` has 69 synthetic vignettes (the same 23 situations in English, Hindi and Marathi:
cardiac, stroke, breathing distress, severe bleeding, unconsciousness, seizure, poisoning, anaphylaxis, snakebite,
obstetric emergency, critical vitals, a critical lab value, and ordinary, moderate, negated and past-history cases).
They were written by the developers, are all `unreviewed_seed`, and exist to exercise the harness and to find gaps.
**They are not evidence of clinical performance.**

The first rules-only run (rules `red-flags-v2`) found real gaps — 13 of 48 red-flag seeds were not rated HIGH by the
rules alone (sensitivity 72.9 %; Hindi and Marathi 68.8 % against English 81.2 %): snakebite had no rule at all, and
Hindi/Marathi descriptions of stroke, spurting bleeding, an unresponsive person, fits and a child's laboured breathing
used words the tables did not know. `red-flags-v3` adds them (and a `snakebite` category), only ever *raising*
urgency. Rules-only sensitivity on the seed set is now 100 %, **which is a regression test, not a claim**: the rules
were extended while looking at these very cases. Tests (`tests/test_guardrail_expansion.py`) use sentences phrased
differently from the seeds and check that ordinary complaints stay quiet. A reviewed, independent set is what will
say how well the rules and model generalise.

### `red-flags-v4`: negation, history and code-mixed speech (FUS-05, AUD-06)

`red-flags-v4` changes three things, all of them leaning toward caution (INV-2, INV-3). `tests/test_history_and_negation.py`
holds the cases.

- **Negation after the finding** in Hindi, Marathi and romanized speech ("सीने में दर्द नहीं है", "छातीत दुखत नाही",
  "seene mein dard nahi hai") no longer raises HIGH. The reading is deliberately narrow: the negator must close the
  clause directly after the finding. "दर्द नहीं रुक रहा" ("the pain is not stopping"), "सांस नहीं आ रही" ("cannot
  breathe"), "क्या यह दिल का दौरा नहीं है?" (a question) and "दर्द नहीं है, लेकिन सांस फूल रही है" (another finding
  stands) all stay HIGH. A negation the pattern does not recognise is simply a finding: it can over-triage, not miss.
- **Remote and family history** ("history of stroke", "my father had a stroke last year", "पिछले साल … पड़ा था")
  floors the result at **MEDIUM** with a localized reason, never LOW, and is no longer reported as an emergency. It
  needs an explicit remote cue, no "now"-type word in the same clause, and exactly one finding in that clause (a second
  finding might be the one happening now). *Deviation from the PRD wording:* "my father had a stroke" with no remote
  cue stays HIGH, because an ASHA worker often narrates a patient in the past tense, and "hours ago" or "weeks ago" is
  not history. The MEDIUM floor is a floor: the model and the keyword classifier still read the text and can raise it,
  so a history phrase can still end at HIGH when the classifier fires on a keyword such as "stroke". That is
  over-triage, not a miss.
- **Romanized Hindi and Marathi** ("dil ka daura", "seene mein dard", "saans phool rahi hai", "khoon nahi ruk raha",
  "saanp ne kaata", "behosh", "mirgi") reach the same categories as the Devanagari phrases. Adding them also exposed
  baseline gaps in Devanagari ("सांस नहीं आ रही", "दौरा नहीं रुक रहा", "ब्लीडिंग बंद नहीं हो रही", "पक्षाघात"), now covered.

Rules-only run on the 69 seed vignettes after `v4`: sensitivity(HIGH) 100 %, under-triage 0 %, over-triage 15.9 % (17.4 %
under `v3`). The `seed-*-023` history cases are labelled `low` by their unreviewed authors and now end at MEDIUM or
HIGH; that is over-triage, not under-triage, and the labels were not changed to flatter the result. Whether MEDIUM is
the right answer for a family history of stroke is a clinical decision for the reviewers, and the Hindi and Marathi
history wording is a draft for native-speaking clinician review.

## Producing the real set (needs people)

1. Clinicians (≥ 2 per case; native speakers for Hindi and Marathi) write or review ≥ 300 cases, ≥ 100 per language,
   including typos, code-mixed text, negation, family history, paediatric and obstetric presentations.
2. They record `expected_urgency`, `red_flag` and their reviewer ids; the status becomes `reviewed`.
3. Run `python scripts/eval_triage.py` against the live model on the reference hardware and archive the report with
   the release.
