# Architecture

HealStation AI is a single offline process: a FastAPI backend that also serves the built React UI, talking
to a local Ollama server for Gemma 4. Decisions behind this layout are recorded in [ADRs](adr/).

## Module map

| Package | Responsibility |
|---|---|
| `api.py` | Entry point (`python api.py`, `uvicorn api:app`) |
| `config.py` | The only module that reads the environment |
| `healstation/api/app.py` | App factory: middleware, CORS, routers, bundled UI |
| `healstation/api/v1.py` | Version 1 HTTP endpoints (deprecated) |
| `healstation/triage/toxin.py` | Toxin / poisoning fast lane |
| `healstation/triage/guardrails.py` | Red-flag guardrail (keywords, patterns, negation) and emergency action blocks |
| `healstation/triage/vitals.py` | Vital-sign parsing and the critical-vitals floor |
| `healstation/triage/model_client.py` | Gemma 4 call through Ollama `/api/chat`; output parsing and normalisation |
| `healstation/triage/prompts.py` | Prompts and their version |
| `healstation/triage/fallback.py` | Rules-based classifier wrapper (`emergency_triage`) |
| `healstation/triage/pipeline.py` | The triage decision: rules → model → fallback → vitals floor |
| `healstation/triage/schema.py` | The model's output contract (required fields, tidy-ups, the one repair request) |
| `healstation/fusion/context.py` | The clinical context of an assessment, each item tagged with its source, and the budget that decides what the model is shown |
| `healstation/fusion/conflicts.py` | Which two sources disagreed (mild words against critical vitals, a report value or a picture warning; typed text against the recording); recorded, never changes the urgency |
| `healstation/quality/` | Problem-report snapshots: the whitelist that builds them and the scrubber that removes direct identifiers from free text |
| `healstation/triage/localization.py` | User-facing triage text in en/hi/mr |
| `healstation/triage/consensus.py` | Explainability summary across inputs |
| `healstation/speech/` | faster-whisper STT, pyttsx3 TTS (v2 replies are made in a private temporary directory and sealed by `store/speech.py`) |
| `healstation/facilities/` | The facility list (hospitals, departments, capabilities that are true, false or unknown), nearest-facility search, the labelled travel-time estimate, and the registry importer |
| `emergency_triage/` | HEART / BE-FAST / trauma scoring, triage levels, hospital routing, fairness metrics |

Dependencies point inward: `api → triage`; `triage` imports nothing from the HTTP layer.

## Triage flow

```mermaid
flowchart TD
    In["Symptoms + vitals + language"] --> Tox{"Toxin fast lane"}
    Tox -- hit --> High1["HIGH · emergency action block"]
    Tox -- no --> Red{"Red-flag guardrail"}
    Red -- hit --> High2["HIGH · emergency action block"]
    Red -- no --> Model["Gemma 4 (Ollama)"]
    Red -- no --> Rules["Rules-based classifier"]
    Model --> Select["Valid and confident model result,\nelse rules-based result,\nelse 'unassessed' (never low)"]
    Rules --> Select
    Select --> Floor{"Critical vitals?"}
    Floor -- yes --> High3["Raise to HIGH"]
    Floor -- no --> Out["Result"]
```

The invariants this flow must keep are listed in PRD §5 (INV-1..INV-10).

## Web app

`frontend/src` is organised by what the worker is doing, not by technical layer. No file is longer than
600 lines (`npm run check:size`, enforced in CI).

| Path | Role |
|---|---|
| `App.jsx` | Composes the hooks and screens; owns only settings and modal state |
| `locales/{en,hi,mr}.json` | Every user-visible string (FE-02); `npm run check:i18n` fails CI on a missing or empty key, a placeholder mismatch or hardcoded English in JSX (the About page is the one documented exemption) |
| `api/v2.js` | The only place that talks to the server: case, uploads, assessment, jobs (SSE with polling fallback), one error shape |
| `features/case/` | `useCase` (lazy case, erase on end/close), `useIdleTimeout`, doctor search, "End visit & erase" |
| `features/intake/` | `useRecorder` (voice → transcript to confirm), typed text and vital signs |
| `features/attachments/` | `useAttachments` (sequential streaming uploads, stages, retry/remove), file cards |
| `features/assessment/` | `useConsultation` (assess → job → result), result panel, loading overlay |
| `features/emergency/` | `FastPathBanner`: what the safety rules found, shown before the full assessment finishes |
| `i18n/translations.js` | en/hi/mr strings (moves to `locales/*.json` with FE-02) |
| `lib/` | Small framework-free helpers: `speech.js` (a device voice, only if it is local), `dialog.js` (focus, Escape), `pwa.js` (registers the app-shell worker), `clipboard.js` |
| `public/sw.js`, `public/manifest.webmanifest` | The app shell (FE-04): keeps the app's own files so it opens with no network; **never** an `/api` response |
| `theme/themes.js` | Colours as tokens; a filled button uses the `*Bg` tokens so white text keeps 4.5:1 in both themes |

```mermaid
sequenceDiagram
    participant W as Worker
    participant UI as Web app
    participant API as /api/v2
    W->>UI: types, records or attaches a photo
    UI->>API: POST /cases (first time only)
    UI->>API: POST /attachments or /transcriptions (streamed)
    API-->>UI: job events: validating → sanitizing → extracting
    UI-->>W: transcript to read and correct; danger signs at once
    W->>UI: Get assessment
    UI->>API: POST /assess
    API-->>UI: fast_path (rules, no model, no queue)
    UI-->>W: emergency banner immediately
    API-->>UI: job events → result
    W->>UI: End visit & erase
    UI->>API: DELETE /cases/{id} (crypto-shred)
```

Patient data lives only in component state: nothing is written to `localStorage`, `sessionStorage`,
IndexedDB, cookies or caches (an end-to-end test checks this after a full visit), and the visit is erased
from the screen and the server on **End visit & erase**, after 15 minutes without activity, and when the
page is closed.

### Frontend quality gates

| Gate | Command | What it holds |
|---|---|---|
| Unit tests (FE-07) | `npm test`, `npm run test:coverage` | API client, speech, result rendering, dialogs, the worker's rules; coverage of `src/api`, `src/lib`, `src/features/assessment` at least 70 % (lines/functions), 60 % (branches) |
| Accessibility (FE-05) | `e2e/accessibility.spec.js` | axe-core WCAG 2.1 A/AA: no serious or critical finding on any screen listed there, in en/hi/mr and both themes; every control at least 48 px on a 390 px phone, and the page never wider than the screen |
| First-load budget (FE-06) | `npm run check:bundle` | the scripts `index.html` loads up front, gzipped, at most 250 kB |
| Offline shell (FE-04) | `e2e/pwa.spec.js`, `test/pwa/` | opens with the network off; only the app's own files are ever cached |
| Size, i18n | `npm run check:size`, `npm run check:i18n` | files at most 600 lines; every string in all three locales |
