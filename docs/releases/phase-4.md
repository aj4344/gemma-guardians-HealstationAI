# Phase 4 — Identity, consent, audit, Mode B

## Shipped

| Item | What |
|---|---|
| IAM-01 | Local accounts with three roles (`health_worker`, `medical_officer`, `admin`). Passwords are hashed with Argon2id. **No default credentials exist anywhere**: the first administrator is created from the command line (`python -m healstation.cli create-admin --username <name>`), and a hub with no active administrator refuses to start (OPS-07). A test scans the repository for credential-shaped defaults |
| IAM-02 | Sign-in in the web app. Sessions are `HttpOnly`, `Secure` (when served over TLS) and `SameSite=Strict` cookies; the token is stored hashed. Every request that changes something must carry a CSRF token. Sessions end after 15 minutes idle and 12 hours in all. Five wrong passwords lock the account for 15 minutes (`LOGIN_MAX_ATTEMPTS`, `LOGIN_LOCKOUT_MINUTES`); unknown user names are throttled too, and a wrong-user attempt costs the same time as a wrong-password one |
| IAM-03 | **One access table** (`healstation/security/policy.py`) decides who may call every endpoint: public, signed-in, clinical, a case you may open, a job you may read, oversight (medical officer or admin), or admin. A route missing from the table is **closed**: 401 when not signed in, 403 when signed in. An administrator **cannot read clinical content**; a case you may not open answers 404, not 403, so its existence is not revealed. A test walks every route the application serves against the table, and the access matrix tests call the endpoints as each role |
| IAM-04 | Device PIN for single-device installations: set from the command line or the app, shown as a lock screen that hides the case data (`inert`), auto-locks after 5 idle minutes (`DEVICE_LOCK_IDLE_MINUTES`), fails **closed** if the database cannot be read |
| IAM-05 | **Append-only, hash-chained audit log** (HMAC chain with a per-install key). Records login, logout, lock-outs, case create / view / assess / erase, consent, exports, user management and refused requests. Detail values are restricted to short tokens, so clinical text cannot be written into it. `GET /api/v2/admin/audit/verify` recomputes the chain; changing any past entry is detected |
| IAM-06 | TLS on the LAN through a bundled **Caddy** configuration (`deploy/caddy/Caddyfile`, local CA). The API itself refuses to listen on a non-loopback address unless it is told it is behind the proxy (`BEHIND_TLS_PROXY`) or `ALLOW_INSECURE_LAN` is set. Proxy headers are trusted only from `TRUSTED_PROXY_IPS`. Tablet enrolment is documented in `docs/mode-b.md` |
| PRIV-05 | **Consent before an assessment.** A short notice in English, Hindi and Marathi (`NOTICE_VERSION` recorded with every consent) is shown before the first assessment of a patient; the worker records how consent was given (spoken or signed). Without it an assessment answers `409 CONSENT_REQUIRED` — and still shows what the safety rules found, stores nothing, and the retry key is released. **If the safety rules find an emergency, the assessment goes ahead** and the case records `emergency_exception` (vital interest, once per case); that exception does not extend to a later, non-emergency assessment. Clients cannot record the exception themselves |
| PRIV-06 | A patient's data can be **exported** as a bundle (JSON plus the de-identified files) after a preview of exactly what it contains; erasing was already available (PRIV-03) |
| PRIV-08 | Every export (case bundle, imaging ZIP) needs an explicit, confirmed action, is watermarked with the case pseudonym and time, and writes an audit event. Nothing is ever exported automatically |
| OPS-07 | **Start-up refuses unsafe configurations** with a message that says what to change (`healstation/config_check.py`, also `python -m healstation.cli check-config`): a LAN address without TLS, a hub with no administrator, a storage quota below 1 GB, a remote virus scanner, and more. Warnings (not refusals) for fail-open scanning and a hub with the scan off |
| ING-08 | **Virus scan of uploads through ClamAV** (`ENABLE_MALWARE_SCAN`, default off; PRD decision D11: Mode B). Bytes are streamed to a local `clamd` before anything parses them. A detection answers `MALWARE_DETECTED`; a scanner that cannot be reached answers `MALWARE_SCAN_FAILED` (503, retryable) unless the owner chose fail-open. `/api/v2/health/ready` reports the scanner and degrades when it does not answer |

### What the web app does (new in this phase)

* Mode B shows a sign-in screen; everything else waits for a session. A signed-in medical officer or health worker
  sees only the cases the policy allows. An administrator gets a notice that account management is done from the
  command line or the admin API (there is no account-management screen yet).
* A single-device installation with a PIN shows the lock screen on start and after idle.
* Consent is a step inside the visit: the notice in the chosen language, a choice of how consent was given, one
  button. The notice is labelled a draft in the interface until it has been reviewed (`REVIEWED=False`).
* "Download this patient's data" shows the preview first.

## Measurements (build container, **not** the reference hardware)

- Backend: **1014 tests** pass on Python 3.13 and on Python 3.10; ruff check and format clean. (Phase 3: 841.)
- Front end: lint, file-size (≤ 600 lines) and i18n (242 strings × 3 languages) clean; initial JS 204 kB gzip
  (vendor 72.6 + app 131.7; budget 250 kB); Playwright **50 tests** pass (Phase 3: 39), including sign-in, lock-out,
  the PIN lock (content `inert` while locked), consent required / recorded / emergency exception, and the export.
- **Mutation checks** (a change that must make a test fail, and does — 12 of 12):
  consent gate removed; emergency exception counted as consent; storage fault opening the PIN lock; administrator
  allowed to read clinical content; audit verification skipping the hash; export without the confirmation flag;
  CSRF check always true; an infected file accepted; a remote scanner allowed; a LAN listener without TLS allowed;
  session idle timeout ignored; PIN idle timeout ignored.
  (One run of the remote-scanner mutation showed "missed": it had been run against the wrong test file; its
  guarding test is in `tests/test_malware_scan.py` and fails there.)
- **Real TLS check** with Caddy 2.8.4 (checksum verified against the published release checksums) on Linux, one
  client: local CA certificate, HTTP→HTTPS redirect (308), HSTS present, no `Server` header, sign-in sets
  `Secure; HttpOnly; SameSite=Strict`, a full visit (consent → assess → progress events) works through the proxy
  and the progress events arrive promptly (streaming is not buffered), and the server **refused to start** with no
  administrator.
- Privacy: the case export is checked for a sentinel symptom string and patient name (`tests/test_export.py`); the
  audit log refuses a sentinel in every field it accepts (`tests/test_audit.py`) and an administrator's view of it
  holds no clinical text (`tests/test_access_matrix.py`). The existing log-hygiene sentinel tests still pass with
  consent in the flow. **They were not extended to sign-in, consent or admin requests themselves** — those
  endpoints take no patient text, but that is an argument, not a test.

## Exit criteria

| Criterion | Status |
|---|---|
| Access-matrix tests for every endpoint | **Met** (every route in the application is in the table; a test fails for an unlisted route, and each role is exercised) |
| Mode B install on two tablets over TLS documented | **Documented**, **not tested as written**. Only a single client against Caddy on Linux was tried. Windows, real tablets, the local-CA enrolment on Android and iOS, and DNS or hosts-file naming on a real PHC network are untested |
| All Phase 4 tests pass on Python 3.10 and 3.13 | **Met** (1014 each) |

## Open items (need people, hardware or a decision)

- **Two-tablet TLS install** (above): needs real devices and a real network.
- **Consent notice wording is a DRAFT.** The DPDP Act 2023 / Rules 2025 text needs review by counsel, and the Hindi
  and Marathi wording by native-speaking clinicians (PRD D7). `REVIEWED=False` and the interface says "draft".
- Hindi and Marathi strings for sign-in, lock screen, consent and export are first drafts.
- **The audit chain cannot show that the newest entries were removed** (a chain shows changes and removals in the
  middle, not a truncated tail). A signed checkpoint kept elsewhere would close this; the Mode B backup (OPS-06) is
  the natural place and is not built yet.
- A lock-out can be used to lock someone else out of their account (known trade-off; an administrator can unlock).
- **The PIN is a convenience lock, not encryption**: someone with the disk and the key file can read the data.
  It protects against a colleague picking up an unlocked tablet.
- There is no account-management screen; accounts are created and changed from the command line or the admin API.
- **Uploads and recordings are accepted before consent** is recorded (only the assessment is gated). They are
  encrypted and expire like everything else; a stricter rule is a decision for the product owner and counsel.
- v1 endpoints store nothing and are not gated by consent; they stay until the front end no longer uses them.
- **ClamAV was tested against a protocol stand-in, not a real daemon.** `clamd`'s `StreamMaxLength` must be raised
  to fit 300 MB DICOM ZIPs (documented in `docs/mode-b.md`); until then a large upload is refused as a scan failure.
- Caddy runs with `admin off`, so a configuration change means a restart, not a reload.
- The 330 MB upload through Caddy returned 400 (the test body was not multipart), so the proxy's 320 MB request
  limit was configured but not conclusively exercised.
- Referral-PDF thumbnails for scans come with CASE-03 (Phase 5).
- Carried from earlier phases: the critical-lab table awaits clinician approval; image-flag table, vision prompts and
  all Hindi/Marathi wording need native-clinician review; lab-extraction precision/recall unmeasured on real
  reports and the language-model pass for leftover lines is not built; `LOCAL_GEMMA_NUM_CTX=1024` leaves no room for
  report text (4096 suggested after measuring); **SPIKE-02 is unanswered — `ENABLE_IMAGING_ASSIST` must stay off**;
  the build container is not the reference hardware; the QA-03 gate cannot be evaluated without a clinician-reviewed
  vignette set (the 69 seed vignettes are a regression test, not a clinical claim); Hindi/Marathi negation and
  history are not handled yet (FUS-05, Phase 5); DICOM 12-bit JPEG Extended is unsupported.
