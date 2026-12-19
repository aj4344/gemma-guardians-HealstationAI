"""QA-05: the arithmetic of the imaging validation, and the product's honesty about not having done it yet."""

import json
import logging

from healstation.evaluation import imaging
from healstation.runtime import Runtime
from healstation.settings import Settings
from healstation.store.crypto import new_key


def rows(flag="possible_bleed", positives=10, negatives=10, caught=8, false_alarms=2):
    out = [{"study": f"p{i}", "truth": [flag], "predicted": [flag] if i < caught else []} for i in range(positives)]
    out += [{"study": f"n{i}", "truth": [], "predicted": [flag] if i < false_alarms else []} for i in range(negatives)]
    return out


def test_sensitivity_and_specificity_are_counted_per_finding_with_intervals():
    report = imaging.score(rows())
    bleed = report["findings"]["possible_bleed"]
    assert bleed["sensitivity"]["value"] == 0.8 and bleed["sensitivity"]["n"] == 10
    assert bleed["specificity"]["value"] == 0.8 and bleed["specificity"]["n"] == 10
    low, high = bleed["sensitivity"]["ci95"]
    assert 0.4 < low < 0.8 < high < 0.98  # ten studies say little: the interval is wide, and shown
    assert bleed["missed"] == ["p8", "p9"]
    assert report["studies"] == 20


def test_a_finding_nobody_had_has_no_sensitivity_rather_than_a_perfect_one():
    fracture = imaging.score(rows())["findings"]["possible_fracture"]
    assert fracture["positives"] == 0 and fracture["sensitivity"] == {"value": None, "n": 0, "ci95": None}
    assert fracture["specificity"]["value"] == 1.0


def test_twenty_studies_are_not_enough_evidence_and_two_hundred_are():
    assert imaging.score(rows())["enough_evidence"] is False
    big = imaging.score(rows(positives=100, negatives=100, caught=90, false_alarms=5))
    assert big["enough_evidence"] is True and big["findings"]["possible_bleed"]["enough_studies"] is True


def test_the_interval_never_leaves_zero_to_one():
    assert imaging.wilson(0, 5)[0] == 0.0 and imaging.wilson(5, 5)[1] == 1.0 and imaging.wilson(0, 0) is None


def test_validation_is_recorded_only_by_a_complete_signoff(tmp_path):
    path = tmp_path / "signoff.json"
    assert imaging.signoff_recorded(path) is False  # no file
    path.write_text("not json")
    assert imaging.signoff_recorded(path) is False
    path.write_text(json.dumps({"product_owner": "A", "clinician": "", "report": "r.md", "date": "2027-01-01"}))
    assert imaging.signoff_recorded(path) is False  # a clinician is missing
    path.write_text(json.dumps({"product_owner": "A", "clinician": "B", "report": "r.md", "date": "2027-01-01"}))
    assert imaging.signoff_recorded(path) is True


def test_the_template_in_the_repository_is_not_a_signoff():
    assert imaging.signoff_recorded() is False  # nothing has been validated or signed off
    template = imaging.SIGNOFF.with_name("signoff.template.json")
    assert imaging.signoff_recorded(template) is False


def test_the_api_says_the_assist_is_unvalidated(on_client, on_runtime):
    from tests.helpers import new_case

    body = on_client.get(f"/api/v2/cases/{new_case(on_client)}/assist").json()
    assert body["enabled"] is True and body["validated"] is False


def test_switching_the_assist_on_without_signoff_is_logged_loudly(tmp_path, caplog):
    settings = Settings(
        data_dir=tmp_path / "d", kek_use_keyring=False, kek_auto_create=False, enable_imaging_assist=True
    )
    runtime = Runtime(settings, kek=new_key())
    with caplog.at_level(logging.WARNING):
        runtime.start()
    runtime.stop()
    assert "QA-05" in caplog.text and "unvalidated" in caplog.text


def test_with_the_assist_off_there_is_no_warning(tmp_path, caplog):
    runtime = Runtime(Settings(data_dir=tmp_path / "d", kek_use_keyring=False, kek_auto_create=False), kek=new_key())
    with caplog.at_level(logging.WARNING):
        runtime.start()
    runtime.stop()
    assert "QA-05" not in caplog.text
