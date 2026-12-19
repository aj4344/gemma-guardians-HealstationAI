# Phase 2 — Documents and multimodal triage

## Shipped

| Item | What |
|---|---|
| PDF-01, PDF-02 | PDFs parsed with `pypdf` in a sandboxed subprocess (CPU-time and memory limits; encrypted, bomb and looping files end `PDF_UNREADABLE`/`PDF_ENCRYPTED` while the API stays responsive). Pages with < 30 characters are rendered with `pypdfium2` and read with Tesseract (`eng+hin+mar`), capped at `MAX_OCR_PAGES`; skipped pages are listed as `not_processed` |
| PDF-03, PDF-05, PDF-06 | Lab values read by a rules parser into `{test, value, unit, ref_low, ref_high, flag, page, source_text}`, units normalised, a ≤ 120-word summary (abnormal first, numbers copied from the source), results older than `LAB_RESULT_MAX_AGE_DAYS` labelled "old result". A value with no reference range is shown as *unknown*, never *normal* |
| PDF-04 | Critical-lab floor (draft table, [PRD Appendix D](../PRD.md#appendix-d--critical-lab-values-draft--must-be-approved-by-clinicians-before-use)): a recent critical value forces HIGH with a reason citing the report and page; an old one only raises to MEDIUM |
| FUS-01, FUS-02 | `ClinicalContext` with a source on every item; the final urgency is the maximum of every source (toxin lane, red flags, vitals, labs, model, classifier), and a property test (Hypothesis) shows adding any input never lowers it |
| FUS-03 | Every reason is `{text, sources[]}`; the result screen shows the sources as chips ("from report p.2") |
| FUS-06 | Model output checked against a schema (`triage-output-v2`) with one automatic repair request; anything still invalid becomes the rules-based result, never "low" |
| RES-07 | An unavailable or missing model is detected up front (probe cached 15 s); the assessment finishes on the rules in milliseconds and says so; Hindi/Marathi rules-only results are in the worker's language |
| RES-08 | The model prompt is assembled within `LOCAL_GEMMA_NUM_CTX` by priority — safety findings, symptoms, vitals, abnormal labs, document summary — lowest priority dropped first and listed in `context_truncated` |
| QA-06 | Every assessment records model tag and digest, prompt, rule-table, output-schema and app versions |
| QA-01, QA-02, QA-03 | Vignette format and validator, evaluation harness (`scripts/eval_triage.py`), release gate. See [docs/evaluation.md](../evaluation.md) |
| FE-02 | All user-visible text in `locales/{en,hi,mr}.json` (188 strings); `npm run check:i18n` (in CI) fails on a missing key, an empty value, a changed `{placeholder}` or hardcoded English in JSX |
| CASE-02 | Result screen: localized urgency banner, numbered action list, reasons with source chips, lab table with abnormal values highlighted, **Call 108** button on HIGH |

## Measurements (build container, **not** the reference hardware)

- Backend: **656 tests** pass on Python 3.13 and 3.10; ruff clean.
- Front end: lint, file-size and i18n checks and build clean (main bundle 121 kB gzip, budget 250 kB);
  Playwright 30 tests pass, including every urgency × language combination of the result screen, the lab
  table, and a check that no English word appears on a Hindi or Marathi result.
- Mutation checks (a change that must make a test fail, and does): removing the schema repair, a lenient
  schema, labs overwriting urgency, the final result ignoring the rules, and each rule of the gate.
- **Evaluation, rules only, on the 69 seed vignettes** (synthetic, **unreviewed**):

  | Rules | Sensitivity for HIGH (48 red-flag cases) | English | Hindi | Marathi | Under-triage | Over-triage |
  |---|---|---|---|---|---|---|
  | `red-flags-v2` (before) | 72.9 % | 81.2 % | 68.8 % | 68.8 % | 18.8 % | 17.4 % |
  | `red-flags-v3` (after) | 100 % | 100 % | 100 % | 100 % | 0 % | 17.4 % |

  The "after" row is a regression test, **not a clinical result**: the rules were extended while looking at
  these cases. The finding that matters is the "before" row: with the model offline the Hindi and Marathi
  sensitivity was about 69 %, and snakebite had no rule at all.

## Exit criteria

| Criterion | Status |
|---|---|
| Lab-extraction precision ≥ 0.95, recall ≥ 0.85 on 30 labelled reports | **Not measured.** No labelled reports exist here. The parser is tested on synthetic formats only; see below |
| QA-03 gate measured and reported | **Measured, and `NOT_EVALUABLE`**: 69 unreviewed vignettes, rules only. It cannot pass until clinicians review ≥ 300 cases and a run with the live model is made. It must pass by the end of Phase 5 |
| Provenance visible in the UI | Met (source chips on reasons; lab table from the report) |

## Found and fixed on the way

- Rules alone missed 13 of 48 red-flag seeds (above). Fixed in `red-flags-v3`; tests use sentences phrased
  differently from the seeds, and a benign list proves ordinary complaints stay quiet.
- Result text for a HIGH result caused by a critical lab still said "STANDARD — can be seen within 24 hours".
  The result now opens with a localized emergency alert naming the cause.
- Hindi and Marathi rules-only results were English text.
- The urgency banner's HIGH colour was nearly invisible against the background; a lab row with a value but
  no reference range was labelled *Normal*; the numbered action list showed no numbers.
- `datetime.UTC` (Python 3.11+) in the new report module broke the Python 3.10 suite.

## Deviations and open items

- **Clinician review is needed, and cannot be done here:** the critical-lab table is a **draft**; all Hindi and
  Marathi wording of the summary, reasons, rules-only text, banners and the new snakebite label needs a
  native-speaking clinician; the vignette set (QA-01, decision D10) needs ≥ 2 reviewers per case.
- **`LOCAL_GEMMA_NUM_CTX` defaults to 1024**, inherited from the baseline. The instructions alone use more
  than half of it, so report findings are the first thing dropped. It needs the Phase 0 benchmark on reference
  hardware; 4096 is the likely setting. Not changed without a measurement.
- **The LLM pass for lab lines the rules parser cannot read (PDF-03) is not built.** It needs the live model
  to validate against the anti-hallucination check; the rules parser and the check are in place.
- **Ollama constrained (JSON-schema) output is not used** — it cannot be tested without the model. The schema
  check and repair request do the work.
- **Visual regression** is DOM/text assertions, not pixel snapshots: the golden image depends on installed
  fonts and would be flaky across machines.
- **Compute-tier selector removed.** The auto/offline/online control did nothing (cloud inference is a PRD
  non-goal for 1.0). It is replaced by a static "on this device" badge. Product decision to confirm.
- The About page is not translated (documented exemption in the i18n check).
- Hindi/Marathi negation ("दर्द नहीं") and history ("पिताजी को स्ट्रोक हुआ था") are still not understood by the
  rules (FUS-05, Phase 5): they over-triage, never under-triage.
- PRD §14 (decisions D1–D13) was not in the document handed over; defaults were inferred. D8 (how the
  classifier and the model combine) is implemented as "the higher wins; the classifier decides when model
  confidence is low".
- SN-1 (Pillow on Python 3.10) from Phase 1 is still open; SPIKE-02 (Gemma image input) is still unanswered, so
  `ENABLE_IMAGING_ASSIST` stays off.
- The fairness widget stays hidden from the worker screen; IAM-03 (Phase 4) must also restrict the API endpoint.
