"""The hash-pinned lockfiles must install with pip on an ordinary Linux host (OPS-03)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LOCKS = ["requirements.lock", "requirements-dev.lock"]
REQUIREMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*==")


def _lines(name: str) -> list[str]:
    return (ROOT / name).read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("name", LOCKS)
def test_no_kernel_version_markers(name):
    """pip 24.1-25.x parses ``platform_release`` as a PEP 440 version on every platform.

    Linux kernel strings ("6.8.0-1017-azure", "5.15.153.1-microsoft-standard-WSL2")
    are not valid versions, so one such marker makes ``pip install -r`` abort with
    InvalidVersion on CI runners, WSL and Docker builds.
    """
    offenders = [line.strip() for line in _lines(name) if re.search(r"platform_(release|version)", line)]
    assert not offenders, offenders[:3]


@pytest.mark.parametrize("name", LOCKS)
def test_every_pin_is_exact_and_hashed(name):
    pins = 0
    text = (ROOT / name).read_text(encoding="utf-8")
    for block in re.split(r"\n(?=[A-Za-z0-9])", text):
        first = block.splitlines()[0] if block.strip() else ""
        if not REQUIREMENT.match(first):
            continue
        pins += 1
        assert "--hash=sha256:" in block, first
    assert pins > 100


def test_lock_script_strips_the_markers():
    script = (ROOT / "scripts" / "lock_deps.sh").read_text(encoding="utf-8")
    assert "platform_(release|version)" in script
