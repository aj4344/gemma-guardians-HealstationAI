# Phase 5 — Product workflow and polish

## Shipped

| Item | What |
|---|---|
| CASE-03 | **Referral slip**: a printable A4 PDF for the clinician at the hospital, in the worker's language and English: urgency, reasons with where each came from, advised actions, vital signs, abnormal lab values (critical first, old results marked), up to four de-identified scan thumbnails, who referred and to where. It is **previewed (counts only), confirmed and audited**; the symptom text, name, area and ABHA number are left out (a test checks the PDF bytes). No assessment, or none that finished and none a rule fired on, gives `409 NO_ASSESSMENT` (INV-3). Noto Sans and Noto Sans Devanagari are embedded and Devanagari is shaped with HarfBuzz |
| CASE-04 | **Follow-up**: the day to see the patient again and, later, the outcome (admitted, treated, referred on, died, unknown). Ending a visit with a follow-up set clears the screen but keeps the record, which returns on the home screen (overdue first). The day can never extend retention. Outcomes feed **quality figures with no case id, pseudonym, facility or place**; groups under 5 are hidden and no totals are given, so a hidden group cannot be found by subtraction |
| CASE-05 | **First aid while waiting**: 15 fixed guides in English, Hindi and Marathi shown after a HIGH result (what to do, what not to do, no doses, every guide names 108). Which guide comes first is decided only from the categories the deterministic rules matched. **Status: draft, `reviewed_by: null`, and the screen says so** |
| CASE-06, CASE-07 | A validated, versioned **facility list** replaces the 7-city table and the 37 named doctors with invented ratings and fees. A capability is true, false or *not known*, never shown as "yes"; unknown fields (rating, doctor, fee) make a file invalid; "verified" needs a date. The shipped list is an **unchecked prototype** and every result says so. `scripts/import_facilities.py` builds a list from a registry CSV/JSON |
| CASE-09 (lite) | Travel time is a labelled **estimate**; there is no dispatch and no booking (a test checks this). The invented "distance × 2 minutes" fallback is gone |
| FUS-04 | **Conflicts**: "just a mild cold" next to an oximeter reading of 78 % or a critical potassium in a report is shown as *information that does not agree*, naming the two sources. It is a note: the urgency is identical with or without it |
| FUS-05, AUD-06 | Hindi, Marathi and romanized negation ("सीने में दर्द नहीं है", "seene mein dard nahi hai"), remote or family history (a floor of MEDIUM with a reason, never LOW) and romanized speech keywords. Rules `red-flags-v4`. Every change leans toward caution |
| QA-04 | **Report a problem with this assessment**: a de-identified snapshot (whitelist of fields, scrubber for e-mail, links, dates, long numbers and the case's own identifiers) that the worker previews, can edit, and agrees to. Sealed with a store-level key so erasing the case does not destroy it; read by medical officers (not administrators, see open items); expires after 90 days |
| TTS-01 | The reply is spoken with the **device's own offline voice** when it has one for the language. A voice that is not local (`localService`) is never used: such a voice would send the reply text to a remote service (INV-5). The voice is found ahead of time and never awaited at submit (INV-1) |
| TTS-02 | Server-made speech is **sealed in the case store** and served only through the case (`/cases/{id}/assessments/{id}/speech`, range requests supported); erasing the case erases it. A test found that erasing did not remove it and that was fixed |
| FE-04 | **The app opens with no network.** A service worker keeps the app's own files (page, scripts, styles, icons) and nothing else; an `/api` response is never read from or written to a cache. Web manifest and icons make it installable. See "A finding" below |
| FE-05 | **WCAG 2.1 AA** checked with axe-core on every screen in the list below, in three languages and both themes; every control on a phone is at least 48 px; the page is never wider than the screen |
| FE-06 | First-load JavaScript is checked in CI against the 250 kB budget: **214.6 kB gzip** (entry 142.2 + vendor 72.4), CSS 0.4 kB. Upload previews load lazily |
| FE-07 | **168 unit tests** (Vitest and Testing Library) for the API client, speech, dialogs, the result screen and the worker's rules. Coverage of `src/api`, `src/lib` and `src/features/assessment`: statements 96.1 %, branches 91.0 %, functions 95.4 %, lines 97.4 % (thresholds 70/60/70/70) |

### Defects found by this phase's tests, and fixed

* **`frontend/src/lib/clipboard.js` was never committed** — the Python `lib/` ignore rule also matched `frontend/src/lib`.
  A fresh clone could not build the front end. The rule is now anchored to the repository root and a fresh clone was
  built, linted and tested. (The same kind of trap hid the new icons behind a `*.png` rule.)
* **An answer still in flight when a visit ended could appear on the screen afterwards** (PRIV-07). The consultation hook
  now stops after every wait once its visit has been aborted.
* **On a phone the header was wider than the screen**, so the page shrank to fit and a tap on the notice checkbox
  missed. The header now wraps and touch screens get 48 px controls.
* The theme button and the language `<select>` had no accessible name; the primary, success and danger colours were
  2.3–3.1:1 against white text (AA needs 4.5:1); the urgency was not announced to a screen reader (HIGH is now
  `role="alert"`); the About, Ayushman and emergency dialogs had no role, no labelled close button, no focus handling and
  no Escape (new `useDialog`); the Ayushman form's labels were not tied to its fields.

### A finding about service workers and privacy (PRIV-07)

With a worker in control, the erase that the page sends **as the tab closes** was lost: the existing test "closing the
page erases the visit" failed every time. The worker now tells the browser to send `/api` requests **straight to the
network** (static routing), and it **refuses to install** in a browser that cannot do that, so such a browser gets no
offline shell and works as before. The PRIV-07 storage tests used to assert "no cache at all"; they now assert that
only the shell's own files are cached and that no cached body contains the test's sentinel string (the PRD's FE-04
allows exactly this).

## Measurements (build container, **not** the reference hardware)

* Backend: **1384 tests** pass on Python 3.13 (and on Python 3.10: 1384 passed, 5 min 42 s); `ruff check` and `ruff format --check` clean. (Phase 4: 1014.)
* Front end: lint, file size (≤ 600 lines), i18n (310 strings × 3 languages) and build clean; **168 unit tests**; Playwright
  **111 tests** pass (Phase 4: 50), of which 16 are the accessibility audit and 6 the offline shell. A fresh clone of the
  branch builds, lints and passes the unit tests.
* **Accessibility** (axe-core, WCAG 2.1 A/AA, zero serious or critical findings): language screen; notice and intake in
  en/hi/mr; HIGH and MEDIUM result in en/hi/mr; dark theme (intake and HIGH result); location prompt; facility list;
  report-a-problem form; About and Ayushman dialogs; hub sign-in (with an error); PIN lock. Touch targets (48 px) and
  horizontal overflow are measured on a 390 px phone for the language, notice, intake and HIGH result screens only.
* **Mutation checks** (a change that must make a test fail, and does): worker rules 20 of 20 (a missing-offline fallback,
  `/api` allowed, queries allowed, `no-store` ignored, routing rule dropped or aimed elsewhere, install without routing
  support, …); front-end guards 21 of 21; spoken replies 15 of 16 (the survivor is an equivalent mutant: the
  assessment-id format check is repeated by the path pattern); earlier items as listed in their commits.
* Rules-only evaluation of the 69 seed vignettes (`python scripts/eval_triage.py --rules-only`): sensitivity(HIGH) 100 %,
  under-triage 0 %, language gap 0 pp, 0 invariant violations, over-triage 15.9 %. **This is a regression test, not a
  clinical claim** (see below).

## Exit criteria

| Criterion | Status |
|---|---|
| QA-03 gate **passes** | **Not evaluable.** The gate needs a clinician-reviewed set (≥ 300 vignettes, two reviewers each) and a live model. The 69 seed vignettes are unreviewed and the build container has no model. The gate says `NOT_EVALUABLE`; it was not forced to pass. This is a *blocker for release*, not a detail |
| Accessibility budget met | **Met for the screens listed above**, by an automated tool. A manual pass with a screen reader (TalkBack, NVDA) and a keyboard-only review were **not done** |
| Performance budget met | **Partly.** First-load JavaScript is 214.6 kB gzip of 250 and is enforced in CI. Time-to-interactive ≤ 4 s on a mid-range Android phone over Wi-Fi was **not measured** (no such device here) |
| Offline shell installable | Opens with no network in Chromium (tested). **An actual install on an Android phone was not tried**, and the shell needs https or `localhost` |
| CI green | **Not shown on GitHub.** The workflow runs on pull requests and on `main`; this branch has none (none was asked for), so the new CI steps (unit tests with coverage, bundle budget, the accessibility specs) ran here but **have not run in GitHub Actions** |

## Open items (need people, hardware or a decision)

* **QA-03 needs clinicians** (above), and the model must be available to measure the live path. PRD decision D10.
* **All Hindi and Marathi wording is a draft** for native-speaking clinicians: the referral slip, first aid, follow-up,
  facility notices, history reasons, conflict messages, the problem-report screen, the speech and dialog strings.
  The **first-aid text itself is an unreviewed draft** (`status: draft`, `reviewed_by: null`; the screen says so).
* The existing toxin rule does not recognise "swallowed kerosene"; recorded for the clinical reviewers, not widened here.
  Burns, drowning, choking, heat stroke and childbirth guides are reachable from the list only (no rule recognises
  them); a HIGH from vitals, labs or a scan gets no suggested guide.
* **The facility list is an unverified prototype** (36 facilities, 7 cities). The real registry import (ABDM Health
  Facility Registry, data.gov.in) and the optional online refresh were **not done**: this environment cannot reach them.
* "Father had a stroke" with no remote cue ("last year", "history of") stays HIGH — a **deliberate deviation** from the
  PRD wording, toward caution. The fallback classifier can make a history case HIGH (over-triage). The negation,
  history and romanized rules have not been reviewed by clinicians.
* **Problem reports are readable by medical officers and the device owner, not administrators** (administrators hold no
  clinical access, IAM-03) — a deviation from the PRD's "MO/admin". The scrubber cannot remove **names**; the worker
  must, and the screen says so. There is no screen for a medical officer to read outcome figures or problem reports (API only).
* The outcome table could in principle re-identify someone in a very small facility for a person who holds the database
  file (the API hides groups under 5; the stored rows do not).
* The referral slip leaves out symptom text, ABHA and area; it mixes the worker's language with English; it does not
  include photos other than scans.
* **The About page is English only** (the documented i18n exemption).
* **Browser speech was tested against a stubbed `speechSynthesis`**, and the server voice against a stand-in engine;
  neither a real browser with real local voices nor `pyttsx3` itself was exercised here. The v1 `/api/audio` plain-file
  path remains until v1 is removed.
* `LOCAL_GEMMA_NUM_CTX=1024` (default) leaves no room for report text; about 4096 is suggested after measuring.
  **SPIKE-02 (does `gemma4:e2b` read images?) is unanswered: `ENABLE_IMAGING_ASSIST` must stay off** until QA-05.
* PDF text extraction of Devanagari is lossy; DICOM 12-bit JPEG Extended is unsupported; Pillow advisory SN-1 applies on
  Python 3.10 ([security-notes.md](../security-notes.md)).
* CASE-08 (family SMS) is **not built**, by decision D7 (consent and legal review first; P2).
* Carried from Phase 4: the two-tablet TLS install is untested; the consent notice is a draft for counsel; the audit chain
  cannot show removal of the newest entries; a lock-out can be abused; the PIN is a convenience lock, not encryption;
  there is no account-management screen; uploads and recordings are accepted before consent; ClamAV was tested against a
  protocol stand-in; the 320 MB proxy limit was not conclusively exercised.
* The end-to-end servers log "FACILITIES_FILE is not set" (they use the prototype list on purpose).
