# Intended use and regulatory note (QA-07)

> **Status: DRAFT written by the development team. It is not signed off, and the regulatory assessment it calls for has
> not been done.** Nothing here is legal or regulatory advice, and no sentence in it should be read as a finding that
> the product is, or is not, a medical device. Until the sign-off table at the end is complete, the product must not be
> used on patients outside an approved, supervised evaluation.

## 1. Intended purpose

HealStation AI helps a trained frontline health worker (ASHA, ANM, community health officer) or a primary-health-centre
medical officer **decide how urgently a person needs to be seen and where to send them**. From symptoms (typed or
spoken), vital signs and, optionally, uploaded reports and images, it proposes an urgency level (HIGH, MEDIUM, LOW),
the reasons for it with the source of each, suggested next actions, the kind of facility that fits, and first-aid steps
to follow while waiting.

It is **decision support for triage and referral**. The worker or clinician makes the decision and is responsible for it.

## 2. What it is not

* It does not diagnose, name a disease as fact, or prescribe or dose any treatment.
* It does not replace examination, clinical judgement, or a call to the emergency number (108); every HIGH result
  says to call.
* It does not read X-rays or CT scans. Scans are de-identified, shown, and forwarded. Optional AI *observations* on
  images exist behind `ENABLE_IMAGING_ASSIST`, which is **off**, and stay off until the validation in QA-05 is done and
  signed.
* It does not book, dispatch or promise an ambulance, a bed or a doctor. Travel times are labelled estimates.
* It is not validated for use by the public, and is not intended for self-diagnosis.

## 3. Intended users, setting and patients

| | |
|---|---|
| Users | Trained health workers and medical officers; each is expected to read the result, not just the colour |
| Setting | Villages and primary health centres, often with no internet; one device, or a clinic hub with several tablets |
| Patients | Any age, any sex. **Children, pregnancy and the elderly have not been evaluated separately** |
| Languages | English, Hindi, Marathi. The Hindi and Marathi wording is a draft awaiting native-speaker clinical review |
| Inputs | Text, speech (transcribed on the device and confirmed by the worker), vital signs, PDF/photo reports, DICOM scans, clinical photos |

## 4. How safety is built in (summary of PRD §5)

* Deterministic rules for emergencies (toxins, red-flag symptoms, critical vital signs and critical lab values) run first
  and do not depend on the AI model. Their result is shown before any slower processing finishes.
* **Urgency can only be raised** by later stages. A model, a document or an image can never lower an urgency a rule set.
* A person nobody assessed is never shown as LOW. A failure is shown as a failure, with "call 108 if severe".
* Patient data stays on the device (or the clinic hub), is encrypted at rest, is kept for a limited time, and is never
  written to logs or metrics. Nothing leaves unless a user explicitly exports one case, and that is recorded.
* Every assessment records the model, prompt and rule versions it was made with.

## 5. Known limitations (as of this draft)

* **No clinical validation has been done.** The release gate (QA-03: sensitivity for HIGH ≥ 0.95, under-triage ≤ 2 %,
  language gap ≤ 5 points) is built but has **not been evaluated**: the 69 seed cases in the repository are unreviewed
  by clinicians and no live model was available to the developers. No accuracy figure may be quoted.
* The table of critical laboratory values and the table of image flags are drafts that no clinician has approved.
* First-aid text is marked draft and unreviewed (`reviewed_by: null`) and says so on screen.
* The facility list is an unchecked prototype. Capabilities not known are shown as not known.
* Lab-value extraction from real Indian reports has not been measured; reports can be misread, which is why extracted
  values can only raise urgency.
* Speed and memory were measured on a build server, not on the reference hardware (PRD §4).
* The consent notice is a draft that counsel has not reviewed.

## 6. Questions that need an answer from a regulatory adviser

These are open. The development team has not answered them.

1. Does this software fall within "software as a medical device" under India's Medical Devices Rules, 2017 and CDSCO's
   guidance as it stands on the date of review, given the purpose in §1? If so, in what risk class, and what is needed
   before a pilot (licence, clinical investigation, ethics committee approval)?
2. Does the claim "decision support for triage and referral, not diagnosis" hold up against what the product does on
   screen (urgency colour, suggested actions, specialist and facility suggestions)? Should any screen text change?
3. What must be disclosed to patients, and to workers, under the Digital Personal Data Protection Act, 2023 and its
   Rules, including for emergency processing without consent, retention, and backups (an erased case's key stays in
   backups until they expire; see `docs/operations.md`)?
4. What post-market monitoring, complaint handling and record keeping are expected for a pilot?
5. Does ABDM / ABHA number handling (optional field) bring further obligations?

## 7. Statement shown to users (draft, English; Hindi and Marathi to be written by clinicians)

> HealStation AI is a tool to help you decide how urgent a case is. It does not make a diagnosis and it can be wrong.
> You decide. If the person may be seriously ill, call 108 and do not wait for this tool.

## 8. Sign-off

| Role | Name | Decision | Date | Signature |
|---|---|---|---|---|
| Product owner | | | | |
| Clinical lead | | | | |
| Regulatory / legal adviser | | | | |
| Data-protection adviser | | | | |

Version of this document: 0.1 (draft). It must be re-read and re-signed whenever the intended purpose, the supported
patients, the model, or the rules change.
