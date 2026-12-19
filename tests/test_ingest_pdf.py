"""PDF-01, PDF-02: reports are parsed in a sandbox, scans are read by OCR, and nothing hostile gets out."""

import dataclasses
import io
import logging
import signal
import subprocess
import sys
import time

import pytest

from healstation.ingest import ocr
from healstation.ingest.pdf import sandbox
from healstation.ingest.pdf.extract import extract_document
from healstation.ingest.pdf.sandbox import PdfRejected, run_worker
from healstation.settings import Settings
from tests.helpers import minimal_pdf, new_case, scanned_pdf, upload

needs_ocr = pytest.mark.skipif(not ocr.available(), reason="tesseract is not installed")
REPORT = ["Potassium 7.1 mmol/L 3.5 - 5.1", "Sodium 140 mmol/L 135 - 145", "Haemoglobin 9.5 g/dL 12.0 - 15.5"]
LONG_TEXT = "Potassium 7.1 mmol/L (3.5 - 5.1) Sodium 140 mmol/L Haemoglobin 9.5 g/dL"
SENTINEL = "zebra-striped rash on my left elbow"


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "data", kek_use_keyring=False, kek_auto_create=False)


def _source(data: bytes):
    return lambda: io.BytesIO(data)


def _text(data: bytes, **limits):
    args = {"max_bytes": 20 << 20, "cpu_seconds": 30, "memory_mb": 512, "timeout": 60, "extra": {"max_pages": 50}}
    args.update(limits)
    return run_worker("text", io.BytesIO(data), **args)


# ── the sandbox ──────────────────────────────────────────────────────────────────


def test_worker_returns_the_text_layer_per_page():
    reply = _text(minimal_pdf(LONG_TEXT))
    assert reply.header["pages"] == 1 and "Potassium 7.1 mmol/L" in reply.header["text"][0]


def test_worker_refuses_garbage_and_encrypted_files():
    with pytest.raises(PdfRejected) as garbage:
        _text(b"%PDF-1.4 not really\n%%EOF")
    assert garbage.value.code == "PDF_UNREADABLE"

    from tests.hostile import pdf_encrypted

    with pytest.raises(PdfRejected) as locked:
        _text(pdf_encrypted())
    assert locked.value.code == "PDF_ENCRYPTED"


def test_worker_is_held_to_its_memory_limit():
    # The same file that parses with a normal budget must fail when the budget is tiny: proof the limit is applied.
    assert _text(minimal_pdf(LONG_TEXT), memory_mb=512).header["ok"]
    with pytest.raises(PdfRejected) as caught:
        _text(minimal_pdf(LONG_TEXT), memory_mb=24)
    assert caught.value.code == "PDF_UNREADABLE"


def test_worker_limits_kill_a_busy_loop_by_cpu_time():
    code = (
        "import importlib.util, sys\n"
        f"spec = importlib.util.spec_from_file_location('w', {str(sandbox.WORKER)!r})\n"
        "w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)\n"
        "w._limit(1, 512)\n"
        "while True: pass\n"
    )
    started = time.monotonic()
    result = subprocess.run([sys.executable, "-I", "-c", code], timeout=20, capture_output=True)  # noqa: S603
    assert result.returncode in (-signal.SIGXCPU, -signal.SIGKILL, 128 + signal.SIGXCPU)
    assert time.monotonic() - started < 8


def _alive(pid: int) -> bool:
    """True while the process runs; a killed process nobody has reaped yet (a zombie) counts as gone."""
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        try:
            with open(f"/proc/{pid}/stat") as stat:
                if stat.read().rsplit(")", 1)[1].split()[0] == "Z":
                    return False
        except OSError:
            return False
        time.sleep(0.05)
    return True


def _fake_worker(monkeypatch, tmp_path, body: str):
    script = tmp_path / "fake_worker.py"
    script.write_text(body)
    monkeypatch.setattr(sandbox, "WORKER", script)
    return script


def test_a_worker_that_hangs_is_killed_with_its_children(monkeypatch, tmp_path):
    marker = tmp_path / "child.pid"
    _fake_worker(
        monkeypatch,
        tmp_path,
        "import os, subprocess, sys, time\n"
        f"child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])\n"
        f"open({str(marker)!r}, 'w').write(str(child.pid))\n"
        "time.sleep(600)\n",
    )
    started = time.monotonic()
    with pytest.raises(PdfRejected) as caught:
        _text(minimal_pdf(), timeout=1.5)
    assert caught.value.code == "PDF_UNREADABLE" and time.monotonic() - started < 10
    assert not _alive(int(marker.read_text()))  # the grandchild died with the process group


def test_a_worker_that_floods_stdout_is_cut_off(monkeypatch, tmp_path):
    _fake_worker(
        monkeypatch, tmp_path, "import sys\nwhile True:\n    sys.stdout.write('x' * 65536)\n    sys.stdout.flush()\n"
    )
    started = time.monotonic()
    with pytest.raises(PdfRejected):
        run_worker(
            "text",
            io.BytesIO(minimal_pdf()),
            max_bytes=1 << 20,
            cpu_seconds=10,
            memory_mb=512,
            timeout=30,
            extra={"max_pages": 5},
            max_reply=1 << 20,
        )
    assert time.monotonic() - started < 10


def test_a_worker_that_crashes_is_an_unreadable_file_not_a_server_error(monkeypatch, tmp_path):
    _fake_worker(monkeypatch, tmp_path, "import os\nos.abort()\n")
    with pytest.raises(PdfRejected) as caught:
        _text(minimal_pdf())
    assert caught.value.code == "PDF_UNREADABLE"


def test_the_worker_runs_in_an_empty_directory_with_a_minimal_environment(monkeypatch, tmp_path):
    secret_env = "HS_TEST_SECRET"
    monkeypatch.setenv(secret_env, "do-not-leak")
    out = tmp_path / "seen.json"
    _fake_worker(
        monkeypatch,
        tmp_path,
        "import json, os, sys\n"
        f"json.dump({{'cwd': os.listdir('.'), 'env': sorted(os.environ)}}, open({str(out)!r}, 'w'))\n"
        "sys.stdout.write(json.dumps({'ok': True, 'pages': 1, 'text': ['x']}) + '\\n')\n",
    )
    _text(minimal_pdf())
    import json

    seen = json.loads(out.read_text())
    assert seen["cwd"] == [] and secret_env not in seen["env"]


# ── page text ────────────────────────────────────────────────────────────────────


def test_pages_with_a_text_layer_are_not_ocrd(settings, monkeypatch):
    monkeypatch.setattr(ocr, "read_page", lambda *a, **k: pytest.fail("OCR must not run on a text page"))
    document = extract_document(_source(minimal_pdf(LONG_TEXT)), settings)
    [page] = document.pages
    assert page.source == "text" and "Potassium 7.1" in page.text and page.status == "ok"
    assert document.summary()["ocr_pages"] == 0 and document.summary()["text_pages"] == 1


@needs_ocr
def test_a_scanned_page_is_read_by_ocr_with_a_confidence(settings):
    document = extract_document(_source(scanned_pdf([REPORT])), settings)
    [page] = document.pages
    assert page.source == "ocr" and page.status == "ok"
    assert "Potassium 7.1 mmol/L" in page.text and "Haemoglobin 9.5" in page.text
    assert page.confidence is not None and page.confidence > 80
    summary = document.summary()
    assert summary["ocr_pages"] == 1 and summary["ocr_confidence"] > 80 and summary["not_processed_pages"] == []


@needs_ocr
def test_pages_beyond_the_ocr_cap_are_listed_not_silently_dropped(settings):
    capped = dataclasses.replace(settings, max_ocr_pages=1)
    document = extract_document(_source(scanned_pdf([REPORT, REPORT, REPORT])), capped)
    assert [p.status for p in document.pages] == ["ok", "not_processed", "not_processed"]
    assert document.summary()["not_processed_pages"] == [2, 3] and document.pages[1].text == ""


def test_scans_are_reported_when_ocr_is_not_available(settings, monkeypatch):
    monkeypatch.setattr(ocr, "usable_languages", lambda wanted: "")
    document = extract_document(_source(scanned_pdf([REPORT])), settings)
    assert [p.status for p in document.pages] == ["ocr_unavailable"]
    assert document.summary()["not_processed_pages"] == [1]


def test_a_failing_ocr_marks_the_page_instead_of_failing_the_report(settings, monkeypatch):
    monkeypatch.setattr(ocr, "usable_languages", lambda wanted: "eng")

    def boom(*args, **kwargs):
        raise ocr.OcrFailed("tesseract crashed")

    monkeypatch.setattr(ocr, "read_page", boom)
    document = extract_document(_source(scanned_pdf([REPORT, REPORT])), settings)
    assert [p.status for p in document.pages] == ["ocr_failed", "ocr_failed"]


def test_progress_and_cancellation_are_honoured(settings, monkeypatch):
    monkeypatch.setattr(ocr, "usable_languages", lambda wanted: "eng")
    monkeypatch.setattr(ocr, "read_page", lambda *a, **k: ocr.OcrPage("text", 90.0, 3))
    seen = []

    class Cancelled(Exception):
        pass

    def check():
        if len(seen) == 2:
            raise Cancelled

    with pytest.raises(Cancelled):
        extract_document(
            _source(scanned_pdf([REPORT] * 3)),
            settings,
            progress=lambda stage, fraction: seen.append(fraction),
            check=check,
        )
    assert seen == [0.0, pytest.approx(1 / 3)]


# ── through the API (job, storage, privacy) ──────────────────────────────────────


def _process(client, runtime, data):
    case_id = new_case(client)
    response = upload(client, case_id, data, filename="Ramesh_lab_report.pdf", content_type="application/pdf")
    assert response.status_code == 202, response.text
    body = response.json()
    job = runtime.queue.wait(body["job_id"], timeout=60)
    view = client.get(f"/api/v2/cases/{case_id}/attachments/{body['attachment_id']}").json()
    return case_id, body["attachment_id"], view, job


def test_a_pdf_becomes_ready_with_stored_text_and_no_raw_file(client, runtime):
    case_id, attachment_id, view, job = _process(client, runtime, minimal_pdf(LONG_TEXT))
    assert job.status == "SUCCEEDED" and view["stage"] == "READY"
    assert view["summary"]["type"] == "report" and view["summary"]["pages"] == 1
    assert "Ramesh" not in str(view) and "Potassium" not in str(view)  # no filename, no content in the status

    [derivative] = runtime.attachments.derivatives(case_id, attachment_id, type_="text")
    assert "Potassium 7.1 mmol/L" in derivative["content"]["pages"][0]["text"]
    assert derivative["content"]["pages"][0]["source"] == "text"
    # INV-6: the original upload is gone; only encrypted derivatives remain, and none holds the plain text.
    for path in runtime.blobs.cases_dir.rglob("*"):
        if path.is_file():
            assert b"Potassium" not in path.read_bytes() and b"%PDF" not in path.read_bytes()


@needs_ocr
def test_a_scanned_pdf_is_read_end_to_end(client, runtime):
    case_id, attachment_id, view, job = _process(client, runtime, scanned_pdf([REPORT]))
    assert job.status == "SUCCEEDED" and view["stage"] == "READY"
    assert view["summary"]["ocr_pages"] == 1 and view["summary"]["ocr_confidence"] > 80
    [derivative] = runtime.attachments.derivatives(case_id, attachment_id, type_="text")
    assert "Potassium 7.1" in derivative["content"]["pages"][0]["text"]


def test_rejected_pdfs_report_a_localised_reason(client, runtime):
    from tests.hostile import pdf_encrypted, pdf_many_pages

    _, _, locked, _ = _process(client, runtime, pdf_encrypted())
    assert locked["stage"] == "REJECTED" and locked["reason_code"] == "PDF_ENCRYPTED" and locked["message_localized"]
    _, _, long, _ = _process(client, runtime, pdf_many_pages(80))
    assert long["reason_code"] == "PDF_TOO_MANY_PAGES"


def test_pdf_text_never_reaches_the_logs(client, runtime, caplog):
    caplog.set_level(logging.DEBUG)
    _process(client, runtime, minimal_pdf(f"Remarks: {SENTINEL} and more words to pass the scan threshold"))
    logged = "\n".join(entry.getMessage() + str(entry.exc_text) for entry in caplog.records)
    assert SENTINEL not in logged and "Ramesh" not in logged
    assert any(entry.name.startswith("healstation") for entry in caplog.records)


def test_the_api_stays_responsive_while_a_pdf_is_being_parsed(client, runtime, monkeypatch):
    """RES-01 / PDF-01: parsing runs outside the request path and outside the server process."""
    from tests.hostile import pdf_flate_bomb

    case_id = new_case(client)
    response = upload(client, case_id, pdf_flate_bomb(), filename="x.pdf", content_type="application/pdf")
    assert response.status_code == 202
    started = time.monotonic()
    assert client.get("/api/v2/health/live").status_code == 200
    assert time.monotonic() - started < 1.0
    runtime.queue.wait(response.json()["job_id"], timeout=60)
