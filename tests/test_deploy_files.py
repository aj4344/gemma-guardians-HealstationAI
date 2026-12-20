"""IAM-06: the proxy configuration keeps the properties the hub's security depends on."""

import re
from pathlib import Path

CADDYFILE = Path(__file__).resolve().parents[1] / "deploy" / "caddy" / "Caddyfile"


def _directives() -> str:
    """The configuration without comments."""
    return "\n".join(line for line in CADDYFILE.read_text().splitlines() if not line.strip().startswith("#"))


def test_the_proxy_uses_its_own_authority_and_never_asks_a_public_one():
    text = _directives()
    assert "local_certs" in text and "tls internal" in text
    assert "acme" not in text.lower()


def test_the_proxy_keeps_no_access_log():
    assert not re.search(r"^\s*log\b", _directives(), flags=re.MULTILINE)  # URLs carry case and job ids (INV-4)


def test_progress_events_are_not_buffered_and_the_api_is_only_reached_on_loopback_by_default():
    text = _directives()
    assert "flush_interval -1" in text
    assert "{$HEALSTATION_UPSTREAM:127.0.0.1:8001}" in text


def test_the_proxy_asks_browsers_to_stay_on_https_and_hides_its_version():
    text = _directives()
    assert "Strict-Transport-Security" in text and "-Server" in text
