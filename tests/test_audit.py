"""IAM-05: the audit log is append-only, tamper-evident and free of clinical content."""

import sqlite3
from datetime import datetime, timedelta

import pytest

from healstation.runtime import Runtime
from healstation.security.audit import GENESIS, AuditError, AuditLog
from healstation.settings import Settings
from healstation.store.crypto import new_key


def _log(runtime) -> AuditLog:
    return runtime.audit


def _add(log, n=3):
    for i in range(n):
        log.record("case.create", actor="local", role="local", object_ref=f"case:{i:032x}", request_id=f"req-{i}")


def test_entries_chain_from_genesis_and_verify(runtime):
    log = _log(runtime)
    assert log.verify().ok and log.verify().head == GENESIS
    _add(log, 5)
    verdict = log.verify()
    assert verdict.ok and verdict.checked == 5 and verdict.head != GENESIS
    newest = log.entries(limit=2)
    assert [e["id"] for e in newest] == [5, 4]
    assert newest[0]["object_ref"] == f"case:{4:032x}"


def test_changed_entry_breaks_verification(runtime):
    log = _log(runtime)
    _add(log, 4)
    # The database itself refuses an edit; an attacker with the file would drop that guard first.
    raw = sqlite3.connect(runtime.settings.db_path)
    raw.execute("DROP TRIGGER audit_events_no_update")
    raw.execute("UPDATE audit_events SET actor = 'someone-else' WHERE id = 2")
    raw.commit()
    raw.close()
    verdict = log.verify()
    assert not verdict.ok and verdict.broken_at == 2 and verdict.checked == 1


def test_removed_entry_breaks_the_chain(runtime):
    log = _log(runtime)
    _add(log, 4)
    raw = sqlite3.connect(runtime.settings.db_path)
    raw.execute("DROP TRIGGER audit_events_no_delete")
    raw.execute("DELETE FROM audit_events WHERE id = 2")
    raw.commit()
    raw.close()
    verdict = log.verify()
    assert not verdict.ok and verdict.broken_at == 3


def test_rewritten_chain_without_the_key_does_not_verify(runtime, tmp_path):
    """Someone who recomputes every hash with a different key gets a chain that fails."""
    log = _log(runtime)
    _add(log, 3)
    forged = AuditLog(runtime.db, new_key())
    assert not forged.verify().ok
    assert log.verify().ok


def test_database_refuses_edits_and_deletes(runtime):
    log = _log(runtime)
    _add(log, 2)
    raw = sqlite3.connect(runtime.settings.db_path)
    for statement in ("UPDATE audit_events SET outcome = 'ok'", "DELETE FROM audit_events"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            raw.execute(statement)
    raw.close()
    assert log.verify().ok


def test_only_short_tokens_are_accepted(runtime):
    log = _log(runtime)
    sentinel = "chest pain since morning, Ramesh Kumar"
    for kwargs in (
        {"action": sentinel},
        {"action": "case.view", "actor": sentinel},
        {"action": "case.view", "object_ref": sentinel},
        {"action": "case.view", "detail": {"note": sentinel}},
        {"action": "case.view", "detail": {sentinel: 1}},
        {"action": "case.view", "detail": {"note": {"nested": "x"}}},
        {"action": "case.view", "outcome": "maybe"},
        {"action": "case.view", "request_id": sentinel},
    ):
        kwargs.setdefault("actor", "local")
        with pytest.raises(AuditError):
            log.record(role="local", **kwargs)
    assert log.entries() == []


def test_entries_never_expose_hashes_or_clinical_text(runtime):
    log = _log(runtime)
    log.record(
        "case.assess", actor="u1", role="health_worker", object_ref="case:" + "a" * 32, detail={"urgency": "high"}
    )
    entry = log.entries()[0]
    assert set(entry) == {"id", "at", "actor", "role", "action", "object_ref", "outcome", "detail", "request_id"}
    assert entry["detail"] == {"urgency": "high"}


def test_concurrent_writers_keep_one_linear_chain(runtime):
    from concurrent.futures import ThreadPoolExecutor

    log = _log(runtime)
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: log.record("case.view", actor="local", role="local"), range(40)))
    verdict = log.verify()
    assert verdict.ok and verdict.checked == 40


def test_log_survives_case_erasure(runtime):
    """Erasing a patient's case must not remove the record that it was erased."""
    case = runtime.cases.create(language="en")
    runtime.audit.record("case.erase", actor="local", role="local", object_ref=f"case:{case.id}")
    runtime.cases.erase(case.id)
    assert runtime.audit.verify().checked == 1
    assert runtime.audit.entries()[0]["action"] == "case.erase"


def test_chain_is_keyed_by_the_installation_key(tmp_path):
    key = new_key()
    settings = Settings(data_dir=tmp_path / "d", kek_use_keyring=False, kek_auto_create=False)
    first = Runtime(settings, kek=key)
    first.audit.record("user.login", actor="u1", role="admin")
    first.stop()
    again = Runtime(settings, kek=key)
    assert again.audit.verify().ok
    again.stop()
    (settings.data_dir / "key-check").unlink()  # with no cases there is nothing else to stop a different key
    wrong = Runtime(settings, kek=new_key())
    assert not wrong.audit.verify().ok
    wrong.stop()


def test_entries_paginate_and_filter(runtime):
    log = _log(runtime)
    _add(log, 6)
    log.record("user.login", actor="u1", role="admin")
    page = log.entries(limit=3)
    older = log.entries(limit=3, before_id=page[-1]["id"])
    assert [e["id"] for e in page] == [7, 6, 5] and [e["id"] for e in older] == [4, 3, 2]
    assert [e["action"] for e in log.entries(action="user.login")] == ["user.login"]


def test_timestamps_follow_the_runtime_clock(tmp_path):
    clock = {"now": datetime(2026, 1, 1, 12, 0, 0)}
    settings = Settings(data_dir=tmp_path / "d2", kek_use_keyring=False, kek_auto_create=False)
    rt = Runtime(settings, kek=new_key(), clock=lambda: clock["now"])
    rt.audit.record("case.create", actor="local", role="local")
    clock["now"] += timedelta(hours=1)
    rt.audit.record("case.create", actor="local", role="local")
    assert [e["at"] for e in rt.audit.entries()] == ["2026-01-01T13:00:00", "2026-01-01T12:00:00"]
    assert rt.audit.verify().ok
    rt.stop()
