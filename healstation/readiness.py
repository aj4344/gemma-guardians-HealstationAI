"""Is this machine ready to run without the internet? (OPS-02)

One function per question, each returning a :class:`Check` so the answers can be tested and printed the same
way by ``check_offline_ready.py`` (people) and the installers (scripts). A *fail* means the product cannot do
its job; a *warn* means one feature is missing and says which.
"""

from __future__ import annotations

import shutil
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Status = Literal["ok", "warn", "fail"]
SUPPORTED_PYTHON = ((3, 10), (3, 13))
GB = 1024**3

# Transfer syntaxes a rural scanner is likely to produce, with the reason it matters if one cannot be read.
DICOM_SYNTAXES = (
    ("ExplicitVRLittleEndian", "uncompressed scans", True),
    ("JPEGBaseline8Bit", "JPEG baseline", False),
    ("JPEGLossless", "JPEG lossless", False),
    ("JPEGLSLossless", "JPEG-LS", False),
    ("JPEG2000Lossless", "JPEG 2000", False),
    ("RLELossless", "RLE", False),
)


@dataclass(frozen=True)
class Check:
    name: str
    status: Status
    detail: str
    fix: str = ""


def check_python(version: tuple[int, ...] | None = None) -> Check:
    found = tuple((version or sys.version_info)[:2])
    low, high = SUPPORTED_PYTHON
    label = ".".join(str(part) for part in found)
    if low <= found <= high:
        return Check("Python", "ok", f"{label} (supported: 3.10 to 3.13)")
    return Check(
        "Python", "fail", f"{label} is not supported (3.10 to 3.13)", "Install Python 3.12 and recreate the venv."
    )


def check_speech(settings=None, *, loader: Callable | None = None) -> Check:
    import config

    model = config.STT_MODEL_PATH or config.STT_MODEL_SIZE
    name = f"Speech-to-text ({model})"
    try:
        if loader is None:
            from faster_whisper import WhisperModel as loader  # noqa: N813
        started = time.monotonic()
        loader(model, device=config.STT_DEVICE, compute_type=config.STT_COMPUTE, local_files_only=True)
    except Exception as error:  # noqa: BLE001 - every failure here means "not usable offline"
        return Check(
            name, "fail", f"cannot load offline: {error}", "Run `python download_stt_model.py` once while online."
        )
    return Check(name, "ok", f"loaded in {time.monotonic() - started:.1f}s with no internet")


def check_model(*, get: Callable | None = None) -> Check:
    import config

    name = f"AI model ({config.LOCAL_GEMMA_MODEL})"
    try:
        if get is None:
            import requests

            get = requests.get
        response = get(f"{config.OLLAMA_BASE_URL}/api/tags", timeout=5)
        response.raise_for_status()
        pulled = {entry.get("name") for entry in response.json().get("models", [])}
    except Exception as error:  # noqa: BLE001
        return Check(
            name,
            "warn",
            f"Ollama not reachable at {config.OLLAMA_BASE_URL} ({type(error).__name__}); assessments use the built-in emergency rules only",
            "Start Ollama (`ollama serve`).",
        )
    if config.LOCAL_GEMMA_MODEL in pulled or f"{config.LOCAL_GEMMA_MODEL}:latest" in pulled:
        return Check(name, "ok", "Ollama is running and the model is pulled")
    return Check(
        name,
        "warn",
        f"Ollama is running but the model is not pulled (have: {', '.join(sorted(p for p in pulled if p)) or 'none'})",
        f"Run `ollama pull {config.LOCAL_GEMMA_MODEL}` while online.",
    )


def check_guardrail() -> Check:
    from healstation.triage.guardrails import evaluate_red_flag_guardrail

    result = evaluate_red_flag_guardrail("I have pain in my heart and breathlessness")
    if result["apply_guardrail"]:
        return Check(
            "Emergency rules", "ok", f"cardiac red flag recognised ({', '.join(result['matched_categories'])})"
        )
    return Check(
        "Emergency rules", "fail", "the red-flag guardrail did not fire for cardiac symptoms", "Reinstall; do not use."
    )


def check_ocr() -> Check:
    import config
    from healstation.ingest import ocr

    wanted = config.OCR_LANGUAGES.split("+")
    if not ocr.available():
        return Check(
            "OCR (scanned reports)",
            "warn",
            "Tesseract is not installed: scanned PDF pages and report photos cannot be read (text PDFs still work)",
            "Linux: sudo apt install tesseract-ocr tesseract-ocr-hin tesseract-ocr-mar. Windows: the UB-Mannheim installer, with Hindi and Marathi.",
        )
    missing = [language for language in wanted if language not in ocr.installed_languages()]
    if missing:
        return Check(
            "OCR (scanned reports)",
            "warn",
            f"Tesseract lacks language data: {', '.join(missing)}",
            "Install the matching tesseract-ocr-<code> packages (hin, mar) or the language files.",
        )
    return Check("OCR (scanned reports)", "ok", f"Tesseract with {', '.join(wanted)}")


def check_dicom() -> Check:
    name = "CT / X-ray (DICOM)"
    try:
        import pydicom
        from pydicom import uid
        from pydicom.pixels import get_decoder
    except ImportError as error:
        return Check(
            name,
            "warn",
            f"pydicom is not installed ({error.name}): scans cannot be read",
            "pip install -r requirements.lock",
        )
    unreadable, optional = [], []
    for attribute, label, required in DICOM_SYNTAXES:
        try:
            available = get_decoder(getattr(uid, attribute)).is_available
        except Exception:  # noqa: BLE001
            available = False
        if not available:
            (unreadable if required else optional).append(label)
    if unreadable:
        return Check(name, "fail", f"cannot decode {', '.join(unreadable)}", "pip install -r requirements.lock")
    if optional:
        return Check(
            name,
            "warn",
            f"pydicom {pydicom.__version__}; no decoder for {', '.join(optional)}: such scans will be refused",
            "pip install pylibjpeg pylibjpeg-openjpeg pylibjpeg-libjpeg",
        )
    return Check(name, "ok", f"pydicom {pydicom.__version__}; every common transfer syntax can be decoded")


def check_disk(settings) -> Check:
    folder = Path(settings.data_dir)
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    free = shutil.disk_usage(folder).free
    need = settings.min_free_disk_bytes
    quota = settings.storage_quota_bytes
    summary = f"{free / GB:.1f} GB free (uploads are refused below {need / GB:.1f} GB; case quota {quota / GB:.1f} GB)"
    if free < need:
        return Check("Disk space", "fail", summary, "Free some space or point DATA_DIR at a bigger drive.")
    if free < need + quota:
        return Check(
            "Disk space",
            "warn",
            summary + " - the quota could not be filled",
            "Lower CASE_STORAGE_QUOTA_GB or add space.",
        )
    return Check("Disk space", "ok", summary)


def check_key(settings) -> Check:
    from healstation.cli import current_kek
    from healstation.store.crypto import CryptoError
    from healstation.store.keycheck import recorded_fingerprint
    from healstation.store.keyexport import fingerprint

    try:
        kek = current_kek(settings)
    except CryptoError as error:
        return Check(
            "Encryption key",
            "fail",
            str(error),
            "Create it with `python -m healstation.cli generate-key --out FILE` and set KEK_FILE.",
        )
    recorded = recorded_fingerprint(Path(settings.data_dir))
    label = fingerprint(kek)
    if recorded is not None and recorded != label:
        return Check(
            "Encryption key",
            "fail",
            f"the key (fingerprint {label}) is not the one this data was created with ({recorded})",
            "Use the original key, or `import-key` from the sealed export.",
        )
    return Check("Encryption key", "ok", f"found, fingerprint {label}" + ("" if recorded else " (new data folder)"))


def check_frontend() -> Check:
    import config

    if (Path(config.FRONTEND_DIST_DIR) / "index.html").is_file():
        return Check("Web app", "ok", "built")
    return Check(
        "Web app",
        "warn",
        "frontend/dist is missing: only the API would be served",
        "cd frontend && npm ci && npm run build",
    )


def check_settings(settings) -> Check:
    from healstation import config_check

    problems = config_check.problems(settings)
    if problems:
        return Check("Configuration", "fail", "; ".join(problems), "Fix the settings named above (see .env.example).")
    warnings = config_check.warnings(settings)
    if warnings:
        return Check("Configuration", "warn", "; ".join(warnings), "See docs/operations.md.")
    return Check("Configuration", "ok", "no problems found")


def run_checks(settings=None) -> list[Check]:
    from healstation.settings import Settings

    settings = settings or Settings()
    checks: list[Callable[[], Check]] = [
        check_python,
        lambda: check_settings(settings),
        lambda: check_key(settings),
        lambda: check_disk(settings),
        check_speech,
        check_model,
        check_guardrail,
        check_ocr,
        check_dicom,
        check_frontend,
    ]
    results = []
    for check in checks:
        try:
            results.append(check())
        except Exception as error:  # noqa: BLE001 - a broken check is a failed check, never a crash
            results.append(Check("Check", "fail", f"could not run: {type(error).__name__}"))
    return results


MARK = {"ok": "[OK]  ", "warn": "[WARN]", "fail": "[FAIL]"}


def render(checks: list[Check]) -> str:
    lines = []
    for number, check in enumerate(checks, start=1):
        lines.append(f"[{number}/{len(checks)}] {check.name}")
        lines.append(f"      {MARK[check.status]} {check.detail}")
        if check.status != "ok" and check.fix:
            lines.append(f"         -> Fix: {check.fix}")
    return "\n".join(lines)


def exit_code(checks: list[Check]) -> int:
    return 1 if any(check.status == "fail" for check in checks) else 0
