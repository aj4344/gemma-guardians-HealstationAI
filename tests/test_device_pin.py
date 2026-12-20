"""IAM-04: an optional PIN keeps casual users out of a shared single-device installation."""

import io
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import api
from healstation import cli

PIN = "4821"


@pytest.fixture
def pinned(runtime, hub_clock):
    """A single-device runtime with a PIN set and a clock the test controls."""
    runtime.auth.clock = hub_clock
    runtime.auth.set_pin(PIN)
    return runtime


@pytest.fixture
def phone(pinned):
    return TestClient(api.app)


def _unlock(client, pin=PIN):
    reply = client.post("/api/v2/auth/unlock", json={"pin": pin})
    if reply.status_code == 200:
        client.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
    return reply


def test_without_a_pin_nothing_changes(client):
    me = client.get("/api/v2/auth/me").json()
    assert me["pin_lock"] is False and me["authenticated"] is True
    assert client.post("/api/v2/auth/unlock", json={"pin": "1234"}).status_code == 409
    assert client.post("/api/v2/cases", json={}).status_code == 201


def test_a_locked_device_refuses_everything_but_the_lock_screen(phone):
    me = phone.get("/api/v2/auth/me").json()
    assert me["pin_lock"] is True and me["authenticated"] is False and me["user"] is None
    assert phone.get("/api/v2/health/live").status_code == 200
    for method, path in (("post", "/api/v2/cases"), ("get", "/api/v2/health/ready"), ("post", "/api/emergency-triage")):
        reply = getattr(phone, method)(path)
        assert reply.status_code == 401 and reply.json()["error"]["code"] == "UNAUTHORIZED", path
    assert phone.get("/").status_code == 200  # the lock screen itself must load


def test_unlocking_opens_the_app_with_a_hardened_cookie_and_csrf(phone):
    reply = _unlock(phone)
    assert reply.status_code == 200
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    me = phone.get("/api/v2/auth/me").json()
    assert me["authenticated"] and me["user"]["role"] == "local" and me["csrf_token"] == phone.headers["X-CSRF-Token"]
    assert phone.post("/api/v2/cases", json={}).status_code == 201
    del phone.headers["X-CSRF-Token"]
    assert phone.post("/api/v2/cases", json={}).json()["error"]["code"] == "CSRF_FAILED"


def test_the_pin_is_stored_hashed_and_a_session_only_as_a_hash(pinned, phone):
    _unlock(phone)
    with pinned.db.engine.connect() as connection:
        stored = connection.execute(text("SELECT pin_hash FROM device_pin")).scalar_one()
        hashes = connection.execute(text("SELECT token_hash FROM sessions")).scalars().all()
    assert stored.startswith("$argon2id$") and PIN not in stored
    assert phone.cookies.get("hs_session") not in hashes


def test_wrong_pins_lock_the_device_for_a_while(phone, hub_clock):
    assert [_unlock(phone, "0000").status_code for _ in range(5)] == [401] * 5
    locked = _unlock(phone)  # even the right PIN
    assert locked.status_code == 423 and int(locked.headers["retry-after"]) > 0
    hub_clock.advance(minutes=16)
    assert _unlock(phone).status_code == 200


def test_the_device_locks_itself_when_idle_and_on_request(phone, hub_clock):
    _unlock(phone)
    hub_clock.advance(minutes=4)
    assert phone.get("/api/v2/auth/me").json()["authenticated"] is True  # activity keeps it open
    hub_clock.advance(minutes=4)
    assert phone.get("/api/v2/auth/me").json()["authenticated"] is True
    hub_clock.advance(minutes=6)
    assert phone.get("/api/v2/auth/me").json()["authenticated"] is False
    _unlock(phone)
    assert phone.post("/api/v2/auth/lock").status_code == 204
    assert phone.post("/api/v2/cases", json={}).status_code == 401


def test_the_session_cookie_of_one_unlock_is_not_reused_by_the_next(phone):
    first = _unlock(phone)
    token = phone.cookies.get("hs_session")
    second = _unlock(phone)
    assert first.status_code == second.status_code == 200
    assert phone.cookies.get("hs_session") != token
    stale = TestClient(api.app)
    stale.cookies.set("hs_session", token)
    assert stale.get("/api/v2/auth/me").json()["authenticated"] is False


def test_changing_or_clearing_the_pin_locks_the_device(pinned, phone):
    _unlock(phone)
    pinned.auth.set_pin("7390")
    assert phone.get("/api/v2/auth/me").json()["authenticated"] is False
    assert _unlock(phone, PIN).status_code == 401 and _unlock(phone, "7390").status_code == 200
    pinned.auth.clear_pin()
    pinned.auth._pin_cache = (0.0, False)
    fresh = TestClient(api.app)
    assert fresh.post("/api/v2/cases", json={}).status_code == 201  # no PIN, no lock


@pytest.mark.parametrize("bad", ["123", "123456789", "abcd", "1111", "1234", "9876", "12 34"])
def test_weak_pins_are_refused(runtime, bad):
    from healstation.security.auth import AuthError

    with pytest.raises(AuthError) as refused:
        runtime.auth.set_pin(bad)
    assert refused.value.code == "WEAK_PIN"


def test_pin_attempts_are_audited_without_the_pin(pinned, phone):
    _unlock(phone, "0000")
    _unlock(phone)
    phone.post("/api/v2/auth/lock")
    entries = pinned.audit.entries()
    assert [(e["action"], e["outcome"]) for e in reversed(entries)][-3:] == [
        ("device.unlock", "denied"),
        ("device.unlock", "ok"),
        ("device.lock", "ok"),
    ]
    assert "0000" not in str(entries) and PIN not in str(entries)


def test_unlock_is_not_a_hub_feature(hub, anon):
    assert anon.post("/api/v2/auth/unlock", json={"pin": PIN}).status_code == 409


def test_cli_sets_and_clears_the_pin(runtime, monkeypatch, capsys):
    monkeypatch.setattr(runtime.db, "dispose", lambda: None)
    monkeypatch.setattr(sys, "stdin", io.StringIO(PIN + "\n"))
    assert cli.main(["set-pin", "--pin-stdin"], runtime_factory=lambda: runtime) == 0
    assert runtime.auth.pin_enabled()
    assert cli.main(["clear-pin"], runtime_factory=lambda: runtime) == 0
    assert not runtime.auth.pin_enabled()
    monkeypatch.setattr(sys, "stdin", io.StringIO("1111\n"))
    assert cli.main(["set-pin", "--pin-stdin"], runtime_factory=lambda: runtime) == 1
    assert "4 to 8 digits" in capsys.readouterr().err


def test_a_storage_fault_never_opens_a_locked_device(phone, pinned, monkeypatch):
    """If the PIN state cannot be read, the last answer stands: an unreadable database is not an open door."""
    pinned.auth._pin_cache = (float("-inf"), True)  # a stale entry, so the next request has to read again

    def broken():
        raise OSError("disk error")

    monkeypatch.setattr(pinned.db.engine, "connect", broken)
    assert pinned.auth.pin_enabled() is True
    reply = phone.get("/api/v2/health/ready")
    assert reply.status_code == 401 and reply.json()["error"]["code"] == "UNAUTHORIZED"
    assert "disk error" not in reply.text


def test_a_device_whose_pin_state_was_never_read_is_treated_as_locked(runtime, monkeypatch):
    from healstation.security.auth import AuthService

    def broken():
        raise OSError("disk error")

    monkeypatch.setattr(runtime.db.engine, "connect", broken)
    fresh = AuthService(runtime.db, bytes(32), runtime.settings)
    assert fresh.pin_enabled() is True


def test_a_device_without_a_pin_keeps_answering_when_the_database_fails(client, runtime, monkeypatch):
    assert runtime.auth.pin_enabled() is False  # read once while the database was healthy
    runtime.auth._pin_cache = (float("-inf"), False)

    def broken():
        raise OSError("disk error")

    monkeypatch.setattr(runtime.db.engine, "connect", broken)
    assert runtime.auth.pin_enabled() is False
