"""AI observations on photos and scans (IMGX-08, IMGX-09).

Off by default (``ENABLE_IMAGING_ASSIST``, decision D3): neither the model nor this product has been validated for
reading CT, X-ray or clinical photos (PRD QA-05). Everything here follows two rules that do not change when it is
switched on:

* the model may only *describe* and *flag* — a flag can raise the urgency (INV-2), nothing it says can lower it;
* every observation is shown and exported with the label of INV-10: AI observations — not a diagnosis —
  requires clinician/radiologist review.
"""
