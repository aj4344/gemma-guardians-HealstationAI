"""IAM-01, IAM-02: accounts, sessions, CSRF, lockout."""

import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import api
from tests.conftest import PASSWORD

LOGIN = "/api/v2/auth/login"


def _error(response):
    return response.json()["error"]["code"]


# ── single-device installation (Mode A) ─────────────────────────────────────────


def test_single_device_has_no_sign_in(client):
    me = client.get("/api/v2/auth/me").json()
    assert me["mode"] == "single" and me["login_required"] is False and me["authenticated"] is True
    assert me["user"]["role"] == "local" and me["csrf_token"] is None
    reply = client.post(LOGIN, json={"username": "x", "password": "y"})
    assert reply.status_code == 409 and _error(reply) == "NOT_AVAILABLE"
    assert client.get("/api/v2/admin/users").status_code == 409  # no accounts to manage
    assert client.get("/api/v2/admin/audit/verify").json()["ok"] is True  # the log itself is available


# ── accounts ────────────────────────────────────────────────────────────────────


def test_a_new_installation_has_no_accounts_and_no_default_password(hub, anon):
    assert hub.auth.list_users() == []
    for guess in ("admin", "administrator", "root", "healstation"):
        for password in ("admin", "password", "healstation", "changeme", guess):
            assert anon.post(LOGIN, json={"username": guess, "password": password}).status_code == 401


def test_passwords_are_stored_as_argon2id(hub, signin):
    signin("worker1")
    with hub.db.engine.connect() as connection:
        stored = connection.execute(text("SELECT password_hash FROM users")).scalar_one()
    assert stored.startswith("$argon2id$") and PASSWORD not in stored


@pytest.mark.parametrize("password", ["short", "aaaaaaaaaaaaaaaa", "contains-worker1-in-it", "x" * 129])
def test_weak_passwords_are_refused(hub, password):
    from healstation.security.auth import AuthError

    with pytest.raises(AuthError) as refused:
        hub.auth.create_user("worker1", password, "health_worker")
    assert refused.value.code == "WEAK_PASSWORD"


def test_usernames_are_unique_and_checked(hub):
    from healstation.security.auth import AuthError

    hub.auth.create_user("Worker.One", PASSWORD, "health_worker")
    with pytest.raises(AuthError) as exists:
        hub.auth.create_user("worker.one", PASSWORD, "health_worker")
    assert exists.value.code == "USER_EXISTS"
    for bad in ("ab", "has space", "../etc", "x" * 65):
        with pytest.raises(AuthError):
            hub.auth.create_user(bad, PASSWORD, "health_worker")
    with pytest.raises(AuthError):
        hub.auth.create_user("someone", PASSWORD, "superuser")


# ── signing in ──────────────────────────────────────────────────────────────────


def test_sign_in_sets_a_hardened_cookie_and_returns_the_csrf_token(hub, anon):
    hub.auth.create_user("worker1", PASSWORD, "health_worker", "phc-1")
    reply = anon.post(LOGIN, json={"username": "Worker1", "password": PASSWORD})  # names are case-insensitive
    assert reply.status_code == 200
    cookie = reply.headers["set-cookie"].lower()
    assert "hs_session=" in cookie and "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
    body = reply.json()
    assert body["user"]["role"] == "health_worker" and body["csrf_token"]
    assert "password" not in reply.text and "hash" not in reply.text


def test_wrong_password_and_unknown_user_look_the_same(hub, anon, monkeypatch):
    hub.auth.create_user("worker1", PASSWORD, "health_worker")
    burned = []
    monkeypatch.setattr(hub.auth, "_burn_time", lambda password: burned.append(1))
    known = anon.post(LOGIN, json={"username": "worker1", "password": "wrong-password-x"})
    unknown = anon.post(LOGIN, json={"username": "nobody", "password": "wrong-password-x"})
    assert known.status_code == unknown.status_code == 401
    assert _error(known) == _error(unknown) == "INVALID_CREDENTIALS"
    assert known.json()["error"]["message_localized"] == unknown.json()["error"]["message_localized"]
    assert burned == [1]  # the unknown name still cost a password check's worth of time


def test_a_disabled_account_cannot_sign_in(hub, signin, anon):
    signin("worker1")
    signin("boss", "admin")
    user = next(u for u in hub.auth.list_users() if u.username == "worker1")
    hub.auth.update_user(user.id, status="disabled")
    assert anon.post(LOGIN, json={"username": "worker1", "password": PASSWORD}).status_code == 401


def test_me_reports_the_session(hub, signin, anon):
    assert anon.get("/api/v2/auth/me").json()["authenticated"] is False
    worker = signin("worker1")
    me = worker.get("/api/v2/auth/me").json()
    assert (
        me["authenticated"]
        and me["user"]["username"] == "worker1"
        and me["csrf_token"] == worker.headers["X-CSRF-Token"]
    )
    assert me["idle_timeout_s"] == 15 * 60


def test_only_the_hash_of_a_session_is_stored(hub, signin):
    worker = signin("worker1")
    token = worker.cookies.get("hs_session")
    with hub.db.engine.connect() as connection:
        rows = connection.execute(text("SELECT token_hash FROM sessions")).scalars().all()
    assert rows and token not in rows and token not in str(rows)


# ── fixation, logout, revocation ────────────────────────────────────────────────


def test_signing_in_never_reuses_a_cookie_the_browser_sent(hub, anon):
    hub.auth.create_user("worker1", PASSWORD, "health_worker")
    reply = anon.post(
        LOGIN,
        json={"username": "worker1", "password": PASSWORD},
        headers={"Cookie": "hs_session=attacker-chosen-value"},
    )
    assert reply.status_code == 200
    assert anon.cookies.get("hs_session") != "attacker-chosen-value"
    fresh = TestClient(api.app, base_url="https://testserver")
    fresh.cookies.set("hs_session", "attacker-chosen-value")
    assert fresh.get("/api/v2/cases/" + "a" * 32).status_code == 401


def test_a_forged_or_garbled_cookie_is_not_a_session(hub, anon):
    for value in ("", "x" * 500, "../../etc", "'; DROP TABLE sessions;--"):
        anon.cookies.set("hs_session", value)
        assert anon.post("/api/v2/cases", json={}).status_code == 401


def test_sign_out_ends_the_session_everywhere(hub, signin):
    worker = signin("worker1")
    stolen = TestClient(api.app, base_url="https://testserver")
    stolen.cookies.set("hs_session", worker.cookies.get("hs_session"))
    assert stolen.get("/api/v2/auth/me").json()["authenticated"] is True
    assert worker.post("/api/v2/auth/logout").status_code == 204
    assert stolen.get("/api/v2/auth/me").json()["authenticated"] is False
    assert worker.post("/api/v2/cases", json={}).status_code == 401


def test_disabling_or_demoting_an_account_ends_its_sessions(hub, signin):
    admin = signin("boss", "admin")
    worker = signin("worker1")
    worker_id = next(u.id for u in hub.auth.list_users() if u.username == "worker1")
    assert worker.post("/api/v2/cases", json={}).status_code == 201
    assert admin.patch(f"/api/v2/admin/users/{worker_id}", json={"status": "disabled"}).status_code == 200
    assert worker.post("/api/v2/cases", json={}).status_code == 401


def test_changing_the_password_ends_every_session(hub, signin, anon):
    worker = signin("worker1")
    other = signin("worker1")  # a second device
    new = "another long passphrase"
    wrong = worker.post("/api/v2/auth/password", json={"current_password": "nope-nope-nope", "new_password": new})
    assert wrong.status_code == 401 and _error(wrong) == "INVALID_CREDENTIALS"
    ok = worker.post("/api/v2/auth/password", json={"current_password": PASSWORD, "new_password": new})
    assert ok.status_code == 204
    assert other.get("/api/v2/auth/me").json()["authenticated"] is False
    assert anon.post(LOGIN, json={"username": "worker1", "password": PASSWORD}).status_code == 401
    assert anon.post(LOGIN, json={"username": "worker1", "password": new}).status_code == 200


def test_the_last_active_admin_cannot_be_removed(hub, signin):
    admin = signin("boss", "admin")
    boss_id = next(u.id for u in hub.auth.list_users() if u.username == "boss")
    for change in ({"status": "disabled"}, {"role": "health_worker"}):
        refused = admin.patch(f"/api/v2/admin/users/{boss_id}", json=change)
        assert refused.status_code == 409 and _error(refused) == "LAST_ADMIN"
    signin("second", "admin")
    assert admin.patch(f"/api/v2/admin/users/{boss_id}", json={"role": "health_worker"}).status_code == 200


# ── CSRF ────────────────────────────────────────────────────────────────────────


def test_changes_need_the_csrf_token(hub, signin):
    worker = signin("worker1")
    good = worker.headers["X-CSRF-Token"]
    del worker.headers["X-CSRF-Token"]
    assert worker.get("/api/v2/auth/me").status_code == 200  # reading needs no token
    for method, path in (("post", "/api/v2/cases"), ("delete", "/api/v2/cases/" + "a" * 32)):
        refused = getattr(worker, method)(path)
        assert refused.status_code == 403 and _error(refused) == "CSRF_FAILED"
    worker.headers["X-CSRF-Token"] = "0" * 64
    assert _error(worker.post("/api/v2/cases", json={})) == "CSRF_FAILED"
    worker.headers["X-CSRF-Token"] = good
    assert worker.post("/api/v2/cases", json={}).status_code == 201


def test_a_csrf_token_belongs_to_one_session(hub, signin):
    first, second = signin("worker1"), signin("worker1")
    assert first.headers["X-CSRF-Token"] != second.headers["X-CSRF-Token"]
    first.headers["X-CSRF-Token"] = second.headers["X-CSRF-Token"]
    assert _error(first.post("/api/v2/cases", json={})) == "CSRF_FAILED"


# ── time limits ─────────────────────────────────────────────────────────────────


def test_an_idle_session_ends_but_activity_keeps_it_alive(hub, signin, hub_clock):
    worker = signin("worker1")
    for _ in range(4):  # 40 minutes in all, never idle for 15
        hub_clock.advance(minutes=10)
        assert worker.get("/api/v2/auth/me").json()["authenticated"] is True
    hub_clock.advance(minutes=16)
    assert worker.get("/api/v2/auth/me").json()["authenticated"] is False
    hub_clock.advance(seconds=1)
    assert worker.post("/api/v2/cases", json={}).status_code == 401


def test_a_session_ends_at_the_absolute_limit_even_when_active(hub, signin, hub_clock):
    from datetime import timedelta

    worker = signin("worker1")
    start = hub_clock.now
    for _ in range(80):  # busy every 10 minutes: never idle
        hub_clock.advance(minutes=10)
        if not worker.get("/api/v2/auth/me").json()["authenticated"]:
            break
    assert start + timedelta(hours=12) <= hub_clock.now <= start + timedelta(hours=12, minutes=10)


# ── lockout and rate limit ──────────────────────────────────────────────────────


def _failures(client, name, count):
    return [
        client.post(LOGIN, json={"username": name, "password": f"wrong-password-{i}"}).status_code for i in range(count)
    ]


def test_five_wrong_passwords_lock_the_account(hub, anon, hub_clock):
    hub.auth.create_user("worker1", PASSWORD, "health_worker")
    assert _failures(anon, "worker1", 5) == [401] * 5
    locked = anon.post(LOGIN, json={"username": "worker1", "password": PASSWORD})  # even the right one
    assert locked.status_code == 423 and _error(locked) == "ACCOUNT_LOCKED"
    assert int(locked.headers["retry-after"]) > 0
    hub_clock.advance(minutes=16)
    assert anon.post(LOGIN, json={"username": "worker1", "password": PASSWORD}).status_code == 200


def test_unknown_names_lock_in_the_same_way(hub, anon, hub_clock):
    """The sequence of answers must not tell a real username from an invented one."""
    hub.auth.create_user("real.user", PASSWORD, "health_worker")
    real = _failures(anon, "real.user", 6)
    fake = _failures(anon, "invented.user", 6)
    assert real == fake == [401, 401, 401, 401, 401, 423]


def test_a_successful_sign_in_resets_the_count(hub, anon):
    hub.auth.create_user("worker1", PASSWORD, "health_worker")
    for _ in range(3):
        _failures(anon, "worker1", 4)
        assert anon.post(LOGIN, json={"username": "worker1", "password": PASSWORD}).status_code == 200


def test_an_admin_can_unlock_an_account(hub, signin, anon):
    admin = signin("boss", "admin")
    hub.auth.create_user("worker1", PASSWORD, "health_worker")
    _failures(anon, "worker1", 5)
    worker_id = next(u.id for u in hub.auth.list_users() if u.username == "worker1")
    assert next(u for u in hub.auth.list_users() if u.id == worker_id).locked
    assert admin.post(f"/api/v2/admin/users/{worker_id}/unlock").status_code == 204
    assert anon.post(LOGIN, json={"username": "worker1", "password": PASSWORD}).status_code == 200


def test_the_server_limits_sign_in_attempts_per_minute(hub, anon):
    codes = [
        anon.post(LOGIN, json={"username": f"user{i}", "password": "wrong-password"}).status_code for i in range(33)
    ]
    assert codes[:30] == [401] * 30 and set(codes[30:]) == {429}
    refused = anon.post(LOGIN, json={"username": "x", "password": "y"})
    assert _error(refused) == "RATE_LIMITED" and refused.headers["retry-after"]


# ── nothing sensitive reaches the audit log or the logs ─────────────────────────


def test_failed_sign_ins_record_no_username_and_no_password(hub, anon, caplog):
    typed_into_the_username_box = "my-secret-password-1234"
    with caplog.at_level(logging.DEBUG):
        anon.post(LOGIN, json={"username": typed_into_the_username_box, "password": "another-secret-5678"})
    entries = hub.audit.entries()
    assert entries and entries[0]["action"] == "user.login" and entries[0]["outcome"] == "denied"
    assert entries[0]["actor"] == "anonymous" and entries[0]["detail"] == {"reason": "INVALID_CREDENTIALS"}
    assert typed_into_the_username_box not in str(entries) and "another-secret-5678" not in str(entries)
    assert typed_into_the_username_box not in caplog.text and "another-secret-5678" not in caplog.text


def test_sign_in_sign_out_and_account_changes_are_audited(hub, signin):
    admin = signin("boss", "admin")
    worker = signin("worker1")
    worker_id = next(u.id for u in hub.auth.list_users() if u.username == "worker1")
    admin.patch(
        f"/api/v2/admin/users/{worker_id}", json={"role": "medical_officer", "password": "a new long passphrase"}
    )
    worker.post("/api/v2/auth/logout")
    actions = [(e["action"], e["outcome"]) for e in reversed(hub.audit.entries())]
    assert ("user.login", "ok") in actions and ("user.update", "ok") in actions
    update = next(e for e in hub.audit.entries() if e["action"] == "user.update")
    assert update["detail"] == {"role": True, "password": True} and update["object_ref"] == f"user:{worker_id}"
    assert "a new long passphrase" not in str(hub.audit.entries())
    assert hub.audit.verify().ok
