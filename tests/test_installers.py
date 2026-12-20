"""The native installers (OPS-02). The Linux one is exercised in --dry-run; the Windows one is read, not run."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LINUX = ROOT / "scripts" / "install_linux.sh"
WINDOWS = ROOT / "scripts" / "install_windows.ps1"
BASH = shutil.which("bash")

needs_bash = pytest.mark.skipif(BASH is None, reason="bash is not available")


def dry_run(tmp_path, *extra):
    before = sorted(path.name for path in tmp_path.iterdir())
    result = subprocess.run(  # noqa: S603
        [
            BASH,
            str(LINUX),
            "--dry-run",
            "--non-interactive",
            "--prefix",
            str(tmp_path / "app"),
            "--state-dir",
            str(tmp_path / "state"),
            "--config-dir",
            str(tmp_path / "etc"),
            *extra,
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert sorted(path.name for path in tmp_path.iterdir()) == before  # a dry run changes nothing
    return result


@needs_bash
def test_the_linux_script_has_valid_syntax():
    assert subprocess.run([BASH, "-n", str(LINUX)], capture_output=True, check=False).returncode == 0  # noqa: S603


@needs_bash
def test_a_dry_run_lists_every_step_in_order_and_changes_nothing(tmp_path):
    result = dry_run(tmp_path)
    assert result.returncode == 0, result.stderr
    out = result.stdout
    order = [
        "apt-get install",
        "-m venv",
        "pip install --quiet --require-hashes --no-deps -r",
        "useradd --system",
        "generate-key --out",
        "download_stt_model.py",
        "systemctl enable --now healstation.service",
        "check_offline_ready.py",
    ]
    positions = [out.index(step) for step in order]
    assert positions == sorted(positions), order
    assert "dry run: nothing was changed" in out


@needs_bash
def test_ocr_languages_and_voice_packages_are_installed(tmp_path):
    out = dry_run(tmp_path).stdout
    for package in ("tesseract-ocr-hin", "tesseract-ocr-mar", "tesseract-ocr-eng", "espeak-ng"):
        assert package in out


@needs_bash
def test_the_key_never_lives_beside_the_data(tmp_path):
    out = dry_run(tmp_path).stdout
    assert f"KEK_FILE={tmp_path / 'etc' / 'kek.key'}" in out
    assert f"DATA_DIR={tmp_path / 'state' / 'data'}" in out
    assert "KEK_USE_KEYRING=false" in out and "KEK_AUTO_CREATE=false" in out  # a missing key is an error, not a new key
    assert not (tmp_path / "etc" / "kek.key").is_relative_to(tmp_path / "state")
    assert re.search(r"chmod 0400 \S+kek\.key", out)


@needs_bash
def test_the_service_is_confined(tmp_path):
    out = dry_run(tmp_path).stdout
    unit = out[out.index("[Unit]") : out.index("WantedBy=multi-user.target")]
    for directive in (
        "User=healstation",
        "NoNewPrivileges=true",
        "ProtectSystem=strict",
        "PrivateTmp=true",
        "CapabilityBoundingSet=",
        "UMask=0077",
        f"ReadWritePaths={tmp_path / 'state'}",
    ):
        assert directive in unit, directive
    assert "User=root" not in unit


@needs_bash
def test_single_and_hub_differ_only_where_they_should(tmp_path):
    single = dry_run(tmp_path).stdout
    assert "DEPLOYMENT_MODE=single" in single and "BEHIND_TLS_PROXY" not in single
    hub = dry_run(tmp_path, "--mode", "hub").stdout
    assert "DEPLOYMENT_MODE=hub" in hub and "BEHIND_TLS_PROXY=true" in hub
    assert "API_HOST=127.0.0.1" in hub  # still loopback: the TLS proxy is the only way in
    assert "docs/mode-b.md" in hub


@needs_bash
def test_flags_skip_what_they_say(tmp_path):
    out = dry_run(tmp_path, "--skip-apt", "--skip-models", "--no-service").stdout
    steps = [line for line in out.splitlines() if line.startswith("   + ")]  # what would actually run
    for skipped in ("apt-get", "download_stt_model.py", "ollama pull", "systemctl"):
        assert not any(skipped in step for step in steps), skipped
    assert any("pip install" in step for step in steps)  # everything else still happens
    assert "download_stt_model.py" in out  # the later, by-hand instructions are printed instead


@needs_bash
@pytest.mark.parametrize("args", [["--mode", "cluster"], ["--user", "Bad User"], ["--no-such-option"]])
def test_bad_options_are_refused_before_anything_happens(tmp_path, args):
    result = dry_run(tmp_path, *args)
    assert result.returncode != 0 and "error:" in result.stderr


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("script", [LINUX, WINDOWS])
def test_neither_installer_runs_downloaded_code_or_weakens_tls(script):
    text = _text(script)
    forbidden = [
        r"curl[^\n]*\|\s*(ba)?sh",
        r"wget[^\n]*\|\s*(ba)?sh",
        r"Invoke-Expression",
        r"\biex\b",
        r"DownloadString",
        r"--trusted-host",
        r"--no-check-certificate",
        r"curl[^\n]* -k\b",
        r"--insecure",
        r"-SkipCertificateCheck",
    ]
    for pattern in forbidden:
        assert not re.search(pattern, text, re.IGNORECASE), pattern


@pytest.mark.parametrize("script", [LINUX, WINDOWS])
def test_python_packages_come_from_the_hashed_lock(script):
    text = _text(script)
    assert "--require-hashes" in text and "requirements.lock" in text
    assert "pip install -r requirements.txt" not in text


@pytest.mark.parametrize("script", [LINUX, WINDOWS])
def test_secrets_are_never_passed_on_a_command_line(script):
    text = _text(script)
    assert "--pin-stdin" in text
    assert not re.search(r"set-pin\s+(--pin\s|\d)", text)
    assert not re.search(r"--password\s", text)


def test_windows_script_keeps_the_key_in_credential_manager_and_locks_the_folders():
    text = _text(WINDOWS)
    assert "KEK_USE_KEYRING=true" in text
    assert "icacls" in text and "/inheritance:r" in text
    assert "-DryRun" in text and "[switch]$DryRun" in text


def test_windows_script_has_no_unparenthesised_string_concatenation_in_calls():
    """`Note 'a' + $b` passes three arguments in PowerShell and fails; it must be `Note ('a' + $b)`."""
    offenders = [
        line.strip() for line in _text(WINDOWS).splitlines() if re.match(r"\s*(Note|Say|Fail)\s+'[^']*'\s*\+", line)
    ]
    assert not offenders, offenders


def test_the_windows_script_is_balanced():
    text = _text(WINDOWS)
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    code = re.sub(r"'[^'\n]*'", "''", code)
    code = re.sub(r'"(?:`.|[^"`\n])*"', '""', code)
    for opening, closing in ("{}", "()", "[]"):
        assert code.count(opening) == code.count(closing), (opening, closing)
