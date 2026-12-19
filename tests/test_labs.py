"""PDF-03, PDF-05, PDF-06: values are read by rules from known tests only, converted, summarised and dated."""

from datetime import date
from types import SimpleNamespace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from healstation.labs.catalogue import BY_KEY, CATALOGUE, norm_unit, normalise_name, to_canonical
from healstation.labs.parser import find_report_date, parse_page, parse_report
from healstation.labs.summary import WORD_LIMIT, age_days, build_summary, is_old
from tests.helpers import minimal_pdf, new_case, scanned_pdf, text_pdf, upload
from tests.lab_samples import SAMPLES

TODAY = date(2026, 3, 20)


def page(number, text, source="text", confidence=None):
    return SimpleNamespace(number=number, text=text, source=source, confidence=confidence)


# ── what is read ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", SAMPLES)
def test_sample_reports_are_read_exactly(name):
    text, expected = SAMPLES[name]
    results, _ = parse_page(text, 1)
    assert sorted((r.key, r.value_text, r.unit) for r in results) == sorted(expected)


def test_precision_and_recall_on_the_synthetic_set():
    found = wanted = correct = 0
    for text, expected in SAMPLES.values():
        results, _ = parse_page(text, 1)
        got = {(r.key, r.value_text, r.unit) for r in results}
        found, wanted, correct = found + len(got), wanted + len(expected), correct + len(got & set(expected))
    assert correct / found >= 0.95 and correct / wanted >= 0.85


def test_every_value_is_a_substring_of_its_source_text():
    """INV-8: nothing in a result was invented; each number can be found in the line it came from."""
    for text, _ in SAMPLES.values():
        for result in parse_page(text, 1)[0]:
            assert result.value_text in result.source_text and result.source_text.strip()
            if result.unit and not result.unit_assumed:
                assert result.unit.replace(" ", "") in result.source_text.replace(" ", "")


def test_names_that_are_not_tests_are_never_extracted():
    text = "Potassium chloride 500 mg\nHaemoglobin A1c test advised\nSodium bicarbonate tablets 2\nSodium 138 mg\n"
    results, _ = parse_page(text, 1)
    assert [r.key for r in results] == ["sodium"] and results[0].unit == "mg"
    assert results[0].canonical_value is None  # "mg" is not a unit sodium can be converted from


def test_a_number_in_the_wrong_place_is_not_read_as_a_result():
    assert parse_page("Patient aged 45 years, weight 62 kg, BP 130/85", 1)[0] == []
    assert parse_page("Potassium", 1)[0] == []
    assert parse_page("Potassium: see attached", 1)[0] == []


def test_implausible_numbers_are_counted_not_kept():
    results, skipped = parse_page("Creatinine 71 mg/dL\nPotassium 71 mmol/L\nHaemoglobin 0.2 g/dL", 1)
    assert results == [] and skipped == 3


def test_decimal_comma_indian_grouping_and_devanagari_digits():
    results, _ = parse_page("K+ 7,1 mmol/L\nPlatelets 1,50,000 /cumm\nहीमोग्लोबिन ९.५ g/dL", 1)
    assert [(r.key, r.value, r.canonical_value) for r in results] == [
        ("potassium", 7.1, 7.1),
        ("platelets", 150000.0, 150000.0),
        ("haemoglobin", 9.5, 9.5),
    ]


def test_short_symbols_need_a_real_unit():
    assert parse_page("K 5.5\nNA 140\nNa 138", 1)[0] == []
    assert [r.key for r in parse_page("K 5.5 mmol/L", 1)[0]] == ["potassium"]


def test_repeated_values_are_listed_once_across_pages():
    report = parse_report([page(1, "Hb 9.5 g/dL"), page(2, "Haemoglobin 9.5 g/dL\nHb 10.1 g/dL")])
    assert [(r.value_text, r.page) for r in report.results] == [("9.5", 1), ("10.1", 2)]


# ── units ────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "key, value, unit, expected",
    [
        ("glucose", 5.5, "mmol/L", 99.1),
        ("glucose", 100, "mg/dL", 100),
        ("creatinine", 88.4, "µmol/L", 1.0),
        ("creatinine", 1.0, "mg%", 1.0),
        ("haemoglobin", 95, "g/L", 9.5),
        ("haemoglobin", 9.5, "gm%", 9.5),
        ("platelets", 1.5, "Lakhs/cu.mm", 150000),
        ("platelets", 150, "x10³/µL", 150000),
        ("platelets", 150, "10^9/L", 150000),
        ("platelets", 150000, "/cumm", 150000),
        ("wbc", 11.2, "10^3/uL", 11200),
        ("wbc", 11200, "cells/cumm", 11200),
        ("calcium", 2.5, "mmol/L", 10.02),
        ("lactate", 36, "mg/dL", 4.0),
        ("potassium", 6.0, "mEq/L", 6.0),
    ],
)
def test_unit_conversions(key, value, unit, expected):
    canonical = to_canonical(BY_KEY[key], value, unit)
    assert canonical is not None and canonical[0] == pytest.approx(expected, rel=0.01)
    assert canonical[1] == BY_KEY[key].unit


def test_unknown_units_are_not_converted():
    assert to_canonical(BY_KEY["potassium"], 7.1, "mg/dL") is None
    assert to_canonical(BY_KEY["troponin"], 0.5, "ng/mL") is None  # judged against the report's own limit


def test_a_missing_unit_is_assumed_and_labelled():
    results, _ = parse_page("Platelet Count 90000\nRBS 28\nHaemoglobin 9.5", 1)
    assert all(r.unit_assumed for r in results)
    platelets, glucose, haemoglobin = results
    assert platelets.canonical_value == 90000 and glucose.unit == "mmol/L" and haemoglobin.unit == "g/dL"


def test_unit_spellings_normalise():
    assert norm_unit("Lakhs/cu.mm") == norm_unit("lakh/cumm") == "lakh/cumm"
    assert norm_unit("x10³/µL") == norm_unit("x10^3/uL")
    assert normalise_name("S. Creatinine (Serum)") == "s creatinine serum"


# ── flags and ranges ─────────────────────────────────────────────────────────────


def test_flags_come_from_the_report_not_from_us():
    results, _ = parse_page(
        "Haemoglobin 9.5 g/dL 12.0 - 15.5\nSodium 140 mmol/L 135 - 145\nPotassium 7.1 mmol/L\nWBC 14,000 /cumm 4000-11000 H",
        1,
    )
    flags = {r.key: (r.flag, r.flag_source) for r in results}
    assert flags == {
        "haemoglobin": ("low", "report_range"),
        "sodium": ("normal", "report_range"),
        "potassium": (None, None),  # no range and no marker: never guessed
        "wbc": ("high", "report_marker"),
    }


def test_range_text_is_kept_as_printed():
    results, _ = parse_page("Haemoglobin 9.5 g/dL 12.0 - 15.5\nTroponin I 0.08 ng/mL < 0.04\nINR 1.1 0.8 to 1.2", 1)
    assert [r.ref_text for r in results] == ["12.0–15.5", "<0.04", "0.8–1.2"]


def test_a_low_confidence_scan_marks_values_to_check():
    report = parse_report([page(1, "Potassium 7.1 mmol/L", "ocr", 41.0), page(2, "Sodium 140 mmol/L", "ocr", 93.0)])
    assert [(r.key, r.ocr, r.verify) for r in report.results] == [("potassium", True, True), ("sodium", True, False)]


# ── dates (PDF-06) ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Reported on: 14/03/2026", ("2026-03-14", "reported")),
        ("Report Date : 14-Mar-2026", ("2026-03-14", "reported")),
        ("Sample Collected: 2026-03-10", ("2026-03-10", "collected")),
        ("Collection date 05.03.26", ("2026-03-05", "collected")),
        ("Date: 1 March 2026", ("2026-03-01", "other")),
        ("Reported 14/03/2026\nCollected 12/03/2026", ("2026-03-14", "reported")),
        ("Collected 12/03/2026\nDate 15/03/2026", ("2026-03-12", "collected")),
        ("no date here", (None, None)),
        ("Reported on: 14/03/2031", (None, None)),  # in the future: an OCR slip, not a date
        ("Reported on: 31/02/2026", (None, None)),  # not a real day
        ("Reported on: 14/03/1990", (None, None)),
    ],
)
def test_report_dates(text, expected):
    assert find_report_date([text], today=TODAY) == expected


def test_old_results_are_labelled_and_a_missing_date_is_not_old():
    assert age_days("2026-02-18", TODAY) == 30 and not is_old("2026-02-18", 30, TODAY)
    assert is_old("2026-02-17", 30, TODAY)
    assert not is_old(None, 30, TODAY) and age_days("garbage", TODAY) is None


# ── summary (PDF-05) ─────────────────────────────────────────────────────────────


def _report(text, today=TODAY):
    return parse_report([page(1, text)], today).as_dict()


def test_summary_lists_abnormal_first_and_keeps_numbers_as_printed():
    text, _ = SAMPLES["classic table"]
    summary = build_summary(_report(text), "en", 30, pages=1, today=TODAY)
    body = summary["text"]
    assert body.index("Abnormal:") < body.index("Within range:")
    assert body.index("Within range:") < body.index("Creatinine 1.1 mg/dL")  # the one normal value comes last
    for printed in ("9.5", "11,200", "1.2 Lakh/cumm", "12.0–15.5", "4000–11000"):
        assert printed in body
    assert summary["abnormal"] == 4 and summary["values"] == 5 and not summary["old_result"]
    assert "dated 2026-03-14" in body


@pytest.mark.parametrize("language, marker", [("en", "Abnormal:"), ("hi", "असामान्य:"), ("mr", "असामान्य:")])
def test_summary_is_localised_with_original_values(language, marker):
    text, _ = SAMPLES["classic table"]
    summary = build_summary(_report(text), language, 30, today=TODAY)
    assert marker in summary["text"] and "9.5 g/dL" in summary["text"] and "11,200 /cumm" in summary["text"]


def test_summary_stays_within_the_word_limit_and_says_what_it_left_out():
    rows = "\n".join(f"Haemoglobin {7 + i / 10:.1f} g/dL 12.0 - 15.5" for i in range(60))
    summary = build_summary(_report(rows), "en", 30, today=TODAY)
    assert summary["words"] <= WORD_LIMIT and "more." in summary["text"]


def test_an_old_report_says_so_in_every_language():
    report = _report("Reported on: 01/01/2026\nPotassium 7.1 mmol/L 3.5 - 5.1")
    for language, phrase in (("en", "Old result"), ("hi", "पुरानी रिपोर्ट"), ("mr", "जुना अहवाल")):
        summary = build_summary(report, language, 30, today=TODAY)
        assert summary["old_result"] and phrase in summary["text"] and summary["age_days"] == 78


def test_a_report_with_nothing_readable_says_so():
    summary = build_summary(_report("Prescription: rest and fluids"), "en", 30, today=TODAY)
    assert "No known lab values" in summary["text"] and summary["values"] == 0


def test_unclear_scans_and_assumed_units_are_called_out():
    report = parse_report([page(1, "Potassium 7.1 mmol/L\nPlatelet Count 90000", "ocr", 40.0)], TODAY).as_dict()
    text = build_summary(report, "en", 30, today=TODAY)["text"]
    assert "check the number, scan unclear" in text and "unit assumed" in text


@settings(max_examples=60, deadline=None)
@given(st.text(max_size=400))
def test_the_parser_never_raises_on_arbitrary_text(text):
    results, skipped = parse_page(text, 1)
    assert skipped >= 0 and all(r.value_text in r.source_text for r in results)
    build_summary(parse_report([page(1, text)], TODAY).as_dict(), "en", 30, today=TODAY)


@settings(max_examples=40, deadline=None)
@given(
    st.sampled_from([t.key for t in CATALOGUE]),
    st.floats(min_value=0, max_value=1e7, allow_nan=False),
    st.sampled_from(["mg/dL", "mmol/L", "/cumm", "g/dL", "%", "x10^3/uL", ""]),
)
def test_arbitrary_values_never_break_the_parser(key, value, unit):
    name = BY_KEY[key].aliases[0]
    results, _ = parse_page(f"{name} {value:.2f} {unit} 1.0 - 2.0", 1)
    for result in results:
        assert result.value_text in result.source_text and result.key == key


# ── through the API ──────────────────────────────────────────────────────────────


def _process(client, runtime, data):
    case_id = new_case(client)
    response = upload(client, case_id, data, filename="lab.pdf", content_type="application/pdf")
    body = response.json()
    runtime.queue.wait(body["job_id"], timeout=60)
    return case_id, body["attachment_id"]


def test_a_text_pdf_yields_a_lab_table_and_summary_over_the_api(client, runtime):
    text, expected = SAMPLES["classic table"]
    case_id, attachment_id = _process(client, runtime, text_pdf(text.splitlines()))
    status = client.get(f"/api/v2/cases/{case_id}/attachments/{attachment_id}").json()
    assert status["stage"] == "READY"
    assert status["summary"]["lab_values"] == 5 and status["summary"]["abnormal_values"] == 4
    assert status["summary"]["report_date"] == "2026-03-14"
    assert "Haemoglobin" not in str(status) and "Sunita" not in str(status)  # the status carries counts only

    labs = client.get(f"/api/v2/cases/{case_id}/attachments/{attachment_id}/labs", headers={"Accept-Language": "hi"})
    body = labs.json()
    assert labs.status_code == 200 and body["report_date"] == "2026-03-14"
    assert sorted((r["key"], r["value_text"]) for r in body["results"]) == sorted(
        (key, value) for key, value, _unit in expected
    )
    assert "असामान्य:" in body["summary"]["text"] and "9.5 g/dL" in body["summary"]["text"]
    assert labs.headers["cache-control"] == "no-store"


def test_a_scanned_pdf_gives_the_same_values_through_ocr(client, runtime):
    from healstation.ingest import ocr

    if not ocr.available():
        pytest.skip("tesseract is not installed")
    case_id, attachment_id = _process(
        client, runtime, scanned_pdf([["Potassium 7.1 mmol/L 3.5 - 5.1", "Haemoglobin 9.5 g/dL 12.0 - 15.5"]])
    )
    body = client.get(f"/api/v2/cases/{case_id}/attachments/{attachment_id}/labs").json()
    assert {(r["key"], r["value_text"]) for r in body["results"]} == {("potassium", "7.1"), ("haemoglobin", "9.5")}
    assert all(r["ocr"] for r in body["results"])


def test_labs_are_404_for_a_photo_a_pending_file_and_other_cases(client, runtime):
    from tests.helpers import png_bytes

    case_id = new_case(client)
    photo = upload(client, case_id, png_bytes(), filename="p.png").json()
    runtime.queue.wait(photo["job_id"], timeout=20)
    assert client.get(f"/api/v2/cases/{case_id}/attachments/{photo['attachment_id']}/labs").status_code == 404
    other_case, attachment_id = _process(client, runtime, minimal_pdf("Potassium 7.1 mmol/L 3.5 - 5.1 and more"))
    assert client.get(f"/api/v2/cases/{new_case(client)}/attachments/{attachment_id}/labs").status_code == 404
    assert client.get(f"/api/v2/cases/{other_case}/attachments/{attachment_id}/labs").status_code == 200


def test_the_lab_table_is_encrypted_at_rest_and_erased_with_the_case(client, runtime):
    case_id, attachment_id = _process(client, runtime, text_pdf(["Potassium 7.1 mmol/L 3.5 - 5.1"]))
    database = runtime.settings.data_dir.rglob("*.db")
    assert not any(b"Potassium" in path.read_bytes() or b"7.1" in path.read_bytes() for path in database)
    assert client.delete(f"/api/v2/cases/{case_id}").status_code == 204
    assert client.get(f"/api/v2/cases/{case_id}/attachments/{attachment_id}/labs").status_code == 404


def test_the_labs_endpoint_names_each_test_in_the_requested_language(client, runtime):
    from tests.helpers import new_case, text_pdf, upload

    case_id = new_case(client)
    response = upload(
        client,
        case_id,
        text_pdf(["Potassium 4.1 mmol/L 3.5 - 5.1"]),
        filename="lab.pdf",
        content_type="application/pdf",
    )
    runtime.queue.wait(response.json()["job_id"], timeout=60)
    url = f"/api/v2/cases/{case_id}/attachments/{response.json()['attachment_id']}/labs"
    names = {
        lang: client.get(url, headers={"Accept-Language": lang}).json()["results"][0]["name"]
        for lang in ("en", "hi", "mr")
    }
    assert names["en"] == "Potassium" and names["hi"] != names["en"] and names["mr"] != names["en"]
