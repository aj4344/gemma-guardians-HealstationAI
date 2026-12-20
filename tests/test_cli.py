"""The first administrator is made on the machine, with no default account (IAM-01)."""

import io
import json
import subprocess
import sys

import pytest

from healstation import cli
from tests.conftest import PASSWORD


def _run(hub, monkeypatch, capsys, *argv, stdin=None):
    if stdin is not None:
        monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    code = cli.main(list(argv), runtime_factory=lambda: hub)
    return code, capsys.readouterr()


@pytest.fixture
def keep_db_open(hub, monkeypatch):
    # cli.main disposes the engine it was given; the fixture's runtime must stay usable.
    monkeypatch.setattr(hub.db, "dispose", lambda: None)


def test_create_admin_then_sign_in(hub, anon, monkeypatch, capsys, keep_db_open):
    assert hub.auth.list_users() == []
    code, out = _run(
        hub, monkeypatch, capsys, "create-admin", "--username", "boss", "--password-stdin", stdin=PASSWORD + "\n"
    )
    assert code == 0 and "Created admin account 'boss'" in out.out
    assert PASSWORD not in out.out + out.err
    assert anon.post("/api/v2/auth/login", json={"username": "boss", "password": PASSWORD}).status_code == 200
    created = next(e for e in hub.audit.entries() if e["action"] == "user.create")
    assert created["actor"] == "cli" and created["detail"] == {"role": "admin"}


def test_the_password_is_never_a_command_line_argument(hub, monkeypatch, capsys, keep_db_open):
    with pytest.raises(SystemExit):
        cli.main(["create-admin", "--username", "boss", "--password", PASSWORD], runtime_factory=lambda: hub)


def test_weak_and_duplicate_passwords_are_refused_with_a_clear_message(hub, monkeypatch, capsys, keep_db_open):
    code, out = _run(
        hub, monkeypatch, capsys, "create-admin", "--username", "boss", "--password-stdin", stdin="short\n"
    )
    assert code == 1 and "too weak" in out.err and hub.auth.list_users() == []
    _run(hub, monkeypatch, capsys, "create-admin", "--username", "boss", "--password-stdin", stdin=PASSWORD + "\n")
    code, out = _run(
        hub, monkeypatch, capsys, "create-admin", "--username", "boss", "--password-stdin", stdin=PASSWORD + "\n"
    )
    assert code == 1 and "already exists" in out.err


def test_reset_password_unlock_and_list(hub, anon, monkeypatch, capsys, keep_db_open):
    _run(
        hub,
        monkeypatch,
        capsys,
        "create-user",
        "--username",
        "worker1",
        "--role",
        "health_worker",
        "--facility",
        "phc-1",
        "--password-stdin",
        stdin=PASSWORD + "\n",
    )
    for _ in range(5):
        anon.post("/api/v2/auth/login", json={"username": "worker1", "password": "wrong-password"})
    code, out = _run(hub, monkeypatch, capsys, "list-users")
    assert "worker1\thealth_worker\tphc-1\tlocked" in out.out
    _run(hub, monkeypatch, capsys, "unlock", "--username", "worker1")
    new = "a brand new passphrase"
    code, _ = _run(
        hub, monkeypatch, capsys, "reset-password", "--username", "worker1", "--password-stdin", stdin=new + "\n"
    )
    assert code == 0
    assert anon.post("/api/v2/auth/login", json={"username": "worker1", "password": new}).status_code == 200
    code, out = _run(
        hub, monkeypatch, capsys, "reset-password", "--username", "nobody", "--password-stdin", stdin=new + "\n"
    )
    assert code == 1 and "No such account" in out.err


def test_audit_verify_exit_status(hub, monkeypatch, capsys, keep_db_open):
    hub.audit.record("user.login", actor="u1", role="admin")
    code, out = _run(hub, monkeypatch, capsys, "audit-verify")
    assert code == 0 and json.loads(out.out)["ok"] is True
    import sqlite3

    raw = sqlite3.connect(hub.settings.db_path)
    raw.execute("DROP TRIGGER audit_events_no_update")
    raw.execute("UPDATE audit_events SET actor = 'mallory'")
    raw.commit()
    raw.close()
    code, out = _run(hub, monkeypatch, capsys, "audit-verify")
    assert code == 2 and json.loads(out.out)["ok"] is False


def test_module_is_runnable():
    result = subprocess.run(
        [sys.executable, "-m", "healstation.cli", "--help"], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0 and "create-admin" in result.stdout
