# 🏥 HealStation AI — Emergency Triage Assistant

> **Offline-first, multilingual clinical triage for frontline health workers in rural India.**
> Gemma 4 (`gemma4:e2b`) runs on the device through Ollama. No internet is needed and no patient data
> leaves the device.

[![Gemma 4](https://img.shields.io/badge/Gemma_4-gemma4:e2b-blue)](https://ollama.com/library/gemma4)
[![Ollama](https://img.shields.io/badge/Ollama-local_inference-green)](https://ollama.com)
[![Offline](https://img.shields.io/badge/Offline--First-yes-brightgreen)](.)
[![Python](https://img.shields.io/badge/Python-3.10–3.13-blue)](https://python.org)
[![React](https://img.shields.io/badge/React-19-61DAFB)](https://react.dev)
[![License](https://img.shields.io/badge/License-Apache_2.0-green)](LICENSE)

> ⚠️ **Decision support, not diagnosis.** HealStation AI helps a health worker decide how urgently a patient
> needs care and where to refer them. A clinician makes the decision. In an emergency, call **108**.

---

## The problem

India has fewer than one doctor per 1,500 people in rural areas. ASHA workers and other frontline health
workers make triage decisions every day — cardiac emergencies, strokes, poisoning, trauma — often without
specialist support and without reliable internet, so cloud AI is not an option.

## What HealStation AI does

A worker describes the patient's symptoms by voice or text in **English, Hindi or Marathi** and adds vital
signs if they have them. HealStation AI returns a structured triage decision: urgency, the reasons for it,
what to do now, which specialist is needed, and the nearest capable hospital.

Safety comes first and does not depend on the model:

1. **Toxin fast lane** — poisoning and chemical exposure are recognised before anything else.
2. **Red-flag guardrail** — chest pain, stroke signs, breathing distress, severe bleeding, unconsciousness,
   seizures, snakebite, anaphylaxis and self-harm risk are detected by deterministic rules in all three languages,
   including romanized Hindi/Marathi ("seene mein dard"). A denied finding ("दर्द नहीं है") is not an emergency, a
   remote or family history is floored at MEDIUM (never LOW), and wording that only looks like a denial
   ("दर्द नहीं रुक रहा") stays HIGH. See `docs/evaluation.md`.
3. **Critical vital signs** — a critical reading always means HIGH urgency.
4. **Gemma 4** assesses everything else; when it is unavailable or unsure, a rules-based classifier
   (HEART, BE-FAST and trauma scoring) takes over. A model can raise urgency but never lower what a safety
   rule decided, and a patient nobody assessed is never shown as "low".

## Clinical protocols

| Protocol | Use case | Criteria |
|---|---|---|
| HEART Score | Chest pain / cardiac | History, ECG, Age, Risk factors, Troponin |
| BE-FAST | Stroke symptoms | Balance, Eyes, Face, Arms, Speech, Time |
| Trauma Score | Physical injuries | GCS, Respiratory Rate, Systolic BP |

## Architecture

```mermaid
flowchart LR
    Worker["Health worker"] --> UI["React UI"]
    UI --> API["FastAPI (healstation.api)"]
    API --> Rules["Safety rules\n(toxin, red flags, vitals)"]
    API --> Gemma["Ollama · Gemma 4 E2B"]
    API --> Fallback["Rules-based classifier\n(HEART / BE-FAST / trauma)"]
    API --> STT["faster-whisper (STT)"]
    API --> TTS["pyttsx3 (TTS)"]
    Rules --> Result["Triage decision"]
    Gemma --> Result
    Fallback --> Result
```

See [docs/architecture.md](docs/architecture.md) for the module map and request flow, and
[docs/PRD.md](docs/PRD.md) for the production-readiness plan.

## Hardware

| Spec | Minimum | Recommended |
|---|---|---|
| RAM | 8 GB | 16 GB |
| VRAM | none (CPU works) | 4–8 GB |
| Model | `gemma2:2b` | `gemma4:e2b` |
| OS | Windows 11 / Ubuntu 22.04+ / macOS | any |

Measured numbers are in [docs/benchmarks.md](docs/benchmarks.md).

---

## Quick start

### 1. Ollama and the model
```bash
# Install Ollama from https://ollama.com, then:
ollama serve
ollama pull gemma4:e2b
# Low-spec alternative: ollama pull gemma2:2b and set OLLAMA_MODEL=gemma2:2b in .env
```

### 2. Backend (Python 3.10–3.13)
```bash
git clone https://github.com/aj4344/gemma-guardians-HealstationAI.git
cd gemma-guardians-HealstationAI
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install --require-hashes -r requirements.lock
# Linux only, for offline voice output: sudo apt install espeak-ng
# For reading scanned PDF reports (optional; text PDFs work without it):
#   sudo apt install tesseract-ocr tesseract-ocr-hin tesseract-ocr-mar      (Windows: the UB-Mannheim installer)
cp .env.example .env            # Windows: copy .env.example .env
python download_stt_model.py    # once, while online: the speech-to-text model
python check_offline_ready.py   # key, disk, models, emergency rules, OCR languages, CT/X-ray decoders, web app
python api.py                   # http://127.0.0.1:8001
```

### 3. Frontend
```bash
cd frontend
npm ci
npm run dev        # http://localhost:3000 (proxies /api to :8001)
```

### 4. Production: one offline process
```bash
cd frontend && npm ci && npm run build && cd ..
python api.py      # UI and API both on http://127.0.0.1:8001; Node.js is not needed at runtime
```
Read [Deployment](#deployment) before exposing it to anyone else.

---

## Features

- Fully offline inference (Ollama + Gemma 4); no cloud API keys
- English, Hindi and Marathi for input, results and voice output
- Deterministic safety rules ahead of the model (toxin lane, red flags, critical vitals)
- Structured triage output with reasons, actions, specialist and confidence
- Offline speech-to-text (faster-whisper). The reply is spoken by the browser's own voice when the device has one
  for the language (nothing is made on the server); otherwise by offline text-to-speech (pyttsx3), kept sealed under
  the case's key for an hour and heard only through the case
- Offline facility list: emergency hospitals and which departments a facility lists. The list shipped with the
  product is a **prototype that nobody has checked**: every result says so, a capability the list does not state is
  shown as unknown (never "yes"), there are no named doctors, ratings or fees, and a travel time is only ever an
  *estimate*. Replace it with a registry extract (`scripts/import_facilities.py`, `FACILITIES_FILE`) before field use
- Ayushman Bharat (PM-JAY) information card

- One visit = one encrypted case on the device. Voice recordings, photos and the assessment are stored
  encrypted, expire automatically and are erased (cryptographically) by **End visit & erase**, after 15
  minutes without activity, or when the page is closed. Nothing about the patient is kept in the browser.
- A voice recording is turned into text that the worker reads and corrects before it is used; unclear or
  wrong-language recordings are flagged. Danger signs found in what was said show at once.

- PDF reports are opened in a sandboxed child process (CPU, memory and time limits; encrypted, oversized and
  malformed files are refused with a reason). Pages with a text layer are read directly; scanned pages are read
  by OCR (Tesseract, English/Hindi/Marathi) and the worker is told how confident the reading was.

- If the AI model is not running, the safety rules finish the assessment at once and the result says so (the
  header badge turns yellow, `GET /api/v2/health/ready` reports `degraded`). Hindi and Marathi results never fall
  back to English sentences.
- Lab values are read from reports into a fixed table (test, value, unit, range, page). A **critical value**
  (potassium 7.1, say) makes the assessment HIGH at once and is cited to its report and page; the AI is also
  shown the report findings that fit its context window (`context_truncated` lists those that did not). The
  table of critical values is a **draft awaiting clinician approval** — see `healstation/labs/critical_labs.yaml`.
  With the default `LOCAL_GEMMA_NUM_CTX=1024` no report text fits next to the instructions: raise it (4096 is a
  reasonable start) after measuring on your hardware.

- **CT and X-ray scans** (one `.dcm` file or a ZIP of a study) are read in a sandbox, **de-identified before
  anything else touches them** (names, IDs, dates, institution, private tags; text burned into the picture is
  blanked or the image is flagged), reduced to a few key images per series and stored encrypted. The original
  upload is deleted. See `docs/api.md` for limits and reason codes.

- **Referral slip.** After an assessment the worker can make a printable PDF for the clinician at the hospital:
  urgency, the reasons with where each came from, vital signs, abnormal lab values, advised actions and a few
  de-identified scan thumbnails, in the worker's language and English. The worker sees what it holds first and
  confirms; each slip is audited. It deliberately leaves out the symptom text, the name, the area and the ABHA number
  (there is a line to write the name by hand). See `docs/api.md`.

- **First aid while waiting.** After a HIGH result the screen shows fixed, offline guidance (what to do, what not to
  do) for the emergency the safety rules recognised, with 15 guides in all (heart attack, stroke, bleeding, burns,
  poisoning, snakebite, seizure, choking, drowning, heat stroke, childbirth and more) in English, Hindi and Marathi.
  **The text is a draft until a clinician is named in `healstation/firstaid/first_aid.yaml`, and the screen says so.**
  See `docs/api.md`.

- **Follow-ups.** After an assessment the worker can set the day to see the patient again. "End visit, keep for
  follow-up" then clears the screen but keeps the record (until that day, and never past the retention period); it
  returns on the home screen as a due follow-up, overdue ones first, showing only the pseudonym, age, sex and area.
  One tap records how it went (admitted, treated, sent further, died, not known). The outcome is also kept as a row
  with **no case id, name, place or facility** (an age band and the week only) for the quality figures; groups smaller
  than five are hidden, and the rows are deleted after `OUTCOME_STATS_RETENTION_DAYS`. "End visit & erase" always
  erases. See `docs/api.md`.

- **Report a problem.** Under each assessment, "Report a problem with this assessment" keeps a snapshot (what was
  asked, what was answered, which rule versions) for the medical officer. Phone, ABHA and ID numbers, dates and links
  are removed first and the worker sees the text and takes out any name before sending (names cannot be found by
  rule). No case number is kept; the snapshot is encrypted, outlives the case, and is deleted after
  `PROBLEM_REPORT_RETENTION_DAYS` (default 90). An admin cannot read them. See `docs/api.md`.

- **Photos** are re-encoded without metadata and checked for blur, darkness and low resolution — the worker gets
  advice in their language ("take it again in daylight"). A photo of a **lab report** is read like a PDF (OCR, then
  the same lab table and critical-value rules); a photo of a **patient** (wound, rash, eye) is kept with the visit.

**Not yet available** (see the [PRD](docs/PRD.md)): **by default the AI does not look at scans or clinical photos.**
The code that lets it describe a picture and raise a warning exists (`ENABLE_IMAGING_ASSIST`, off) but has only been
tested against a stub: it stays off until the validation plan in [`eval/imaging/`](eval/imaging/README.md) (PRD QA-05)
has been carried out and signed off. Switched on, it can only *raise* an urgency, and everything it says is shown as
"AI observations — not a diagnosis — requires clinician/radiologist review". The photo/report classifier was checked
on synthetic images only; its accuracy on real phone photos is not yet measured.

## API

The backend serves interactive OpenAPI docs at `http://127.0.0.1:8001/docs`. The web app uses **API v2**:

| Method | Path | Description |
|---|---|---|
| POST, DELETE | `/api/v2/cases`, `/api/v2/cases/{id}` | Start a visit; end it and erase everything |
| POST | `/api/v2/cases/{id}/attachments` | Stream one photo or PDF report (multipart); status at `GET .../attachments/{att}` |
| GET | `/api/v2/cases/{id}/attachments/{att}/labs` | Lab values read from a PDF report, with sources and a short summary |
| POST | `/api/v2/cases/{id}/transcriptions` | Voice recording → transcript to confirm |
| POST | `/api/v2/cases/{id}/assess` | Safety rules answer at once; full assessment runs as a job |
| PUT | `/api/v2/cases/{id}/follow-up`, `/api/v2/cases/{id}/outcome` | Set the day to see the patient again; record how it went |
| GET | `/api/v2/follow-ups`, `/api/v2/quality/outcomes` | The caller's follow-ups waiting for an outcome; outcome counts by urgency for medical officers (small groups hidden) |
| POST | `/api/v2/cases/{id}/assessments/{aid}/problem-report[/preview]` | Report a problem with an assessment: a scrubbed snapshot is kept for the medical officer (preview first, so names can be taken out) |
| GET, DELETE | `/api/v2/quality/problem-reports[/export]`, `.../{report_id}` | Medical officers (not admins): review, download and delete the snapshots |
| GET | `/api/v2/first-aid`, `/api/v2/cases/{id}/first-aid` | The first-aid library (static text); which guides apply to the case's latest assessment |
| GET, POST | `/api/v2/cases/{id}/referral/preview`, `.../referral` | What a referral slip would hold; the slip itself as a PDF (after confirmation, audited) |
| GET | `/api/v2/jobs/{id}`, `/api/v2/jobs/{id}/events` | Job status; live progress (Server-Sent Events) |
| GET | `/api/v2/health/live`, `/api/v2/health/ready` | Liveness; readiness with model, queue and storage state |
| GET | `/api/v2/metrics` | Prometheus text: queue, job durations, refused uploads, model and disk state. No patient data in it; administrators or a scraper on this machine only ([docs/operations.md](docs/operations.md)) |

The original `/api/...` endpoints (consultation, transcription, emergency triage, hospital and doctor
search, audio) still work and are marked deprecated; they are removed in 1.1. Request and response
details: [docs/api.md](docs/api.md).

## Configuration

Every setting is optional and documented with its default in [`.env.example`](.env.example). Settings are
read only in [`config.py`](config.py); real environment variables override `.env`. The hospital and department
list is configured with `FACILITIES_FILE`: see [docs/facilities.md](docs/facilities.md).

## Project structure

```
gemma-guardians-HealstationAI/
├── api.py                  # entry point: python api.py
├── config.py               # every setting (env / .env)
├── healstation/            # the backend package
│   ├── api/                #   FastAPI app factory, middleware, v1 (deprecated) and v2 routes
│   ├── ingest/             #   streaming uploads, file-type detection, audio, image, PDF and DICOM processing
│   ├── jobs/               #   persistent job queue with per-resource worker pools
│   ├── store/              #   encrypted case store (SQLite + AES-256-GCM), retention sweeper, sealed key export
│   ├── backup.py           #   encrypted backups, the restore drill, the nightly schedule
│   ├── readiness.py        #   the offline-readiness checks behind check_offline_ready.py
│   ├── observability/      #   metrics that cannot carry patient data
│   ├── security/           #   log redaction
│   ├── triage/             #   safety rules, Gemma client, prompts, fallback, localization
│   ├── labs/               #   lab-report parsing, unit normalisation, critical-value floor
│   ├── fusion/             #   clinical context with provenance, prompt budget
│   ├── firstaid/           #   first-aid guides (versioned draft text, en/hi/mr) and which to suggest
│   ├── referral/           #   referral slip: what goes on it (content), how it is drawn (PDF)
│   ├── evaluation/         #   vignette loader, safety metrics, release gate (QA-01..03)
│   ├── speech/             #   speech-to-text, text-to-speech (sealed spoken replies live in store/speech.py)
│   ├── facilities/         #   facility list: loader/validator, nearest search, travel-time estimate, importer
│   └── assets/fonts/       #   Noto Sans / Noto Sans Devanagari (OFL)
├── emergency_triage/       # HEART / BE-FAST / trauma scoring, hospital routing, fairness metrics
├── eval/                   # labelled vignettes (unreviewed seed set); reports are git-ignored
├── tests/                  # pytest suite
├── scripts/                # install_linux.sh / install_windows.ps1, benchmarks, spikes, lockfile tool, smoke tests
├── docs/                   # PRD, ADRs, architecture, API, benchmarks, spike results
├── frontend/               # React + Vite UI (src/api, src/features/*, e2e/ Playwright tests)
├── requirements*.txt       # dependency inputs
└── requirements*.lock      # hash-pinned lockfiles (install these)
```

## Security and privacy

- All inference, speech-to-text and text-to-speech run on the device; nothing is sent to external services.
- **Case data is encrypted at rest** (AES-256-GCM): the database fields and every uploaded or derived file.
  Erasing a case destroys its key, so even a copy of the disk cannot be read afterwards. Cases expire after
  `CASE_RETENTION_DAYS` (7 in single-device mode); originals of uploads are deleted as soon as they are read.
- **Logs never contain patient content.** Anything a request carries (symptoms, transcripts, filenames, areas)
  is removed from every log line and traceback; so are phone, ABHA and Aadhaar numbers, e-mail addresses and
  coordinates, and query strings are dropped from access logs. Details and limits: `healstation/security/logs.py`.
- Every `/api` response is `Cache-Control: no-store`, with a strict Content-Security-Policy and no external origins.
- **The app opens offline (FE-04):** a service worker keeps the app's own files (page, scripts, styles, icons) on the device
  and nothing else; an `/api` response is never read from or written to a cache (PRIV-07, tests in `frontend/test/pwa` and
  `frontend/e2e/pwa.spec.js`). It needs https or `localhost`, so on a hub the tablets get it through the TLS proxy.
- CORS is limited to `CORS_ALLOW_ORIGINS`; error responses never include internal details.
- Uploads are identified by their contents (not their name or declared type), size-limited while they stream, and
  photos are re-encoded without any metadata.
- **Notice and consent (PRIV-05):** the worker reads a short notice (en/hi/mr, **draft wording pending legal
  review**) to the patient and records agreement before the full assessment; an emergency found by the safety
  rules goes ahead without it and is recorded as an exception. See [docs/api.md](docs/api.md).
- **Virus scan (hubs):** uploads can be checked by a ClamAV daemon on the same machine (`ENABLE_MALWARE_SCAN`); a
  file nobody could check is refused, never waved through. See [docs/mode-b.md](docs/mode-b.md).
- **Exports are explicit (INV-5):** a patient's data (and a scan's de-identified images) leave the screen only after the
  worker has seen a preview and confirmed; each export is watermarked with the case pseudonym and time and audited.
  Erasure on request is the same "End visit & erase" action.
- **Single device:** the API binds to `127.0.0.1` and has no accounts, unless its owner sets a PIN
  (`python -m healstation.cli set-pin`): the app then locks after `DEVICE_LOCK_IDLE_MINUTES` of inactivity. **PHC hub (`DEPLOYMENT_MODE=hub`):**
  accounts with roles (health worker, medical officer, admin), Argon2id passwords, server-side sessions with
  CSRF protection and lockout, per-case access control, and a tamper-evident audit log — see
  [docs/mode-b.md](docs/mode-b.md). The web app has a sign-in screen, a PIN lock screen and clears the patient from the screen when a session ends.
  TLS and tablet enrolment: [docs/mode-b.md](docs/mode-b.md) (`deploy/caddy/Caddyfile`).
- **Backups**: one encrypted file per night to an external drive (`BACKUP_DIR`), a restore drill (`verify-backup`) and a
  passphrase-sealed copy of the key (`export-key`). A backup keeps an erased case's key until it expires
  (`BACKUP_KEEP_DAYS`): [docs/operations.md](docs/operations.md) says what to tell patients.
- Known dependency issues are tracked in [docs/security-notes.md](docs/security-notes.md) — read SN-1 before
  deploying on Python 3.10.

## Deployment

```bash
pip install --require-hashes -r requirements.lock
python download_stt_model.py          # once, while online
cd frontend && npm ci && npm run build && cd ..
python api.py                         # UI + API on http://127.0.0.1:8001
```

- **Native installers** (Ubuntu/Debian as a systemd service, Windows as a sign-in task): [docs/install.md](docs/install.md).
- **Containers:** `docker compose up -d --build` runs the app and Ollama with a read-only root, no capabilities and a
  non-root user; the hub profile adds the TLS proxy. Steps, what was and was not tested: [docs/docker.md](docs/docker.md).
- Keep `API_HOST=127.0.0.1`.
- Run a single Uvicorn worker (fairness metrics are in memory and TTS is serialised per process).
- If the UI is hosted on another origin, build it with `VITE_API_BASE_URL=...` and add that origin to
  `CORS_ALLOW_ORIGINS`.

## Development

```bash
pip install --require-hashes -r requirements-dev.lock
python -m pytest                      # backend tests
ruff check . && ruff format --check . # lint and format (same as CI)
cd frontend && npm run lint && npm test && npm run build && npm run check:bundle
npx playwright test                   # browser tests (real backend, no model), incl. axe accessibility checks; run `npm run build` first
sh scripts/lock_deps.sh               # after changing requirements*.txt
```

Clinical safety is measured, not assumed: `python scripts/eval_triage.py` runs labelled vignettes through the
full pipeline and applies the release gate (under-triage, sensitivity for HIGH, per-language parity). The shipped
vignettes are an **unreviewed seed set**, so the gate reports `NOT_EVALUABLE` until clinicians review a full set.
See [docs/evaluation.md](docs/evaluation.md).

CI runs the backend suite on Python 3.10 and 3.13, lint, dependency audits (`pip-audit`, `npm audit`),
secret scanning (`gitleaks`) and the frontend lint, unit tests (coverage thresholds), build and 250 kB first-load budget
on every pull request, and the browser tests including accessibility.

## Troubleshooting

- **Ollama not responding:** run `ollama serve`, then check `ollama list` shows the model.
- **Voice input fails:** allow microphone access for the site in the browser, and run
  `python download_stt_model.py` once while online.
- **Port 8001 in use:** set `API_PORT` in `.env`.

## License

Apache 2.0 — see [LICENSE](LICENSE). Bundled fonts are under the SIL Open Font License
([healstation/assets/fonts/OFL.txt](healstation/assets/fonts/OFL.txt)).

## Authors

- **AJ** — [@aj4344](https://github.com/aj4344)

## Acknowledgments

Google (Gemma 4 open weights), Ollama, OpenStreetMap, faster-whisper, FastAPI, React, and the Noto fonts project.

## Contact

- 📧 jabhijeet789@gmail.com
- 🐛 [GitHub Issues](https://github.com/aj4344/gemma-guardians-HealstationAI/issues)
