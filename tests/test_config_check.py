"""OPS-07 / IAM-06: configurations that are unsafe or cannot work stop the server with a clear message."""

import pytest

from healstation import cli, config_check
from healstation.config_check import ConfigError, is_loopback, problems, require_valid, warnings
from healstation.settings import Settings


def _settings(tmp_path, **changes) -> Settings:
    return Settings(data_dir=tmp_path / "data", kek_use_keyring=False, kek_auto_create=False, **changes)


def test_a_default_single_device_configuration_is_usable(tmp_path):
    assert problems(_settings(tmp_path)) == []


@pytest.mark.parametrize(
    ("host", "loopback"),
    [
        ("127.0.0.1", True),
        ("::1", True),
        ("localhost", True),
        ("[::1]", True),
        ("0.0.0.0", False),
        ("::", False),
        ("192.168.1.20", False),
        ("clinic.example", False),
        ("", False),
    ],
)
def test_loopback_detection(host, loopback):
    assert is_loopback(host) is loopback


@pytest.mark.parametrize("mode", ["single", "hub"])
def test_listening_on_the_network_without_the_tls_proxy_is_refused(tmp_path, mode):
    found = problems(_settings(tmp_path, deployment_mode=mode, api_host="0.0.0.0"), has_admin=lambda: True)
    assert len(found) == 1 and "API_HOST" in found[0] and "TLS proxy" in found[0]


def test_listening_on_the_network_behind_the_proxy_is_allowed(tmp_path):
    settings = _settings(tmp_path, deployment_mode="hub", api_host="0.0.0.0", behind_tls_proxy=True)
    assert problems(settings, has_admin=lambda: True) == []


def test_the_insecure_development_switch_allows_it_but_is_flagged(tmp_path):
    settings = _settings(tmp_path, deployment_mode="hub", api_host="0.0.0.0", allow_insecure_lan=True)
    assert problems(settings, has_admin=lambda: True) == []
    assert any("development only" in w for w in warnings(settings))


def test_a_wildcard_cors_origin_is_refused(tmp_path):
    found = problems(_settings(tmp_path, cors_allow_origins=["http://localhost:3000", "*"]))
    assert len(found) == 1 and "CORS_ALLOW_ORIGINS" in found[0]


def test_a_storage_quota_that_cannot_hold_a_scan_is_refused(tmp_path):
    found = problems(_settings(tmp_path, storage_quota_bytes=100 * 1024 * 1024))
    assert len(found) == 1 and "CASE_STORAGE_QUOTA_GB" in found[0]


@pytest.mark.parametrize(
    "changes",
    [
        {"case_retention_days": 0},
        {"max_queue_depth": 0},
        {"pools": {"llm": 0, "stt": 1, "ocr": 1, "pdf": 1, "imaging": 1}},
        {"min_free_disk_bytes": -1},
    ],
)
def test_values_that_stop_the_system_working_are_refused(tmp_path, changes):
    assert len(problems(_settings(tmp_path, **changes))) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"password_min_length": 6},
        {"login_max_attempts": 0},
        {"login_lockout_minutes": 0},
        {"login_rate_per_minute": 0},
        {"session_idle_minutes": 0},
        {"session_idle_minutes": 900, "session_absolute_hours": 12},
    ],
)
def test_hub_sign_in_settings_are_checked(tmp_path, changes):
    assert len(problems(_settings(tmp_path, deployment_mode="hub", **changes), has_admin=lambda: True)) == 1


def test_sign_in_settings_are_not_checked_on_a_single_device(tmp_path):
    assert problems(_settings(tmp_path, password_min_length=1, login_max_attempts=0)) == []


def test_a_hub_without_an_administrator_is_refused_with_the_command_to_fix_it(tmp_path):
    found = problems(_settings(tmp_path, deployment_mode="hub"), has_admin=lambda: False)
    assert len(found) == 1 and "cli create-admin --username" in found[0]
    assert problems(_settings(tmp_path, deployment_mode="hub"), has_admin=lambda: True) == []


def test_a_hub_that_would_create_a_new_key_is_warned(tmp_path):
    settings = Settings(data_dir=tmp_path, deployment_mode="hub", kek_auto_create=True)
    assert any("KEK_AUTO_CREATE" in w for w in warnings(settings))


def test_require_valid_lists_every_problem(tmp_path):
    settings = _settings(tmp_path, api_host="0.0.0.0", cors_allow_origins=["*"], case_retention_days=0)
    with pytest.raises(ConfigError) as caught:
        require_valid(settings)
    assert str(caught.value).count("\n- ") == 3


def test_the_server_does_not_start_on_a_bad_configuration(tmp_path):
    """The lifespan runs the same checks, so `uvicorn api:app` cannot bypass them."""
    from fastapi.testclient import TestClient

    import api
    from healstation.runtime import Runtime
    from healstation.store.crypto import new_key

    runtime = Runtime(_settings(tmp_path, api_host="0.0.0.0"), kek=new_key())
    api.app.state.runtime = runtime
    try:
        with pytest.raises(ConfigError), TestClient(api.app):
            pass
    finally:
        runtime.stop()
        api.app.state.runtime = None


def test_a_good_configuration_starts_through_the_lifespan(runtime):
    from fastapi.testclient import TestClient

    import api

    with TestClient(api.app) as client:
        assert client.get("/api/v2/health/live").status_code == 200


def test_check_config_command_reports_problems_and_succeeds_otherwise(tmp_path, capsys):
    from healstation.runtime import Runtime
    from healstation.store.crypto import new_key

    bad = _settings(tmp_path / "bad", api_host="0.0.0.0")
    assert cli.main(["check-config"], runtime_factory=lambda: Runtime(bad, kek=new_key())) == 1
    assert "PROBLEM: API_HOST" in capsys.readouterr().out

    good = _settings(tmp_path / "good")
    assert cli.main(["check-config"], runtime_factory=lambda: Runtime(good, kek=new_key())) == 0
    assert "usable" in capsys.readouterr().out


def test_check_config_reports_a_store_that_cannot_be_opened_without_a_traceback(capsys):
    def broken():
        raise OSError("disk error")

    assert cli.main(["check-config"], runtime_factory=broken) == 1
    out = capsys.readouterr().out
    assert "could not be opened (OSError)" in out and "disk error" not in out


def test_the_module_has_the_documented_minimum():
    assert config_check.MIN_STORAGE_QUOTA_BYTES == 1024 * 1024 * 1024
