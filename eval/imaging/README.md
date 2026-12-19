# Imaging assist validation plan (PRD QA-05)

`ENABLE_IMAGING_ASSIST` stays **off** until this plan has been carried out and signed off. Today the model reading of
photos and scans (IMGX-08, IMGX-09) has been tested against a stub only: no study has been run through `gemma4:e2b`
(SPIKE-02 is open), and nothing here shows the model can read a CT or an X-ray.

## What has to be shown

For every finding the assist can flag — `possible_bleed`, `possible_fracture`, `possible_pneumothorax`,
`mass_effect`, `other` — on **at least 200 de-identified, labelled studies**:

* sensitivity and specificity of the flag, each with a 95 % interval (`healstation/evaluation/imaging.py`);
* the studies it missed, reviewed one by one by a clinician;
* the same figures by modality, body part, age band and sex, so a weak spot is not averaged away;
* what the model said when it was unsure, and how often a reply was unusable (those count as "no flag").

## How

1. **Studies.** Public or licensed, de-identified collections with radiologist labels (for example the RSNA
   intracranial-haemorrhage, CheXpert/NIH ChestX-ray and MURA collections, subject to their licences), plus a sample of
   clinical photographs labelled by two clinicians. Record each collection, licence and version in the report. India
   mix matters: include studies from Indian sites where a licence allows.
2. **Labels.** Two clinicians label each study independently for the five flags; a third resolves disagreements.
   Record who labelled what; never reuse the product owner's reviewers as the only reviewers.
3. **Run.** Upload each study through the normal pipeline with the assist on (so de-identification, windowing and
   image selection are part of what is measured), collect the flags per study and write one JSON line per study:
   `{"study": "...", "truth": ["possible_bleed"], "predicted": ["possible_bleed", "other"]}`.
4. **Score.** `python -c "import json; from healstation.evaluation.imaging import score; print(json.dumps(score([json.loads(l) for l in open('rows.jsonl')]), indent=2))"`
   Commit the report to this directory.
5. **Decide.** The pass marks are the clinicians' to set (a missed bleed costs more than a false alarm). Record the
   decision, the reviewers and the date in `signoff.json` (start from `signoff.template.json`).

## What the product does until then

* Off by default; with it off no job is queued and no model call is made (tested).
* If it is switched on anyway, the server logs a warning at start-up, `GET /api/v2/cases/{id}/assist` reports
  `"validated": false`, and every observation still carries the INV-10 label.
* A flag can only raise an urgency; nothing the model says can lower one. The flag-to-urgency table is a draft
  (`healstation/vision/flags.py`) awaiting the same clinical review.

## Known limits to measure, not assume

* A head CT is shown in its default window only (brain); a thin subdural may need the subdural window.
* A study contributes at most `IMAGING_ASSIST_MAX_IMAGES` (4) evenly spaced images; a small finding between them is
  invisible to the assist.
* The model is asked in English; its observations are shown as written (the label and flag names are localized).
* Image size (`IMAGING_ASSIST_IMAGE_EDGE_PX`, 896) and the context needed for an image have not been measured.
