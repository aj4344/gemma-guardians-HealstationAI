# Phase 3 — Imaging (DICOM, CT, X-ray, photos)

## Shipped

| Item | What |
|---|---|
| IMGX-01 | A single `.dcm` file or a ZIP of a study. The ZIP is never extracted to disk: entries are streamed from the encrypted upload and refused for too many entries, too much expansion or too high a compression ratio (`ZIP_BOMB`), an absolute or `..` path or a symlink (`ZIP_PATH_TRAVERSAL`), or a nested archive |
| IMGX-02 | Read with `pydicom` (+ `pylibjpeg` OpenJPEG/libjpeg) **in a sandboxed child process** (CPU, memory, file-size limits); compressed transfer syntaxes decode, reports and radiotherapy objects are refused (`DICOM_UNSUPPORTED_SOP`) |
| IMGX-03 | De-identification **before anything else reads the data** (INV-7): the stored DICOM is *rebuilt from an allowlist* of technical attributes (not scrubbed), with per-case HMAC-derived UIDs, no dates (acquisition time only relative to the first image, decision D13) and no private tags. A self-check against PRD Appendix C runs on every file before it is stored (`DICOM_DEID_FAILED` otherwise) |
| IMGX-04 | Burned-in text: pictures that may carry it (ultrasound, secondary capture, radiographs, or a header saying so) are read by OCR, the text is blanked and re-read; if text may remain, or OCR is unavailable, the image is flagged `may_contain_identifying_text`: it can be looked at, but is never exported and never sent to a model |
| IMGX-05 | Series grouped and sorted, at most `MAX_KEY_SLICES` (16) key images per series (evenly spaced plus the most varied), kept as 16-bit pictures so a window can be chosen when looking |
| IMGX-06 | Viewer: window presets (CT brain 40/80, subdural 75/215, lung −600/1500, bone 400/1800, soft 50/400; auto and full range for everything), scrolling, no external viewer or CDN |
| IMGX-07 | De-identified export of a series as a ZIP (flagged images left out). The thumbnails in the referral PDF come with CASE-03 in Phase 5; the export's audit event comes with PRIV-08/IAM-05 in Phase 4 |
| IMG-03 | Photos are told apart from photographed reports by one OCR pass (≥ 25 words at mean confidence ≥ 50 → document). A photographed **lab report is read like a one-page PDF** (same lab table, critical-value floor, summaries; source `report:<id>:p1`) |
| IMG-04 | Blur (Laplacian variance), too dark/bright and low resolution produce a localized sentence per problem ("take it again in daylight"). Poor photos are kept; the advice never blocks an upload |
| IMGX-08, IMGX-09 | **AI observations on scans and clinical photos — built, off by default** (`ENABLE_IMAGING_ASSIST`, decision D3). See below |
| QA-05 (plan) | `eval/imaging/README.md` (what must be shown, how, who signs), `healstation/evaluation/imaging.py` (sensitivity/specificity per flag with 95 % Wilson intervals; sets no pass mark) and a sign-off template. The API reports `validated: false` and the server logs a warning at start-up until `eval/imaging/signoff.json` exists |

### The imaging assist, in one place

* **Off:** no job is queued and no model call is made for a picture — a test replaces the model call with one that
  fails the test if reached.
* **On:** one job per finished clinical photo or scan, on the model's queue. A scan contributes at most
  `IMAGING_ASSIST_MAX_IMAGES` (4) evenly spread, de-identified key images in their default window, at most
  `IMAGING_ASSIST_IMAGE_EDGE_PX` (896) on the longest side. Never sent: flagged images, photographed reports,
  photos whose kind could not be told.
* **Describe and flag only.** Fixed reply schema; an unfamiliar flag becomes `other`; an unusable reply is
  corrected once, then dropped (no observation — never "looks fine"). A flag can only **raise** the assessment:
  `possible_bleed`, `possible_pneumothorax`, `mass_effect` → HIGH; `possible_fracture`, `other` → MEDIUM.
  Property test: adding any flags never lowers the urgency.
* **INV-10:** every observation, flag reason, API item and UI panel carries "AI observations — not a diagnosis —
  requires clinician/radiologist review" in the worker's language; the page stops saying "the AI does not look at
  photos" once the assist is on, and says the assist is not validated.
* Observation text is model output about a patient: stored encrypted with the case, scrubbed from logs (test with a
  sentinel), deleted with the upload.

## Measurements (build container, **not** the reference hardware)

- Backend: **841 tests** pass on Python 3.13 and on Python 3.10; ruff clean.
- Front end: lint, file-size (≤ 600 lines) and i18n checks (211 strings × 3 languages) clean; main bundle 125 kB gzip
  (budget 250 kB); Playwright **39 tests** pass, including: a photo with advice in English and Hindi, a photographed
  report making a mild complaint HIGH, a CT study shown de-identified with windows and scrolling, and the assist
  display (flag chip, label per language, "still being read").
- **Public corpus:** pydicom's bundled real-vendor files (78; CT, MR, US, secondary capture, RLE, JPEG, JPEG-LS,
  JPEG 2000, big-endian, damaged, SR, RT) go through the pipeline: every file is read or refused with a reason, none
  crashes, reports and radiotherapy objects are refused, and for every kept image the Appendix C check passes and no
  identity string from the original (patient, ID, institution, physicians, accession…) survives in the file or its
  metadata (`tests/test_dicom_corpus.py`).
- **CT budget:** 300 slices of 512 × 512 → 16 key images in **1.5 s**, peak 219 MB (4 cores). This is *synthetic,
  smooth* data in a ZIP of 1.2 MB: real slices are noisier and JPEG 2000-compressed series decode far more slowly.
  Re-measure with a real study on the reference hardware.
- Hostile corpus additions: zip bomb, 60 000-entry end-of-directory, path traversal, nested ZIP, report-only
  archive, 900-megapixel header, truncated pixel data, burned-in text. All end in a reason code within limits.
- Mutation checks (a change that must make a test fail, and does): de-identifier copying the patient name, the
  Appendix C self-check disabled, burned-in detection disabled, the filename safety check disabled, the ratio check
  disabled, viewer presets ignored, export including flagged images, the assist enabled when the flag is off, flagged
  images allowed through to the model, photographed reports sent to the model, picture flags replacing instead of
  raising the urgency, the INV-10 label dropped, observations doubling when a picture is read again.
- Classifier on synthetic photos: 24/24 (documents 71 words at confidence ≈ 94; clinical photos 0–44 words at ≤ 62).

## Exit criteria

| Criterion | Status |
|---|---|
| De-identification tag-scan passes on a public DICOM test corpus | **Met** (pydicom's bundled corpus, above). A larger corpus (TCIA, RSNA) was not reachable from the build container |
| CT key slices within budget | **Met on synthetic data**; real-study/reference-hardware timing **open** |
| Flag-off path makes zero model calls for images | **Met** (tested) |
| QA-05 validation plan written | **Met**; execution is **open** |
| All Phase 3 tests pass on Python 3.10 and 3.13 | **Met** (841 each) |

## Open items (need people, hardware or a decision)

- **SPIKE-02 is unanswered:** nobody has run `gemma4:e2b` on an image. Image size (896 px), the context a picture
  needs (`MIN_VISION_CONTEXT` 4096) and JSON-mode reliability are assumptions, flagged in `vision/client.py`.
  **`ENABLE_IMAGING_ASSIST` must stay off** until QA-05 is done.
- **Clinician review:** the flag-to-urgency table (`vision/flags.py`, draft), the vision prompts, and the Hindi/Marathi
  wording of the label, flag names, photo advice (`QUALITY_MESSAGES`), scan-viewer strings and the new
  "files assisted / not analysed" notes.
- **Photo classifier accuracy** is measured on synthetic photos only; the PRD's ≥ 90 % on real phone photos is
  unmeasured. With no OCR installed every photo is "unknown" — not read as a report, and not shown to the model.
- **Burned-in text cleaning is best effort** (OCR cannot prove there is no text). That is why uncertain images are
  flagged, kept out of exports and out of the model, rather than passed on.
- DICOM 12-bit JPEG Extended is unsupported (`DICOM_UNSUPPORTED_SYNTAX`).
- A head CT is shown to the model in its default (brain) window only; a thin subdural may need the subdural window.
  A study contributes at most 4 images; a small finding between them is invisible to the assist.
- The model is asked in English; observation text is shown as written.
- A photo still being read by the assist counts toward the "a report is still being read" notice (conservative).
- The Pillow advisory SN-1 (Python 3.10) is unchanged: the assist only re-opens images the server itself produced.
- Referral-PDF thumbnails (IMGX-07) come with CASE-03; the audit event for exports with PRIV-08/IAM-05.
- Carried from earlier phases: the critical-lab table awaits clinician approval; `LOCAL_GEMMA_NUM_CTX=1024` leaves
  no room for report context (4096 recommended after benchmarking); lab-extraction precision/recall on real reports
  is unmeasured; QA-01 needs ≥ 300 clinician-reviewed vignettes (the gate is `NOT_EVALUABLE` by design until then);
  the fairness endpoint must be restricted in Phase 4 (IAM-03).
