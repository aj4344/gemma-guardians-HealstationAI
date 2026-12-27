# HealStation AI: offline triage assistant

A patient or health worker types or speaks symptoms in English, Hindi or Marathi. The app says how urgent it looks and when to call 108. It runs on one computer, using Gemma through [Ollama](https://ollama.com) and a layer of fixed safety rules.

Made for the Kaggle Gemma 4 Good Hackathon.

## Status

A prototype. **It is not a medical device and must not replace a doctor.** It passes our automated tests. It is not clinically validated, and how often it is wrong has not yet been measured against independent doctors.

## What it does

- Takes typed or spoken symptoms, vital signs, or both.
- Answers with an urgency level and advice.
- Has a separate emergency screen that uses the rules only and lists the rules that matched.
- Lists some hospitals from a short, hand-typed, unchecked list.
- Can read the answer aloud.

It does **not** read uploaded reports or images, and says so.

| Advice in Hindi | Emergency screen |
|---|---|
| ![Hindi symptoms about chest pain answered with a high urgency banner](docs/images/advice-hindi.png) | ![The emergency screen telling the user to call 108 after a pesticide was swallowed](docs/images/emergency-screen.png) |

Screenshots of the running app with the AI model switched off, so these answers come from the safety rules.

## How safety works

```mermaid
flowchart TD
    A[Typed or spoken symptoms, vital signs] --> B{Poisoning or a clear warning sign?}
    B -- yes --> H[HIGH urgency: call 108]
    B -- no --> C[Rules and vital signs]
    B -- no --> D[Gemma through Ollama]
    C --> E[Take the more urgent of the two]
    D --> E
    E --> F{Could the rules read the text?}
    F -- no --> G[At least MEDIUM: see a doctor in person]
    F -- yes --> I[Urgency and advice]
```

- The model may **raise** urgency. It can never lower what the rules or vital signs say.
- If the model is missing or its reply cannot be read, the rules answer.
- Text the rules cannot read never gets a reassuring answer.
- If the app itself fails, it says it could not assess and tells the user to call 108 if symptoms are severe.
- The rules look for warning signs in all three languages, including Hindi and Marathi typed in English letters. They try to tell a current symptom from a denied one, a past event, a relative's illness or a general question. When unsure they choose the more urgent level.

The risk scores shown are simplified and **inspired by** HEART and BE-FAST. There is no ECG or troponin result, so this is not the HEART score.

## How to run

You need Python 3.11, Node.js 20.19+ or 22.12+, and Ollama. Internet is needed **once**, to install packages and download the two models.

```bash
ollama pull gemma4:e2b
git clone https://github.com/aj4344/gemma-guardians-HealstationAI.git
cd gemma-guardians-HealstationAI
python3.11 -m venv .venv          # Windows: py -3.11 -m venv .venv
source .venv/bin/activate         # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python download_stt_model.py
cp .env.example .env              # Windows: copy .env.example .env
python api.py                     # the backend; Ollama must be running
```

In a second terminal, from the project folder:

```bash
cd frontend
npm ci
npm run dev
```

Open <http://localhost:3000>. The backend listens on <http://127.0.0.1:8001>. `python check_offline_ready.py` checks the speech model, Ollama and one safety rule.

On Linux, spoken replies also need `espeak-ng`. Which voices exist for Hindi and Marathi depends on the computer.

Settings are in `.env`:

| Setting | Meaning |
|---|---|
| `LOCAL_GEMMA_MODEL` | Model used for triage (default `gemma4:e2b`) |
| `LOCAL_GEMMA_URL` | Where Ollama is. **Patient text is sent there**, so keep it on this computer |
| `TEXT_ONLY_MODE` | `true` turns off spoken replies. It does not change anything about networking |
| `ALLOWED_ORIGINS` | Web pages allowed to call the backend. Empty means the local frontend |

## What works offline

With the default settings the backend contacts only this computer, and a test checks this. The fonts are stored in the project. These need internet or a phone line:

- "Directions" links, which open Google Maps.
- Your browser's location lookup, which may use an online service.
- Calling 108 or a hospital.

Symptoms and patient text are not written to the logs. Spoken replies are saved in `audio_outputs/`; files older than an hour are deleted when a later request arrives. There is no login: do not expose the backend to a network.

## How it was tested

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests run without Ollama: the model is replaced by a stand-in. They cover emergencies in everyday words in three languages, false alarms, vital signs, the rule that the model cannot lower urgency, privacy, and the offline claim. GitHub Actions runs them on every push.

Four tests are marked as expected failures: they ask for a hospital at places where none is listed, and we do not invent one.

The test sentences were written during development. They are not patient data and passing them is **not a measure of accuracy**. No automated test runs the real model or a microphone.

To measure accuracy, see [`evaluation/`](evaluation/README.md). The tools are ready; there are no results yet.

## Limitations

- Not a medical device and not clinically validated.
- Rules cannot cover every phrase, spelling or dialect. A missed emergency is possible.
- The language model is small and can be wrong.
- Accuracy has not yet been measured by independent doctors.
- Speech recognition can mishear, especially in noise.
- Vital sign limits for babies under one are an approximation not reviewed by a paediatrician. Ages 1 to 15 are judged by adult limits.
- The hospital list is hand-typed, covers few places and has not been checked. Call before going.
- The Ayushman Bharat screen is general information. Check eligibility at `beneficiary.nha.gov.in` or call 14555.

## Related work

This repository is the offline, on-device iteration of a wider set of clinical triage projects:

- [`PiedPiper_HealStation_MedicalTriage`](https://github.com/aj4344/PiedPiper_HealStation_MedicalTriage) — earlier cloud-API prototype and reproducible cross-lingual rule failure analysis across English, Hindi, and Marathi.
- [`ConformalTriage`](https://github.com/aj4344/ConformalTriage) — distribution-free finite-sample conformal prediction, Mondrian class-conditional calibration, and conformal risk control evaluated on real emergency-department triage records (KTAS).
- [`BayesTriage-PGM`](https://github.com/aj4344/BayesTriage-PGM) — exact variable elimination, variational inference, and information-theoretic active questioning evaluated on 8,160 real emergency visits (NHAMCS).

## Licence

[Apache License 2.0](LICENSE). The Inter font is under the [SIL Open Font License](frontend/src/assets/fonts/OFL.txt).
