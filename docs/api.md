# HealStation AI — HTTP API

The running server publishes the authoritative OpenAPI schema at `/openapi.json` and interactive docs at
`/docs`. This page explains the endpoints in prose.

- **`/api/v2`** — the current API (cases, streaming uploads, jobs). Added in Phase 1; documented below as
  it lands.
- **`/api` (v1)** — the original endpoints. They keep working, are marked deprecated, and will be removed
  in release 1.1 once the UI has moved to v2.

## Version 2

All v2 errors use one envelope and a reason code (PRD Appendix B); the message is already in the
language from `Accept-Language` (`en`, `hi` or `mr`):

```json
{"error": {"code": "FILE_TOO_LARGE", "message_localized": "...", "retryable": false}, "request_id": "..."}
```

Every response carries `X-Request-ID`; every `/api` response is `Cache-Control: no-store`.

### Signing in, roles and the audit log (Mode B)

A single-device installation (`DEPLOYMENT_MODE=single`) has no accounts: the person at the device is the only
user and every request runs as `local`. A PHC hub (`DEPLOYMENT_MODE=hub`) requires signing in. The first
administrator is created on the server, with no default account:
`python -m healstation.cli create-admin --username <name>` (the password is typed at a prompt, or sent on
standard input with `--password-stdin`; never as an argument). Operating notes: [mode-b.md](mode-b.md).

| Endpoint | Who | Notes |
|---|---|---|
| `POST /api/v2/auth/login` `{username, password}` | anyone | Sets the `hs_session` cookie (HttpOnly, SameSite=Strict, Secure); returns `{user, csrf_token}`. |
| `GET /api/v2/auth/me` | anyone | `{mode, login_required, authenticated, user, csrf_token, idle_timeout_s}` — what the sign-in screen needs. |
| `POST /api/v2/auth/logout` | signed in | Ends the session. |
| `POST /api/v2/auth/unlock` `{pin}` / `POST …/lock` | single device with a PIN | See below. |
| `POST /api/v2/auth/password` `{current_password, new_password}` | signed in | Ends every session of the account. |
| `GET/POST /api/v2/admin/users`, `PATCH …/{id}`, `POST …/{id}/unlock` | admin | Accounts. The last active admin cannot be disabled or demoted. |
| `GET /api/v2/admin/audit`, `GET …/audit/verify` | admin | The audit log and a check of its hash chain. |
| `GET /api/v2/quality/fairness` | medical officer, admin | De-identified parity figures. |

**Roles.** `health_worker` opens the cases they created. `medical_officer` also opens every case of their
facility. `admin` manages accounts and settings but is refused every clinical endpoint (`403 FORBIDDEN`).
A case someone may not open answers `404 NOT_FOUND`, exactly as a case that does not exist. Every `/api`
path that no rule lists is refused, so a new endpoint is closed until `healstation/security/policy.py`
names it.

**Sessions.** Server-side; only the SHA-256 of the cookie is stored. They end after `SESSION_IDLE_MINUTES`
without activity (15) and after `SESSION_ABSOLUTE_HOURS` (12) regardless, on sign-out, when the account is
disabled, demoted or changes password. Every request that changes something must send the session's token
in `X-CSRF-Token` (`403 CSRF_FAILED` otherwise). `LOGIN_MAX_ATTEMPTS` (5) wrong passwords in a row lock an
account for `LOGIN_LOCKOUT_MINUTES` (`423 ACCOUNT_LOCKED`, with `Retry-After`); an invented username locks the
same way, so the answers do not reveal which accounts exist. The server also accepts at most
`LOGIN_RATE_PER_MINUTE` sign-in attempts a minute overall (`429 RATE_LIMITED`).

**Audit log.** Append-only (the database refuses `UPDATE` and `DELETE`) and hash-chained with a key derived
from the key-encryption key. It records who, which role, which action (`case.create`, `case.view`,
`case.assess`, `case.erase`, `attachment.upload`, `export.imaging`, `user.login`, `user.update`, …), which
object (`case:<id>`) and the outcome; refused attempts by signed-in users are recorded as `denied`. It never
holds symptoms, transcripts, file names or any text a person typed, and failed sign-ins record no username.
Strangers who are not signed in write nothing, so they cannot fill it. Removing only the newest entries is not
visible to the chain: note the `head` and `checked` that `audit/verify` returns.

**Device PIN (single device, optional).** `python -m healstation.cli set-pin` makes the app ask for a 4–8 digit
PIN (`clear-pin` removes it). Until `POST /api/v2/auth/unlock` succeeds every `/api` request is `401`, except
`/auth/me`, `/auth/unlock` and `/health/live`; the web app's own files still load so the lock screen can show.
Unlocking opens a device session with the same cookie and CSRF rules as an account, locks again after
`DEVICE_LOCK_IDLE_MINUTES` (5) without use or on `POST /auth/lock`, and wrong PINs lock it like wrong passwords
do. The PIN keeps casual users off a shared device; it is **not encryption** — use full-disk encryption on
the device for that. Changing or clearing the PIN ends every unlocked session.

### Retrying safely: `Idempotency-Key`

Send `Idempotency-Key: <8–64 characters of A–Z a–z 0–9 _ ->` (a fresh random value per action) on any POST that
creates something: a case, an assessment, an upload. If the connection drops and you send the same request
again with the same key, you get the **first response back** (`Idempotent-Replay: true`) instead of a second
case, assessment or file.

| Situation | Result |
|---|---|
| Same key, same request | the stored response, `Idempotent-Replay: true` |
| Same key, different request body | `409 IDEMPOTENCY_CONFLICT` |
| Same key while the first request is still running | `409 REQUEST_IN_PROGRESS` with `Retry-After` — wait, do not resend |
| First request failed, or was refused as retryable (`429`) | the key is released; the retry runs normally |
| Malformed key | `400 INVALID_IDEMPOTENCY_KEY` |

Keys are scoped to their case and expire after a day or with the case. For uploads the request body is not
compared (its multipart boundary changes on every attempt), so use a **new key for each different file**.

### Cases

| Method | Path | Result |
|---|---|---|
| POST | `/api/v2/cases` | `201 {case_id, pseudonym, language, created_at, expires_at}` |
| GET | `/api/v2/cases/{case_id}` | the case, including decrypted `area` and `abha_number` |
| DELETE | `/api/v2/cases/{case_id}` | `204` — ends the visit and erases everything (crypto-shred) |

Create body (all optional): `{"language": "en|hi|mr", "age": 0-130, "sex": "female|male|other|unknown",
"area": "≤120 chars", "abha_number": "14 digits"}`. Cases expire after `CASE_RETENTION_DAYS`.

### A patient's own data: preview, export, erase (PRIV-06, PRIV-08)

| Method | Path | Result |
|---|---|---|
| GET | `/api/v2/cases/{case_id}/export/preview` | counts of what an export would hold: `{format, pseudonym, contains{…}, not_included[]}` — no clinical content, not audited as an export |
| POST | `/api/v2/cases/{case_id}/export` | body `{"confirm": true}` (anything else is `422`) → the case as one JSON file, `Content-Disposition: attachment`, audited as `export.case` |
| DELETE | `/api/v2/cases/{case_id}` | erasure on request (audited as `case.erase`) |

The file holds the case record, consents, assessments and what was read from reports and recordings, with a
`watermark` (case pseudonym and time). It does not hold original uploads (deleted once read) or image files; the
de-identified scan export (`…/imaging/{series}/export`) carries those, with the pseudonym and time in its
`README.txt`. Nothing is exported unless a signed-in person with access to the case asks, after the preview; the web
app shows the preview and a confirmation before it saves anything. Each export, and each refused attempt, is an
audit entry (who, which case, when; never content).

### Notice and consent (PRIV-05)

| Method | Path | Result |
|---|---|---|
| GET | `/api/v2/consent/notice?language=en\|hi\|mr` | `{version, language, reviewed, title, points[{heading, text}], agreement}` — the text to read to the patient, with this installation's retention period filled in |
| POST | `/api/v2/cases/{case_id}/consent` | `201 {method, notice_version, language, at}` — body `{"method": "verbal_recorded" \| "signed", "notice_version": "<version>", "language"?}` |
| GET | `/api/v2/cases/{case_id}/consent` | `{status: "recorded" \| "emergency_exception" \| "missing", current_notice_version, consents[]}` |

`reviewed` is `false` until counsel and native-speaking clinicians have approved the wording (PRD D7); the app
shows the notice as a draft until then. A consent for an old `notice_version` is refused with `NOTICE_OUTDATED`
(409): the notice changed, so it has to be read again. `emergency_exception` cannot be recorded by a client.

### Follow-ups and outcomes (CASE-04)

| Method | Path | Description |
|---|---|---|
| PUT | `/api/v2/cases/{id}/follow-up` | `{"follow_up_on": "YYYY-MM-DD" \| null}` → `{follow_up_on, outcome, outcome_at, earliest, latest}`. The day must be between today (India time) and the day the record is deleted, else `422 FOLLOW_UP_DATE_INVALID`. `null` removes it. Audit action `followup.set` |
| PUT | `/api/v2/cases/{id}/outcome` | `{"outcome": "admitted" \| "treated" \| "referred_on" \| "died" \| "unknown"}`. Takes the case off the due list and writes the de-identified figure row. Can be corrected by sending another. Audit action `outcome.record` (the audit entry never says what the outcome was) |
| GET | `/api/v2/follow-ups` | The follow-ups waiting for an outcome that the caller may open (a worker their own, a medical officer their facility's, an admin none), overdue first: `case_id, pseudonym, age, sex, area, urgency, follow_up_on, overdue, expires_at`. No symptoms, results or notes. `urgency` is the highest any assessment gave, `null` if nobody rated the patient |
| GET | `/api/v2/quality/outcomes` | Medical officers and admins: counts of outcomes by urgency (`high`, `medium`, `low`, `unrated`), plus `waiting_for_outcome` and `overdue`. Any group smaller than `min_group_size` (5) is `null`, and there are no row totals, so a hidden group cannot be found by subtraction. These are raw counts for a clinician to read, not an under-triage rate |

* **The record is never kept longer than usual.** A follow-up day cannot be later than the record's expiry
  (`CASE_RETENTION_DAYS`: 7 days on one device, 30 on a PHC hub). A follow-up does not extend retention.
* **What survives erasure.** Recording an outcome writes one row to `outcome_stats`: urgency, outcome, an age band
  (`0-4, 5-14, 15-44, 45-59, 60+`), sex, language and the ISO week. It has no case id, pseudonym, facility or place.
  The case row holds the only pointer to it, and erasing the case clears that pointer, so the row can no longer be tied
  to anyone. Rows are deleted after `OUTCOME_STATS_RETENTION_DAYS` (default 365). A very small facility could still
  be re-identified from a rare combination in the raw table by someone with the database file; the API hides small groups.
* **Screen behaviour.** "End visit & erase" always erases. With a follow-up set, "End visit, keep for follow-up",
  "Start new consultation", signing out and the 15-minute idle clear all clear the screen and keep the record; closing
  the page does not erase it either. Without a follow-up everything erases as before.

### Report a problem with an assessment (QA-04)

A worker who thinks an assessment is wrong can say so. The server keeps a **scrubbed, sealed snapshot** of what was
asked and answered, for a medical officer to review. Nothing leaves the device.

| Method | Path | Description |
|---|---|---|
| POST | `/api/v2/cases/{id}/assessments/{aid}/problem-report/preview` | `{"symptoms": "...", "note": "..."}` → `{snapshot, kept_days}`: exactly what would be kept, with identifiers removed, so the worker can take out names. Stores nothing |
| POST | `/api/v2/cases/{id}/assessments/{aid}/problem-report` | `{"category": "urgency_too_low" \| "urgency_too_high" \| "reasons_wrong" \| "language_wrong" \| "other", "symptoms": "...", "note": "..."}` → `201 {report_id, kept_days}`. Audit action `problem_report.create` |
| GET | `/api/v2/quality/problem-reports` | Medical officers only: `{retention_days, count, reports: [{report_id, created_on, category, snapshot}]}`. Audit `problem_report.view` |
| GET | `/api/v2/quality/problem-reports/export` | The same as a downloadable JSON file. Audit `problem_report.export` |
| DELETE | `/api/v2/quality/problem-reports/{report_id}` | Medical officers only. Audit `problem_report.delete` |

* **What is kept.** The symptom text (as the worker left it), vitals, language, an age band and sex, and the
  assessment's outputs: urgency, rules fired, reasons with generic sources (`report:p1`, never an attachment id),
  actions, conflicts, the response text, and the versions that produced it (QA-06). It is built from a whitelist.
* **What is not.** No case id, assessment id, pseudonym, exact age, area, ABHA number, file name, facility or user.
  Phone, ABHA and Aadhaar-length numbers, dates, e-mail addresses and links are removed by rule, as are this case's own
  identifiers. **Names cannot be found by rule**, so the worker sees the text first and the screen asks them to take
  out any name or place. The audit entry names the report, never its content.
* **Encryption and life.** Sealed with a store-level key (not a case key, so erasing the case does not destroy it),
  deleted after `PROBLEM_REPORT_RETENTION_DAYS` (default 90) by the sweeper.
* **Who reads them.** Medical officers (and the device owner on a single device). **An admin does not**: the snapshots
  hold symptom text, and an admin opens no patient content (IAM-03). The PRD's "MO/admin" is read with that rule.

### First aid while waiting (CASE-05)

Fixed guidance for the person with the patient until help arrives. The text is the same for every patient: nothing is
generated, stored or sent about anyone.

| Method | Path | Description |
|---|---|---|
| GET | `/api/v2/first-aid?language=en\|hi\|mr` | The whole library: `version`, `status`, `reviewed`, `reviewed_by`, `reviewed_on`, `emergency_number` and `guides[]` (`id`, `title`, `steps[]`, `avoid[]`). Any signed-in person; holds no patient data |
| GET | `/api/v2/cases/{id}/first-aid` | `{assessment_id, urgency, suggested[]}`: guide ids for the case's latest assessment. `suggested` is empty unless the final urgency is HIGH. `409 NO_ASSESSMENT` before any assessment |

* **A draft until a clinician is named.** `healstation/firstaid/first_aid.yaml` carries `status: draft` and
  `reviewed_by: null`. The API reports `reviewed: false` and the screen shows "draft guidance" until a reviewer's name
  and date are recorded *and* the status is changed to `reviewed`. The Hindi and Marathi text has not been checked by a
  native-speaking clinician either.
* **Which guide comes first** is decided only by the categories the deterministic safety rules matched (heart, stroke,
  breathing, severe bleeding, injury, unconscious, seizure, allergic reaction, snakebite, and poisoning for the three
  toxin lanes). Nothing is inferred from the symptom text again, by a model or otherwise. A HIGH result that came from
  vital signs, a lab value or a scan has no recognised type and gets no suggestion (the full list is still one tap
  away). Self-harm has no guide on purpose: the emergency block already says not to leave the person alone and gives
  the helpline.
* Burns, drowning, choking, heat stroke and childbirth have guides but no safety rule recognises them yet, so they are
  reached from the full list only.
* No guide gives a medicine dose, and every one starts from calling 108 (both are tested).

### Referral slip (CASE-03)

A printable A4 PDF for the clinician who receives the patient. Like every export it is an explicit, previewed and
audited action (INV-5, PRIV-08): nothing is made until the person has seen what it holds and confirmed.

| Method | Path | Description |
|---|---|---|
| GET | `/api/v2/cases/{id}/referral/preview` | What the slip would hold, as counts (`reasons`, `actions`, `vital_signs`, `abnormal_lab_values`, `scan_images`), `complete` (false while the full AI assessment is unfinished), `referred_by` and `left_out`. No clinical content. Optional `assessment_id` and `language` |
| POST | `/api/v2/cases/{id}/referral` | `{"confirm": true, "destination"?: "<facility, ≤ 120 characters>", "assessment_id"?, "language"?}` → `application/pdf` (`referral-<pseudonym>.pdf`). Audit action `referral.export` |

* **Fields on the slip, and no others:** case pseudonym, age and sex, time (India time), urgency, reasons with where each
  came from (typed, voice, vitals, report page, safety rules, AI assessment, AI picture reading), vital signs, abnormal
  lab values (critical first, old results marked), advised actions, de-identified scan thumbnails (at most 4; images that
  may carry identifying text are never used), who referred and to where. **Not** on it: the symptom text, the name, the
  area, the ABHA number. There is a line to write the name by hand and a line for what was given before transfer.
* Labels are printed in the worker's language and then in English (`hi`, `mr` have shaped Devanagari and the fonts are
  embedded). Reasons and actions are printed as the assessment stored them, in the language it was made in.
* The latest assessment is used unless `assessment_id` names another. If its full assessment has not finished the slip
  says so and shows the safety rules' result only. **No assessment, or an assessment in which no rule fired and nothing
  finished, gives `409 NO_ASSESSMENT`** — an unassessed patient is never given a slip that rates them (INV-3).
* If any reason came from the AI's reading of a picture, the slip carries the INV-10 label
  "AI observations — not a diagnosis — requires clinician/radiologist review".
* The footer of every page carries the case pseudonym, the time and the application and model versions (PRIV-08).
* Medical officers and health workers can make a slip for cases they may open; administrators cannot (403).

### Attachments

`POST /api/v2/cases/{case_id}/attachments` — `multipart/form-data` with exactly one file part. Accepted:
JPEG, PNG, WebP, HEIC photos, PDF reports and scans (one `.dcm` file or a ZIP of a study). The type is detected
from the bytes; the client's MIME type and extension must agree with it.

With `ENABLE_MALWARE_SCAN` (hubs; [docs/mode-b.md](mode-b.md)) every file is also streamed to a ClamAV daemon on the same machine
before it is read: an infected file ends `REJECTED` with `MALWARE_DETECTED`, and a file the scanner could not check
with `MALWARE_SCAN_FAILED` (retryable) — never accepted unscanned unless `MALWARE_SCAN_FAIL_OPEN` is set.

A **scan** is read in a sandboxed child process (CPU, memory and file-size limits). A ZIP is never extracted to disk:
entries are streamed from the encrypted upload and refused if the archive lists too many entries, expands past the
size or compression-ratio limits (`ZIP_BOMB`), holds an absolute or `..` path or a symlink (`ZIP_PATH_TRAVERSAL`),
or contains another archive (`UNSUPPORTED_TYPE`). Images are grouped by series; at most `MAX_KEY_SLICES` key images
per series (evenly spaced, plus the most varied slices) and `MAX_DICOM_SERIES` series are kept. Everything stored is
**de-identified first** (INV-7): the stored DICOM files are rebuilt from an allowlist of technical attributes, with
new UIDs derived per case, no dates (acquisition time is kept only relative to the first image) and no private
tags, and are checked against PRD Appendix C before they are written (`DICOM_DEID_FAILED` otherwise). Pictures that
may carry text burned into the pixels (ultrasound, secondary capture, radiographs, or a header saying so) are read by
OCR, the text is blanked and the result read again; if text may remain, or OCR is unavailable, the image is flagged
`may_contain_identifying_text` and is kept out of exports. The status `summary` is `{type: "scan", series: [{index,
modality, body_part, images_in_series, key_images}], files_read, skipped_non_image, skipped_unreadable,
series_not_shown, images_cleaned, images_flagged}`. The original upload is deleted when processing ends. Processing
can end `REJECTED` with `ZIP_BOMB`, `ZIP_PATH_TRAVERSAL`, `DICOM_UNSUPPORTED_SOP` (a report or other non-image),
`DICOM_UNSUPPORTED_SYNTAX` (an unsupported compression), `IMAGE_TOO_LARGE`, `CORRUPT_FILE` or `DICOM_DEID_FAILED`.

A PDF is parsed in a sandboxed child process and each page is read from its text layer, or by OCR when it is a
scan. Its status `summary` is `{type: "report", pages, text_pages, ocr_pages, ocr_confidence,
low_confidence_pages, not_processed_pages, empty_pages}`. Processing can end `REJECTED` with `PDF_ENCRYPTED`,
`PDF_TOO_MANY_PAGES` or `PDF_UNREADABLE`.

A **photo** is re-encoded without any metadata (EXIF, GPS, XMP) and checked for quality; the original is deleted.
It is then sorted into a *document* (a photographed lab report or prescription: many words read by OCR at good
confidence) or a *clinical* photo (a wound, rash or eye). A document is read like a one-page PDF: its lab values enter
the visit with the source `report:<attachment_id>:p1`, a critical value raises the assessment, and the summary has
the PDF keys above (`pages: 1`, `ocr_pages: 1`, `ocr_confidence`, `lab_values`, `abnormal_values`, `report_date`, …).
A clinical photo is **not analysed** while `ENABLE_IMAGING_ASSIST` is off. Every photo's summary also carries
`photo_kind` (`document`, `clinical` or `unknown` when OCR is unavailable) and `quality_issues`, a subset of `blurry`,
`too_dark`, `too_bright` and `low_resolution`; the status response adds `quality_messages`, one localized sentence
per issue ("The photo looks blurry — hold the phone still and take it again."), in the language of the visit. Poor
photos are still kept: the advice is for the worker, it never blocks an upload.

- `202` `{attachment_id, kind, stage: "QUARANTINED", ...}` — processing continues in the background.
- `200` with `"duplicate": true` — the same file was already attached to this case.
- `413 FILE_TOO_LARGE`, `415 UNSUPPORTED_TYPE | TYPE_MISMATCH | POLYGLOT_FILE`, `409 TOO_MANY_ATTACHMENTS`,
  `507 STORAGE_FULL`, `400 EMPTY_FILE | NO_FILE | MULTIPLE_FILES` — nothing is kept.

### Picture reading by the AI (`ENABLE_IMAGING_ASSIST`, off by default)

Neither the model nor this product has been validated for reading CT, X-ray or clinical photos (PRD QA-05; SPIKE-02
is open), so this is **off**: with it off no job is queued and no model call is ever made for a picture. Switched on
(and logged as unvalidated at start-up), each finished clinical photo and each finished scan is read by a job on the
model's queue: a photo goes as one picture; a scan as at most `IMAGING_ASSIST_MAX_IMAGES` evenly spread, already
de-identified key images in their default window, at most `IMAGING_ASSIST_IMAGE_EDGE_PX` on the longest side. Never
sent: an image that may carry identifying text, a photographed report (those are OCR'd and parsed), a photo whose kind
could not be told.

The model may only describe and flag. Its reply is `{observations[], urgent_flags[], quality_issues[], confidence}`
(`healstation/vision/schema.py`); an unfamiliar flag becomes `other`, an unusable reply is corrected once and then
dropped — no observation, never "looks fine". A flag can only **raise** the assessment (INV-2): `possible_bleed`,
`possible_pneumothorax` and `mass_effect` → HIGH, `possible_fracture` and `other` → MEDIUM (a draft table awaiting
clinician approval, `healstation/vision/flags.py`). The reason cites `image:<attachment id>` or `dicom:<series id>`
and ends with the label of INV-10.

- `GET /api/v2/cases/{case_id}/assist` → `{enabled, validated, label, pending, items: [{source, attachment_id, kind:
  "photo"|"scan", observations[], urgent_flags: [{flag, text, urgency}], quality_issues[], confidence, label}]}`.
  `label` is always "AI observations — not a diagnosis — requires clinician/radiologist review" in the language of the
  request. `pending` counts uploads still being read (an assessment started now will not include them; `pending_reports`
  of the assess response includes them). `validated` is true only once `eval/imaging/signoff.json` exists. With the
  assist off it answers `{enabled: false, items: []}`.
- An attachment's `summary.assist` is `queued`, `done`, `partial`, `unavailable` (model down or no usable reply) or
  `not_started` (the queue was full). The upload itself is READY either way.
- Observation text is model output about a patient: it is kept encrypted with the case, scrubbed from logs (INV-4)
  and deleted with the upload. The assessment's `versions.imaging_assist` and `versions.rules.image_flags` name the
  prompt, schema and flag table that produced it.

### Imaging (viewer and export)

Everything here serves **de-identified** images only (INV-7). A case can only reach its own series; a malformed or
foreign series id is `404 NOT_FOUND`, and so is a case that was erased while the request ran.

- `GET /api/v2/cases/{case_id}/imaging` → `{series: [{series_id, attachment_id, modality, body_part,
  images_in_series, kind: "gray"|"rgb", presets, default_preset, pixel_spacing, slice_thickness, flagged_images,
  exportable_images, slices: [{n, position, relative_s, may_contain_identifying_text, text_removed}]}]}`.
  `series_id` is `<attachment_id>-<k>`. `relative_s` is seconds since the study's first image (dates are never kept).
- `GET /api/v2/cases/{case_id}/imaging/{series_id}/slices/{n}?window=<preset>` → `image/png`, 8-bit, rendered from
  the stored 16-bit values through the chosen window. Presets: `auto` (the scanner's window, else the middle 98 % of
  the values) and `full` for every grey image; for CT also `brain` (40/80), `subdural` (75/215), `lung` (−600/1500),
  `bone` (400/1800) and `soft` (50/400). Or `center` and `width` together (`400 BAD_REQUEST` if invalid or unknown).
  Colour images (ultrasound) are returned as stored. Header `X-Image-Flagged: true` marks an image that may still
  carry identifying text: it can be looked at but is never exported.
- `GET /api/v2/cases/{case_id}/imaging/{series_id}/export` → `application/zip` with `README.txt` and the
  de-identified DICOM files (`IM0001.dcm`, …) of that series, without flagged images (`404` if none can be
  exported). An explicit, user-triggered export (INV-5); the audit event arrives with the audit log (PRIV-08).

`GET /api/v2/cases/{case_id}/attachments[/{attachment_id}]` returns `stage` (`RECEIVING`, `QUARANTINED`,
`VALIDATING`, `SANITIZING`, `EXTRACTING`, `READY` or `REJECTED`), `progress`, `reason_code` with a localized
message when rejected, and a de-identified `summary`. The original filename is never returned.
`DELETE` removes the upload and everything derived from it.

`GET /api/v2/cases/{case_id}/attachments/{attachment_id}/labs` — for a PDF report, what the rules parser read
from it (`404` for anything else or while still processing):

```json
{"attachment_id": "…", "report_date": "2026-03-14", "date_source": "reported", "skipped": 0,
 "results": [{"key": "potassium", "test": "Potassium", "name": "Potassium", "value": 7.1, "value_text": "7.1", "unit": "mmol/L",
              "ref_low": 3.5, "ref_high": 5.1, "ref_text": "3.5–5.1", "flag": "high",
              "flag_source": "report_range", "page": 1, "source_text": "Potassium 7.1 mmol/L 3.5 - 5.1",
              "canonical_value": 7.1, "canonical_unit": "mmol/L", "unit_assumed": false,
              "verify": false, "ocr": false}],
 "summary": {"text": "Lab report dated 2026-03-14. Abnormal: …", "words": 45, "age_days": 6,
             "old_result": false, "abnormal": 1, "values": 1}}
```

`test` is the name as printed in the report; `name` is the test's name in the request's language (`Accept-Language`).

Only tests in the built-in catalogue are read (`healstation/labs/catalogue.py`); a value is returned only when a
known test name starts its line and a number follows, and `source_text` is the line it came from.
`flag` is the report's own marker or, failing that, its printed reference range; it is `null` when the report
gives neither (it is never guessed). `value`/`unit` are as printed; `canonical_*` are converted (mg/dL,
mmol/L, g/dL, /µL…) and absent when the unit cannot be converted. `unit_assumed` means the report printed no
unit; `verify` means the number came from a low-confidence scan and should be checked by a person. The
`summary` is written in the request language (`Accept-Language`), lists abnormal results first and keeps every
number as printed; an `old_result` is older than `LAB_RESULT_MAX_AGE_DAYS`.

### Voice input

`POST /api/v2/cases/{case_id}/transcriptions` — multipart: optional field `language` (`en|hi|mr`), then the
recording (WebM/Opus, Ogg, WAV, MP3 or M4A/AAC; at most 25 MB and 5 minutes). Returns `202` with an
`attachment_id` and `job_id`. The job result is:

```json
{"transcript": {"text": "…", "language": "hi", "duration_s": 12.4, "detected_language": "hi",
                "detected_probability": 0.97, "avg_logprob": -0.31, "no_speech_prob": 0.04,
                "low_confidence": false, "language_mismatch": false},
 "fast_path": {"urgency": "high" | null, …}}
```

Show the transcript for the worker to confirm or edit, and use the confirmed text for `/assess`. When
`low_confidence` is true, ask the worker to check it; when `language_mismatch` is true, ask whether they
spoke `detected_language`. `fast_path` is the red-flag check on the transcript, so an emergency banner can
show before confirmation. The recording is deleted once transcribed. Rejections: `AUDIO_TOO_LONG`,
`AUDIO_NO_SPEECH`, `CORRUPT_FILE`, `STT_UNAVAILABLE`.

### Photos

Photos sent to `POST /api/v2/cases/{case_id}/attachments` are re-encoded without any metadata (EXIF, GPS,
XMP, ICC), rotated upright and limited to 2048 px on the long edge; only that copy is kept and the original is
deleted. Rejections: `IMAGE_TOO_LARGE` (pixel count over `MAX_IMAGE_PIXELS`, checked before decoding),
`CORRUPT_FILE`.

### Assessment

`POST /api/v2/cases/{case_id}/assess`

```json
{"symptoms_confirmed": "text the worker confirmed", "language": "hi", "symptom_sources": ["typed", "transcript"],
 "vitals": {"heart_rate": 120, "bp_systolic": 85, "bp_diastolic": 60, "spo2": 90, "temperature": 38.5, "respiratory_rate": 28}}
```

The safety rules (toxin lane, red-flag guardrail, critical vitals, **critical lab values in the case's PDF
reports**) run immediately — no model, no queue — and the full assessment is queued:

```json
{"assessment_id": "…", "job_id": "…", "pending_reports": 0,
 "fast_path": {"urgency": "high" | "medium" | null, "rules_fired": ["critical_labs"],
               "reasons": [{"text": "Potassium 7.1 mmol/L (report p.1) — critical", "sources": ["report:<attachment_id>:p1"]}],
               "emergency_action_block": {…}}}
```

Every reason is `{text, sources[]}`. A source is `typed` or `transcript` (symptom text, as declared in
`symptom_sources`), `vitals`, `report:<attachment_id>:p<page>` (a value read from a report), or — in the full
result — `model` (the AI's own interpretation) or `rules` (the rules-based classifier).

`rules_fired` also lists `red_flag_history` when the text mentions only a remote or family history of a serious
event ("history of stroke", "पिछले साल … पड़ा था"): `urgency` is `medium`, the reason is localized, and
`emergency_action_block` is `null`. It is never `null` urgency and never `low` (see `docs/evaluation.md`,
`red-flags-v4`).

`speech` (`"server"` default, or `"none"`) says who speaks the reply (TTS-01). A device that can speak it itself
(the browser's speech synthesis, with a voice for the language) sends `"none"`: no audio is made or kept on the
server. With `"server"` and `LOCAL_TTS_ENABLED`, the full result carries `audio_url`, which is
`GET /api/v2/cases/{case_id}/assessments/{assessment_id}/speech` (below); it is `null` when the engine produced
nothing, and a missing voice never fails the assessment.

`GET /api/v2/cases/{case_id}/assessments/{assessment_id}/speech` (TTS-02) — the spoken reply as `audio/wav`,
decrypted on the way out and served only to someone who may open the case (a worker for their own case, a
medical officer for their facility's; never an admin). It is sealed under the case's key, supports a single
`Range` (for seeking), and is gone after `AUDIO_RETENTION_SECONDS` (an hour by default), when the case is erased
or when the sweeper runs: `404` after that. The engine writes into a private temporary directory that is removed
before the request returns; no spoken reply is left on disk in the clear. (The v1 `/api/audio/{filename}` files are
unchanged and are removed with v1.)

The full result carries `conflict` (boolean) and `conflicts[]` (FUS-04): when the worker's words are explicitly
mild ("just a mild cold", "हल्की सर्दी") but the vital signs, a report value or an AI picture warning is critical,
each pair is listed as `{kind: "text_vs_vitals" | "text_vs_report" | "text_vs_image", between: ["symptoms",
"vitals" | "report:<id>:p<n>" | "image:<id>"], used_urgency, message}`. `message` is localized. A conflict is a
note: the urgency is already the higher of the sources and a conflict never changes it (INV-2). Text that merely
does not mention a problem is not a contradiction and raises none. The v1 `consensus_explanation.conflicts`
names the typed-versus-recording pair the same way.

A critical value (table `healstation/labs/critical_labs.yaml`, currently **a draft awaiting clinician
approval**; its version and status are in every result's `versions.rules.critical_labs`) sets `high`. A critical
value in a report older than `LAB_RESULT_MAX_AGE_DAYS` sets only `medium` (`old_critical_labs`) and the reason says
the result is old. `pending_reports` counts PDFs still being read: their values are not in this response, but the
assessment job runs the rules again when it starts and raises the result if a report has finished meanwhile.

When no rule fires, `fast_path.urgency` is `null` with `status: "no_emergency_rule_triggered"` — never
"low". When the queue is full the response is `429 QUEUE_FULL` with `Retry-After`, and it still contains
`fast_path`. The full result's urgency is never lower than the fast path's.

The full result also carries what the model was shown and what it was not:

```json
{"urgency": "high", "context": {"sources": ["typed", "report:<id>:p1", "report:<id>"],
                                  "included": ["labs_abnormal", "documents"], "budget_tokens": 1900,
                                  "truncated": [{"kind": "labs_normal", "sources": ["report:<id>"], "estimated_tokens": 88}]},
 "context_truncated": [{"kind": "labs_normal", "sources": ["report:<id>"], "estimated_tokens": 88}],
 "versions": {"app": "…", "prompt": "triage-v2", "output_schema": "triage-output-v2", "rules": {…}, "model": {…}}}
```

The model sees the symptoms, vitals and the safety findings always, then the case's report findings in priority
order — abnormal values (critical first), report summaries, normal values — as many as fit the window
(`LOCAL_GEMMA_NUM_CTX` minus the instructions, the symptoms and room for the answer). What did not fit is listed
in `context_truncated`, lowest priority first; the safety rules always see every report, whatever the model saw.
`model_status` says what the AI did: `used`, `declined` (answered, but unusable or not confident enough),
`unavailable` (Ollama is down or the model is not installed — then `model_state` is `offline` or `model_missing`
and the model was not waited for: the rules-based result is returned at once, RES-07), `disabled`
(`ENABLE_LOCAL_TRIAGE=false`) or `not_needed`. `versions.model.digest` is the digest Ollama reports for the
model (null when it did not say). In Hindi and Marathi a rules-based result carries fixed, localized text (the
classifier's own explanation is English only); these texts say that the AI assessment is missing and need review
by native-speaking clinicians. When a critical report value raised the result to HIGH but the assessment's own text
said otherwise, the localized emergency alert is placed first in `doctor_response`.

The model's reply must satisfy the output schema (`healstation/triage/schema.py`); an invalid reply is sent back
once with a fixed correction request, and if it is still invalid the rules-based classifier decides.

`GET /api/v2/cases/{case_id}/assessments` lists a case's assessments with their fast-path and full results.

**Consent comes first.** A case without a consent record cannot be assessed: the safety rules still run
(in memory, nothing is kept) and the answer is `409 CONSENT_REQUIRED` carrying the `fast_path` result, with
`job_id` and `assessment_id` null. The one exception is an emergency: if the rules rate the case `high`, the
assessment goes ahead on the patient's vital interest, the case records `emergency_exception` (once, audited as
`case.assess` with `consent=emergency_exception`) and the response says `"consent": "emergency_exception"`.
The exception does not cover a later non-emergency assessment of the same case. Retrying with the same
`Idempotency-Key` after consent is recorded runs the assessment (a 409 is not replayed). Uploads and voice
recordings are accepted before consent — they are stored encrypted, expire with the case and are erased with
it — only the assessment is gated. Consent records are deleted with the case; the audit log keeps the
`consent.record` entries (who, which case reference, which notice version), never content.

### Live progress (Server-Sent Events)

`GET /api/v2/jobs/{job_id}/events` streams one job's progress as `text/event-stream`:

```
event: progress
data: {"job_id": "…", "status": "RUNNING", "stage": "assessing", "progress": 0.3}

event: done
data: { …same body as GET /api/v2/jobs/{job_id}, including result or error… }
```

A `progress` event is sent at once and again whenever status, stage or progress changes; a single `done` ends the
stream (so does `timeout` after 15 minutes). Stage names are `rules`, `assessing`, `speaking` for an assessment and
`validating`, `sanitizing`, `extracting` for an upload — show them to the worker instead of a bare spinner. Where
SSE is not usable, poll `GET /api/v2/jobs/{job_id}` every second or two.

### Jobs

`GET /api/v2/jobs/{job_id}` → `{status: QUEUED|RUNNING|SUCCEEDED|FAILED|TIMED_OUT|CANCELLED, stage,
progress, error?, result?}`. A job that runs out of time ends `TIMED_OUT`; its `result` is the partial
(rules-based) result with `"partial": true`. Jobs interrupted by a restart are retried once, then fail
with `JOB_INTERRUPTED`.

## Health

| Path | Meaning |
|---|---|
| `GET /api/v2/health/live` | The process is up (`200 {"status": "ok"}`). For container supervisors; touches nothing else. |
| `GET /api/v2/health/ready` | `ok`, `degraded` (still triages) or `unavailable` (`503`), with a check per part. |

`ready` reports `database`, `queue` (`ok`/`busy`, depth and limit), `model` (`ready`, `offline`, `model_missing`,
`disabled`), `speech_to_text` (`loaded`/`not_loaded`/`disabled`) and `storage` (`ok`/`full`, remaining MB). It is
`degraded` when the AI model is offline or missing, the queue is at least 80 % full, or storage is full — the
emergency safety rules keep answering in every one of those cases, and the response says so
(`"emergency_rules": "available"`, `"ai_model": "offline"`). Nothing in either response is patient data.

### Metrics (OPS-05)

`GET /api/v2/metrics` returns Prometheus text (`text/plain; version=0.0.4`). On a single device anyone at the device
may read it; on a hub it needs an administrator's session **or** a connection made directly on the machine (from
`127.0.0.1` or `::1` with no `X-Forwarded-*` header — a request that came through the reverse proxy is not direct).
What it contains, what it leaves out on purpose and how to scrape it: [operations.md](operations.md).

## Versions

`/api/v2` is the API to build on. The original `/api/...` endpoints (below) still work, are marked `deprecated`
in `/openapi.json`, answer with `Deprecation: true` and a `Link: </api/v2/cases>; rel="successor-version"` header,
and will be removed in release 1.1 once the web app has moved to v2.

## Version 1 (deprecated)

The v1 endpoints keep no patient data (nothing is stored), so they have no case to attach consent to and are not
gated by it. They are deprecated and are removed in 1.1; the web app uses v2 only.

### 1. Core Health Endpoints
```
GET /
GET /api
GET /api/health-check
```

### 2. Voice Transcription Endpoint
```
POST /api/transcribe-audio
Content-Type: multipart/form-data

Form fields:
  - audio: file (required)
  - language: en|hi|mr (optional, default: en)

Response:
{
  "text": "transcribed text",
  "language": "en"
}
```

### 3. AI Consultation Endpoint
```
POST /api/get-doctor-response
Content-Type: application/json

Body:
{
  "patient_text": "string (required)",
  "language": "en|hi|mr",
  "image_data": ["base64_image_1", "base64_image_2"],
  "pdf_data": [{"name": "report.pdf", "data": "base64_pdf"}],
  "image_count": 0,
  "pdf_count": 0
}

Response (abridged):
{
  "doctor_response": "string",
  "audio_url": "/api/audio/doctor_response_<random>.wav",  // null when TTS is off/unavailable
  "urgency": "low|medium|high",
  "reasons": ["..."], "actions": ["..."],
  "specialist": "cardiologist", "confidence": 0.0-1.0,
  "triage_source": "toxin_fast_lane|red_flag_guardrail|local_gemma|local_gemma_low_confidence|emergency_fallback|unassessed",
  "emergency_action_block": { ... } | null
}

Errors: 422 for invalid input; 503 with a localized, patient-safe "detail" when the
assessment could not be completed (never a fabricated "low" result).
```

Vitals can be sent as fields (`heart_rate`, `bp_systolic`, `bp_diastolic`, `spo2`,
`temperature` in °C) or typed in the text as `BP: 140/90, Heart Rate: 85, Temp: 101°F, Oxygen: 96%`.
Critical vitals always produce `urgency: "high"`.

Base64 `image_data` / `pdf_data` sent to this v1 endpoint are accepted (max 8) but **not analysed**; they are
only counted in `consensus_explanation`. Send files to the v2 attachment endpoint instead: PDF reports and photos of
reports are read for their lab values, scans are de-identified and viewable (see *Attachments* above).

### 4. Audio Playback / Status Endpoints
```
GET /api/audio/{filename}        # streams the generated WAV (random, unguessable name)
GET /api/audio-status/{filename} # { ready, status, file_size }
GET /api/voices                  # supported TTS voices by language
```

### 5. Facility Discovery Endpoints

These find **facilities that list a department**, from the offline facility list (CASE-06, CASE-07). They return no
doctor names, ratings, reviews, fees, qualifications or appointment slots, because the product holds none and will
not make them up. The endpoint names (`search-doctors…`) are kept for older clients.

```
POST /api/search-doctors
Content-Type: application/json

Body:
{
  "latitude": 18.5204,
  "longitude": 73.8567,
  "specialty": "cardiologist",     // or a department word: cardiology, heart, eye, ...
  "radius": 25000,                 // metres; at most 200 km
  "limit": 20,
  "language": "en"
}
```

```
POST /api/search-doctors-by-city
Content-Type: application/json

Body:
{
  "city": "Mumbai",                // a city the product knows; an unknown city returns an empty list, not a guess
  "specialty": "dermatologist",
  "limit": 20,
  "language": "en",
  "user_latitude": 18.5204,        // optional: distances are then measured from the worker
  "user_longitude": 73.8567
}
```

Both answer `{doctors: [...], total_found, search_params}` (the city search also has `city_coordinates`). Each entry
is a facility: `id, name, specialty, department, address, city, phone, latitude, longitude, distance_km,
distance_text, hours, is_24x7, operator_type, emergency, source, verified, verification_note, last_updated`.
`rating` and `review_count` are always `null`. Results are nearest first; `sort_by` is accepted and ignored, since
distance is the only honest order. A facility appears only when the list **states** the department; a facility
whose departments are unknown is not returned.

`search_params.dataset` says what the list is: `{name, version, source, licence, as_of, verified, note}`.
`verified` is true only when an operator attested, at import, that the list was checked against its source;
`as_of` is `null` when nobody has said how old it is. The list shipped with the product is a prototype and reports
`verified: false`.

### 6. Emergency Triage Endpoints
```
POST /api/emergency-triage
Content-Type: application/json

Body:
{
  "symptoms": "string (required)",
  "age": 52,
  "gender": "male|female|other",
  "vital_signs": {
    "blood_pressure_systolic": 140,
    "blood_pressure_diastolic": 90,
    "heart_rate": 98,
    "temperature_celsius": 38.2,
    "oxygen_saturation": 95,
    "respiratory_rate": 20
  },
  "medical_history": ["diabetes", "hypertension"],
  "symptom_duration": "2 hours",
  "language": "en|hi|mr",
  "latitude": 18.5204,
  "longitude": 73.8567,
  "ai_analysis": "optional prior AI analysis"
}
```

```
POST /api/emergency-triage/quick     # body: {"symptoms": "..."}
GET  /api/emergency-triage/quick     # deprecated: puts symptoms in the URL / access logs
POST /api/emergency-hospitals
GET /api/emergency-info
```

`POST /api/emergency-hospitals` (and the `hospitals` in an emergency-triage answer) lists facilities the list says
**have an emergency room**; a facility whose emergency room is not stated is left out. Each hospital has
`has_emergency_room, has_icu, has_cardiac_care, has_stroke_unit, has_trauma_center, is_24x7` as `true`, `false` or
`null` (not known: never read it as "yes"), `verified`, `data_as_of`, and
`estimated_travel_minutes` with `estimated_travel_time` (`"about 25 min (estimate)"`). The estimate is the
straight-line distance times 1.4 divided by an assumed speed for the hour (25–35 km/h), rounded up to 5 minutes. It
is not measured, and the product never books, requests or dispatches an ambulance: the worker calls 108. The
answer also carries `dataset`, as above.


