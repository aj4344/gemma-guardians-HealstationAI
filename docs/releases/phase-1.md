# Phase 1 — Safe ingestion core ("no leak, no burst")

## Shipped

| Item | What |
|---|---|
| PRIV-01, CASE-01 | Encrypted case store: SQLite (WAL, `secure_delete`) + Alembic; KEK → per-case key → per-blob key; chunked AES-256-GCM blobs (`HSE1`); crypto-shred on erase ([ADR-001](../adr/ADR-001-storage-and-encryption.md)) |
| ING-01..07, ING-09 | Streaming multipart uploads, per-type limits enforced while streaming, encrypted quarantine, magic-byte detection (declared-type mismatch and polyglots rejected), status API, delete, keyed de-duplication, startup/hourly sweeper |
| RES-01..05 | Emergency fast path (no model, no queue), persistent job queue with per-resource pools, back-pressure (`429` + `Retry-After`), per-type timeouts with partial results, storage quota and free-disk guard |
| AUD-01..05 | PyAV decode to 16 kHz mono with duration checks on header *and* decoded samples; faster-whisper with confidence and language-mismatch flags; transcript confirmation; red-flag check on the transcript |
| IMG-01, IMG-02 | Decompression-bomb guard, restricted decoders, EXIF/GPS/XMP/ICC stripped, ≤ 2048 px, original deleted |
| PRIV-02, PRIV-03, PRIV-04, PRIV-07 | Retention and expiry, crypto-shred erase, log redaction at record creation, browser hygiene |
| API-01..04, RES-06 | `/api/v2` with one error envelope, request IDs, security headers, `Idempotency-Key`, SSE job events, `/health/live` and `/health/ready`; v1 kept and deprecated |
| FE-01 | `App.jsx` 2,900 → 237 lines; features split into hooks and components; largest source file 565 lines (`npm run check:size` in CI) |
| FE-03 | Voice and uploads on v2: per-file progress and stage cards, localized reason-coded rejections, retry/remove/cancel, camera capture, editable and confirmable transcript, emergency banner shown above the progress overlay |
| OPS-03, OPS-04 | Hash-pinned lockfiles incl. Pillow, PyAV; CI adds the Playwright job and the file-size check |

## Measurements (build container, **not** the reference hardware)

- Backend: 312 tests pass on Python 3.10 and 3.13; ruff clean; `pip-audit` clean on 3.13 (see SN-1 for 3.10).
- Front end: 19 Playwright tests pass against the real backend; lint, build and `npm audit` clean.
  Main bundle 387 kB (113 kB gzip), budget 250 kB gzip.
- Load test, 20 virtual tablets for 30 s ([benchmarks](../benchmarks.md#phase-1-load-test-2026-12-19-build-container)):
  5,715 requests, 0 unacceptable responses, 0 transport errors, fast path p95 162 ms (budget 300 ms), API
  RSS peak 196 MB (budget 1.5 GB), 0 case files left behind.
- Hostile corpus (zip/PDF/image bombs, polyglots, truncated files, traversal names) is rejected with the
  right reason code and leaves nothing on disk.
- Log hygiene: a sentinel symptom injected through every endpoint that accepts patient content (v1 and v2:
  consultation, transcription, emergency triage, cases, assess, jobs, uploads, transcripts, failures,
  validation errors, unhandled errors) never appears in captured logs or error bodies.
- Browser hygiene: after a full visit `localStorage`, `sessionStorage`, IndexedDB, Cache Storage, service
  workers and cookies are empty; **End visit & erase**, 15 idle minutes and closing the page each leave the
  case unreadable (`404`) on the server.

## Exit criteria

| Criterion | Status |
|---|---|
| Load test (2× Mode B load + hostile corpus) with zero crashes/OOM | Met on the build container; **repeat on reference hardware** |
| PHI sentinel test passes | Met for the patient-content endpoints listed above |
| Front end uses v2 for voice and uploads | Met (assessment too). Hospital/doctor search and emergency triage still call v1 until Phase 5 |

## Found and fixed on the way

These were real defects, each with a regression test that fails on the old code:

- A queue slot leaked when a case was erased with queued or running jobs (depth stayed at its limit).
- A truncated multipart upload was accepted as complete.
- `BlobWriter` could commit a truncated blob from `__del__`.
- A failed job could be observed as terminal before its failure hook had run.
- Log redaction missed a partial quote of the text in a traceback and the first 500 response.
- `/health/ready` returned 500 when one sub-check misbehaved.
- The red-flag rule missed 7 of 10 everyday phrasings of chest pain, breathlessness and similar (rules
  `red-flags-v2`); Hindi/Marathi negation was deliberately **not** added (needs clinician review, FUS-05).
- The old UI silently dropped typed text when a recording existed, kept the vital-sign field after "reset",
  showed "Local AI ready" with no model, and promised "better analysis" from uploaded files.
- The lockfile lacked Pillow (CI would have failed) and pinned a yanked PyAV release; three packages with
  advisories were upgraded.

## Deviations and open items

- **Not reference hardware.** All timings above come from the build container. Gemma and Whisper weights are
  unreachable from it, so assessments ran on the rules path and voice jobs end `STT_UNAVAILABLE`; the
  transcript flow is covered by stubbed job results, the backend by fake STT. SPIKE-02 (Gemma image input)
  is still unanswered; `ENABLE_IMAGING_ASSIST` must stay off.
- **SN-1 needs a decision** ([security notes](../security-notes.md)): on Python 3.10 the lock resolves to
  Pillow 12.3.0, which has 42 advisories fixed only in Pillow 13 (Python ≥ 3.11). Mitigated by limiting the
  decoders Pillow may try; the clean fix is requiring Python ≥ 3.11 (3.10 is end-of-life) or decoding images
  in a sandboxed subprocess.
- **PDF and DICOM uploads are refused** (`UNSUPPORTED_TYPE`) until Phases 2 and 3. Photos are stored with the
  visit but **not read by the AI**; the UI says so.
- **The compute-mode selector (auto/offline/online) has no effect.** The server has no online tier (a PRD
  non-goal for 1.0) and never did. It should be removed or built; product decision.
- The urgency banner, loading overlay and several badges are still English-only (FE-02, Phase 2).
- Fairness/quality metrics are no longer returned to the worker's screen (IAM-03 says clinicians and
  administrators only); the widget returns with Phase 4.
- One unexplained single failure was seen once in about fourteen full-suite runs on Python 3.10 and could
  not be reproduced; it is being watched, not closed.
- Mid-phase the build container was replaced and two unpushed pieces of work (the audio/image commit and
  the sweeper) were lost and rebuilt from the PRD; everything shipped here is committed and pushed.
