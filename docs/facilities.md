# The facility list (CASE-06, CASE-07, CASE-09)

Where the product sends a patient, and what it knows about each place. One JSON file holds a `meta` block and a list
of facilities. The server reads `FACILITIES_FILE` when it is set, otherwise the prototype list shipped in
`healstation/facilities/data/facilities.json`.

## What the shipped list is, and is not

It is a **prototype**: 36 hospitals in seven cities that the earlier version of the product already listed (the nine
its routing table named as having an emergency room, and the hospitals of its specialist directory). Nobody has checked
it against any registry, `meta.verified` is `false` and `meta.as_of` is `null`, and every screen, API answer and PDF
that uses it says so. The 37 named doctors of the earlier directory, with their ratings, fees and qualifications,
have been removed: the product could not back any of it up (INV-8).

It must be **replaced with a registry extract before field use**. That has not been done: the build environment has no
access to the ABDM Health Facility Registry or data.gov.in. See "Importing" below.

## Rules the loader enforces

- A capability (`emergency`, `icu`, `trauma`, `cardiac`, `stroke`) and `is_24x7` is `true`, `false` or `null`.
  `null` means *the source does not say*. It is never shown as "yes", and a facility whose emergency room is `null`
  is **not** offered as a place to take an emergency.
- A department search returns a facility only when the facility *lists* that department.
- A facility has no field for a person. A field the loader does not know (`rating`, `doctor`, `fee`, ...) makes the
  whole file invalid, so such data cannot arrive through an import.
- Latitude and longitude must lie in India's bounding box (6–37.5 N, 68–98 E), which catches swapped or zero
  coordinates. Ids are unique; departments are from a fixed list (`DEPARTMENTS` in `dataset.py`).
- `meta.verified: true` needs `meta.as_of`. `verified` is a statement by the operator about the whole list; no
  facility is verified on its own.
- A configured file that does not load stops the server at start (`python -m healstation.cli check-config` runs the
  same check). A server with no `FACILITIES_FILE` logs a warning that it is using the unchecked prototype list.

## Importing a registry extract

```bash
python scripts/import_facilities.py extract.csv --output /var/lib/healstation/facilities.json \
    --name "ABDM Health Facility Registry, Goa" --source "https://..." --licence "<the source's terms>" \
    --as-of 2026-11-30 [--verified] [--map name="Facility Name" --map latitude=Lat --map longitude=Long]
# then in .env:  FACILITIES_FILE=/var/lib/healstation/facilities.json
```

The input is a CSV or a JSON list. Column names are matched ignoring case and punctuation (`Facility Name`,
`hfr_id`, `Lat`, `ownership`, `specialties`, ...); `--map FIELD=COLUMN` names a column explicitly. Rows with no name,
no coordinates, coordinates outside India or a repeated id are skipped and counted in the report the command prints.
A capability column that is blank or not understood becomes `null`; a department the product does not know is
dropped and counted. Nothing about a person is read. `--verified` says you checked the extract against its source;
leave it off if you did not. The output is validated by the loader the server uses before it is written, and written
atomically.

## Travel time (CASE-09)

`estimated_travel_minutes` is the straight-line distance × 1.4 (road factor) ÷ an assumed average speed for the hour
in India (35 km/h at night, 25 in the morning rush, 30 by day, 22 in the evening), rounded **up** to 5 minutes, at
least 5. The figures are assumptions for a rural road, not measurements. The interface always writes "(estimate)".
The product has no endpoint that books, requests or dispatches an ambulance and never will (a test checks); the
worker calls 108.

## Open items

- A real registry import (ABDM HFR, data.gov.in) with its licence recorded; facility *capabilities* are only as good
  as the source's.
- Optional online refresh from OpenStreetMap (Overpass) cached locally: not built.
- Hindi and Marathi wording of the new notices is a draft for native-speaking clinicians to review.
