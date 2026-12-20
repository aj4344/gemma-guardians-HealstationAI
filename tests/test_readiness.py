"""The offline-readiness checks (OPS-02): each answers one question and never crashes the report."""

from __future__ import annotations

from collections import namedtuple
from pathlib import Path

import pytest

import config
from healstation import readiness
from healstation.readiness import Check
from healstation.settings import Settings
from healstation.store.crypto import new_key, write_key_file
from healstation.store.keyexport import fingerprint


def settings_in(tmp_path, **overrides):
    values = {"data_dir": tmp_path / "data", "kek_env": "", "kek_use_keyring": False, "kek_auto_create": False}
    values.update(overrides)
    return Settings(**values)


# ── Python ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("version", [(3, 10, 0), (3, 12, 4), (3, 13, 1)])
def test_supported_pythons_pass(version):
    assert readiness.check_python(version).status == "ok"


@pytest.mark.parametrize("version", [(3, 9, 18), (3, 14, 0), (2, 7, 18)])
def test_unsupported_pythons_fail_with_a_fix(version):
    check = readiness.check_python(version)
    assert check.status == "fail" and "Install Python 3.12" in check.fix


# ── speech and AI model ──────────────────────────────────────────────────────
def test_speech_model_cached(monkeypatch):
    calls = []

    def loader(model, **kwargs):
        calls.append(kwargs)

    check = readiness.check_speech(loader=loader)
    assert check.status == "ok" and calls[0]["local_files_only"] is True  # never allowed to download here


def test_speech_model_missing_fails_and_says_how_to_fix(monkeypatch):
    def loader(model, **kwargs):
        raise OSError("not in cache")

    check = readiness.check_speech(loader=loader)
    assert check.status == "fail" and "download_stt_model.py" in check.fix


class Reply:
    def __init__(self, models):
        self._models = models

    def raise_for_status(self):
        pass

    def json(self):
        return {"models": [{"name": name} for name in self._models]}


def test_model_present():
    assert readiness.check_model(get=lambda *a, **k: Reply([config.LOCAL_GEMMA_MODEL])).status == "ok"
    assert readiness.check_model(get=lambda *a, **k: Reply([config.LOCAL_GEMMA_MODEL + ":latest"])).status == "ok"


def test_model_not_pulled_is_a_warning_not_a_failure():
    check = readiness.check_model(get=lambda *a, **k: Reply(["llama3:8b"]))
    assert check.status == "warn" and "ollama pull" in check.fix and "llama3:8b" in check.detail


def test_ollama_down_is_a_warning_because_the_emergency_rules_still_work():
    def refuse(*args, **kwargs):
        raise ConnectionError("refused")

    check = readiness.check_model(get=refuse)
    assert check.status == "warn" and "emergency rules" in check.detail


# ── emergency rules, OCR, DICOM ──────────────────────────────────────────────
def test_emergency_rules_fire():
    assert readiness.check_guardrail().status == "ok"


def test_ocr_missing_language_data_is_named(monkeypatch):
    from healstation.ingest import ocr

    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "installed_languages", lambda: {"eng", "osd"})
    check = readiness.check_ocr()
    assert check.status == "warn" and "hin" in check.detail and "mar" in check.detail


def test_ocr_not_installed(monkeypatch):
    from healstation.ingest import ocr

    monkeypatch.setattr(ocr, "available", lambda: False)
    check = readiness.check_ocr()
    assert check.status == "warn" and "tesseract-ocr-hin" in check.fix


def test_ocr_complete(monkeypatch):
    from healstation.ingest import ocr

    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "installed_languages", lambda: set(config.OCR_LANGUAGES.split("+")) | {"osd"})
    assert readiness.check_ocr().status == "ok"


def _decoders(monkeypatch, missing):
    import pydicom.pixels as pixels
    from pydicom import uid

    real = pixels.get_decoder
    blocked = {getattr(uid, name) for name in missing}

    def fake(syntax):
        decoder = real(syntax)
        if syntax in blocked:
            return namedtuple("D", "is_available")(False)
        return decoder

    monkeypatch.setattr(pixels, "get_decoder", fake)


def test_dicom_all_decoders_present_in_this_environment():
    assert readiness.check_dicom().status == "ok"


def test_dicom_without_the_jpeg2000_decoder_warns_and_names_it(monkeypatch):
    _decoders(monkeypatch, ["JPEG2000Lossless"])
    check = readiness.check_dicom()
    assert check.status == "warn" and "JPEG 2000" in check.detail and "pylibjpeg" in check.fix


def test_dicom_that_cannot_read_uncompressed_scans_fails(monkeypatch):
    _decoders(monkeypatch, ["ExplicitVRLittleEndian"])
    assert readiness.check_dicom().status == "fail"


# ── disk, key, web app, configuration ────────────────────────────────────────
Usage = namedtuple("Usage", "total used free")


def test_disk_space_levels(tmp_path, monkeypatch):
    settings = settings_in(tmp_path)
    gb = 1024**3
    need, quota = settings.min_free_disk_bytes, settings.storage_quota_bytes
    for free, expected in [(need - 1, "fail"), (need + quota - 1, "warn"), (need + quota + gb, "ok")]:
        monkeypatch.setattr(readiness.shutil, "disk_usage", lambda path, free=free: Usage(10 * gb, 0, free))
        assert readiness.check_disk(settings).status == expected


def test_disk_check_works_before_the_data_folder_exists(tmp_path):
    settings = settings_in(tmp_path, data_dir=tmp_path / "not" / "yet" / "made")
    assert readiness.check_disk(settings).status in {"ok", "warn", "fail"}
    assert not (tmp_path / "not").exists()  # a check never creates anything


def test_key_missing_fails(tmp_path):
    check = readiness.check_key(settings_in(tmp_path, kek_file=tmp_path / "absent.key"))
    assert check.status == "fail" and "generate-key" in check.fix


def test_key_present_for_a_new_data_folder(tmp_path):
    key_file = tmp_path / "kek.key"
    key = new_key()
    write_key_file(key_file, key)
    check = readiness.check_key(settings_in(tmp_path, kek_file=key_file))
    assert check.status == "ok" and fingerprint(key) in check.detail
    assert Path(key_file).read_text() not in check.detail  # the key itself is never printed


def test_key_that_does_not_match_the_data_fails(tmp_path):
    key_file = tmp_path / "kek.key"
    write_key_file(key_file, new_key())
    settings = settings_in(tmp_path, kek_file=key_file)
    settings.data_dir.mkdir()
    (settings.data_dir / "key-check").write_text('{"fingerprint": "0000000000000000", "version": 1}')
    check = readiness.check_key(settings)
    assert check.status == "fail" and "import-key" in check.fix


def test_frontend_built_or_not(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FRONTEND_DIST_DIR", tmp_path / "dist")
    assert readiness.check_frontend().status == "warn"
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("<html></html>")
    assert readiness.check_frontend().status == "ok"


def test_unsafe_configuration_fails(tmp_path):
    check = readiness.check_settings(settings_in(tmp_path, api_host="0.0.0.0"))
    assert check.status == "fail" and "API_HOST" in check.detail


def test_safe_configuration_passes(tmp_path):
    assert readiness.check_settings(settings_in(tmp_path)).status in {"ok", "warn"}


# ── the report ───────────────────────────────────────────────────────────────
def test_a_check_that_raises_becomes_a_failed_check_not_a_crash(tmp_path, monkeypatch):
    def broken():
        raise RuntimeError("boom with /secret/path")

    monkeypatch.setattr(readiness, "check_guardrail", broken)
    results = readiness.run_checks(settings_in(tmp_path, kek_file=tmp_path / "x.key"))
    failed = [check for check in results if "could not run" in check.detail]
    assert failed and "RuntimeError" in failed[0].detail and "secret" not in failed[0].detail


def test_warnings_do_not_fail_but_failures_do():
    assert readiness.exit_code([Check("a", "ok", ""), Check("b", "warn", "")]) == 0
    assert readiness.exit_code([Check("a", "ok", ""), Check("b", "fail", "")]) == 1


def test_the_report_names_the_fix_only_where_something_is_wrong():
    text = readiness.render([Check("A", "ok", "fine", "ignored"), Check("B", "warn", "meh", "do this")])
    assert "[1/2] A" in text and "[OK]" in text and "[WARN]" in text
    assert "do this" in text and "ignored" not in text
