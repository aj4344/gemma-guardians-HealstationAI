"""OPS-06: encrypted backups, the restore drill, the sealed key export and the nightly schedule."""

import base64
import io
import json
import os
import sqlite3
import sys
import tarfile
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import api
from healstation import backup, cli, config_check
from healstation.backup import BackupError, BackupService, backup_key, create_backup, restore_backup
from healstation.observability.metrics import Metrics
from healstation.runtime import Runtime
from healstation.settings import Settings
from healstation.store import keyexport
from healstation.store.blobs import BlobWriter
from healstation.store.crypto import KeyUnavailableError, new_key
from tests.helpers import new_case, png_bytes, upload

SENTINEL = "indigo-heron-wednesday-4417"
IST = timezone(timedelta(hours=5, minutes=30))


class Store:
    """A running installation with a known key, so a second one can be opened on its backup."""

    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.kek = new_key()
        self.settings = Settings(
            data_dir=tmp_path / "data",
            kek_use_keyring=False,
            kek_auto_create=False,
            backup_dir=str(tmp_path / "backups"),
        )
        self.runtime = Runtime(self.settings, kek=self.kek)
        self.runtime.start()
        api.app.state.runtime = self.runtime
        self.client = TestClient(api.app)
        self.key = backup_key(self.kek)
        self.backups = tmp_path / "backups"

    def populate(self):
        """Two cases: A keeps its assessment and photo; B is erased."""
        client, runtime = self.client, self.runtime
        a = new_case(client)
        reply = client.post(f"/api/v2/cases/{a}/assess", json={"symptoms_confirmed": f"{SENTINEL} fever and cough"})
        runtime.queue.wait(reply.json()["job_id"], timeout=30)
        photo = upload(client, a, png_bytes())
        runtime.queue.wait(photo.json()["job_id"], timeout=30)
        b = new_case(client)
        photo_b = upload(client, b, png_bytes(color=(10, 10, 200)))
        runtime.queue.wait(photo_b.json()["job_id"], timeout=30)
        assert client.delete(f"/api/v2/cases/{b}").status_code == 204
        return {"case": a, "erased": b, "job": reply.json()["job_id"], "attachment": photo.json()["attachment_id"]}

    def close(self):
        self.runtime.stop()
        api.app.state.runtime = None


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path)
    yield s
    s.close()


def _open(tmp_path, restored, kek):
    runtime = Runtime(Settings(data_dir=restored, kek_use_keyring=False, kek_auto_create=False), kek=kek)
    runtime.start()
    return runtime


def _files(root):
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


# ── the round trip ───────────────────────────────────────────────────────────
def test_a_restored_backup_opens_with_the_same_key_and_holds_the_same_cases(store, tmp_path):
    made = store.populate()
    info = create_backup(store.settings, store.key, store.backups)
    assert info.path.name.startswith("healstation-backup-") and info.path.suffix == ".hsbak"

    report = restore_backup(info.path, tmp_path / "restored", store.key)
    assert report.integrity == "ok" and report.files == info.files and report.schema_revision

    restored = _open(tmp_path, tmp_path / "restored", store.kek)
    try:
        original, again = store.runtime, restored
        # Same case, same sealed assessment and result: decrypting them proves the case key came across intact.
        assert again.cases.key(made["case"]) == original.cases.key(made["case"])
        assert again.assessments.list(made["case"]) == original.assessments.list(made["case"])
        assert again.queue.result(again.queue.get(made["job"])) == original.queue.result(
            original.queue.get(made["job"])
        )
        assert again.attachments.get(made["case"], made["attachment"]).stage == "READY"
        assert again.audit.verify().ok  # the audit chain is signed with a key derived from the same KEK
        # The erased case stayed erased: it was gone before the backup was made.
        assert not (tmp_path / "restored" / "cases" / made["erased"]).exists()
    finally:
        restored.stop()


def test_the_archive_holds_no_plaintext_and_no_key(store):
    made = store.populate()
    raw = create_backup(store.settings, store.key, store.backups).path.read_bytes()
    for marker in (
        SENTINEL.encode(),
        made["case"].encode(),
        b"SQLite format 3\x00",
        b"\x89PNG\r\n\x1a\n",
        base64.b64encode(store.kek),
        store.kek,
        store.key,
    ):
        assert marker not in raw, marker


def test_a_backup_made_while_the_server_is_busy_is_consistent(store, tmp_path):
    store.populate()
    # A case created after the backup began is simply not in it; the snapshot itself is never half-written.
    info = create_backup(store.settings, store.key, store.backups)
    new_case(store.client)
    assert backup.verify_backup(info.path, store.key).integrity == "ok"


# ── what a wrong or damaged archive does ─────────────────────────────────────
def test_the_wrong_key_or_a_file_that_is_not_a_backup_is_refused_the_same_way(store, tmp_path):
    store.populate()
    path = create_backup(store.settings, store.key, store.backups).path
    with pytest.raises(BackupError) as wrong:
        restore_backup(path, tmp_path / "out1", backup_key(new_key()))
    junk = tmp_path / "junk.hsbak"
    junk.write_bytes(os.urandom(4096))
    with pytest.raises(BackupError) as notabackup:
        restore_backup(junk, tmp_path / "out2", store.key)
    assert wrong.value.code == notabackup.value.code == "WRONG_KEY_OR_FILE"
    assert not (tmp_path / "out1").exists() and not (tmp_path / "out2").exists()


def test_a_missing_file_is_named_as_missing(store, tmp_path):
    with pytest.raises(BackupError) as missing:
        restore_backup(tmp_path / "nope.hsbak", tmp_path / "out", store.key)
    assert missing.value.code == "NOT_FOUND"


@pytest.mark.parametrize("damage", ["truncate", "flip_middle", "flip_last_chunk", "append"])
def test_a_damaged_archive_is_refused_and_leaves_nothing_behind(store, tmp_path, damage):
    store.populate()
    path = create_backup(store.settings, store.key, store.backups).path
    data = bytearray(path.read_bytes())
    if damage == "truncate":
        data = data[: len(data) - 40]
    elif damage == "flip_middle":
        data[len(data) // 2] ^= 0x01
    elif damage == "flip_last_chunk":
        data[-5] ^= 0x01
    else:
        data += b"extra bytes after the end"
    path.write_bytes(bytes(data))
    with pytest.raises(BackupError) as refused:
        restore_backup(path, tmp_path / "out", store.key)
    assert refused.value.code in {"CORRUPT", "WRONG_KEY_OR_FILE"}
    assert not (tmp_path / "out").exists()
    assert [p.name for p in tmp_path.iterdir() if "restoring" in p.name] == []  # no half-restored staging directory


def _forge(path, key, members):
    """An authentic archive (sealed with the right key) holding whatever members a test wants."""
    writer = BlobWriter(path, key, backup.BLOB_CONTEXT)
    with tarfile.open(fileobj=writer, mode="w|") as archive:
        for name, payload, kind in members:
            info = tarfile.TarInfo(name)
            info.type = kind
            if kind == tarfile.SYMTYPE:
                info.linkname = "/etc/passwd"
                archive.addfile(info)
            else:
                info.size = len(payload)
                archive.addfile(info, io.BytesIO(payload))
    writer.close()


def _good_db(tmp_path):
    path = tmp_path / "good.db"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE alembic_version (version_num TEXT)")
    connection.execute("INSERT INTO alembic_version VALUES ('0010')")
    connection.commit()
    connection.close()
    return path.read_bytes()


def _manifest(files=0, size=0):
    return json.dumps({"format": backup.FORMAT, "blob_files": files, "blob_bytes": size}).encode()


REG = tarfile.REGTYPE


@pytest.mark.parametrize(
    "members_for",
    [
        lambda db: [("../escape.txt", b"x", REG), (backup.DB_MEMBER, db, REG), ("manifest.json", _manifest(), REG)],
        lambda db: [("/abs/escape.txt", b"x", REG), (backup.DB_MEMBER, db, REG), ("manifest.json", _manifest(), REG)],
        lambda db: [("blobs/../../escape.hse", b"x", REG), (backup.DB_MEMBER, db, REG), ("manifest.json", _manifest(), REG)],
        lambda db: [("blobs/a/b.hse", b"", tarfile.SYMTYPE), (backup.DB_MEMBER, db, REG), ("manifest.json", _manifest(), REG)],
        lambda db: [(backup.DB_MEMBER, db, REG), (backup.DB_MEMBER, db, REG), ("manifest.json", _manifest(), REG)],
        lambda db: [("extra.bin", b"x", REG), (backup.DB_MEMBER, db, REG), ("manifest.json", _manifest(), REG)],
        lambda db: [(backup.DB_MEMBER, db, REG)],  # no manifest
        lambda db: [("manifest.json", _manifest(), REG)],  # no database
        lambda db: [(backup.DB_MEMBER, db, REG), ("manifest.json", _manifest(files=3, size=9), REG)],  # counts disagree
        lambda db: [(backup.DB_MEMBER, b"not a database " * 50, REG), ("manifest.json", _manifest(), REG)],
        lambda db: [("blobs/a/b.hse", b"x", tarfile.DIRTYPE), (backup.DB_MEMBER, db, REG), ("manifest.json", _manifest(), REG)],
    ],
    ids=[
        "dotdot", "absolute", "blob-traversal", "symlink", "duplicate-db", "unexpected-name", "no-manifest",
        "no-database", "manifest-mismatch", "database-not-sqlite", "directory-member",
    ],
)  # fmt: skip
def test_a_hostile_but_authentic_archive_cannot_write_outside_or_pass_as_a_backup(tmp_path, members_for):
    key = backup_key(new_key())
    forged = tmp_path / "forged.hsbak"
    _forge(forged, key, members_for(_good_db(tmp_path)))
    with pytest.raises(BackupError) as refused:
        restore_backup(forged, tmp_path / "out", key)
    assert refused.value.code == "CORRUPT"
    assert not (tmp_path / "out").exists() and not (tmp_path / "escape.txt").exists()
    assert not (tmp_path.parent / "escape.txt").exists()
    assert [p.name for p in tmp_path.iterdir() if "restoring" in p.name] == []


def test_a_minimal_authentic_archive_is_accepted(tmp_path):
    key = backup_key(new_key())
    forged = tmp_path / "ok.hsbak"
    _forge(forged, key, [(backup.DB_MEMBER, _good_db(tmp_path), REG), ("manifest.json", _manifest(), REG)])
    assert restore_backup(forged, tmp_path / "out", key).integrity == "ok"
    assert _files(tmp_path / "out") == ["healstation.db"]


# ── restore never overwrites ─────────────────────────────────────────────────
def test_restore_refuses_a_directory_that_has_anything_in_it(store, tmp_path):
    store.populate()
    path = create_backup(store.settings, store.key, store.backups).path
    live = tmp_path / "live"
    live.mkdir()
    (live / "keep.txt").write_text("a live store's file")
    with pytest.raises(BackupError) as refused:
        restore_backup(path, live, store.key)
    assert refused.value.code == "TARGET_NOT_EMPTY" and _files(live) == ["keep.txt"]
    (tmp_path / "a_file").write_text("x")
    with pytest.raises(BackupError):
        restore_backup(path, tmp_path / "a_file", store.key)


def test_restore_never_targets_the_live_data_directory(store):
    path = create_backup(store.settings, store.key, store.backups).path
    with pytest.raises(BackupError) as refused:
        restore_backup(path, store.settings.data_dir, store.key)
    assert refused.value.code == "TARGET_NOT_EMPTY"


def test_an_empty_directory_is_a_valid_target(store, tmp_path):
    store.populate()
    path = create_backup(store.settings, store.key, store.backups).path
    empty = tmp_path / "empty"
    empty.mkdir()
    restore_backup(path, empty, store.key)
    assert (empty / "healstation.db").is_file()


# ── what goes into a backup ──────────────────────────────────────────────────
def test_a_blob_erased_while_the_backup_runs_is_skipped_not_fatal(store, tmp_path, monkeypatch):
    made = store.populate()
    real_glob = type(store.settings.data_dir).glob

    def glob_with_a_ghost(self, pattern, *args, **kwargs):
        found = list(real_glob(self, pattern, *args, **kwargs))
        if pattern == "*/*.hse":  # listed, then erased before it could be read
            found.append(self / made["case"] / "ghost.hse")
        return iter(found)

    monkeypatch.setattr(type(store.settings.data_dir), "glob", glob_with_a_ghost)
    info = create_backup(store.settings, store.key, store.backups)
    monkeypatch.undo()
    restore_backup(info.path, tmp_path / "restored", store.key)
    assert not any("ghost" in name for name in _files(tmp_path / "restored"))
    assert info.files == len([n for n in _files(tmp_path / "restored") if n.endswith(".hse")])


def test_the_backup_directory_may_not_be_inside_the_data_directory(store):
    with pytest.raises(BackupError) as refused:
        create_backup(store.settings, store.key, store.settings.data_dir / "backups")
    assert refused.value.code == "DIRECTORY_INSIDE_DATA"


def test_an_erased_case_is_not_in_a_backup_made_afterwards(store, tmp_path):
    made = store.populate()
    path = create_backup(store.settings, store.key, store.backups).path
    restore_backup(path, tmp_path / "restored", store.key)
    assert all(made["erased"] not in name for name in _files(tmp_path / "restored"))
    assert any(made["case"] in name for name in _files(tmp_path / "restored"))


def test_the_temporary_snapshot_is_removed_whatever_happens(store, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(backup, "_snapshot_database", boom)
    with pytest.raises(RuntimeError):
        create_backup(store.settings, store.key, store.backups)
    assert not [p for p in store.settings.data_dir.iterdir() if p.name.startswith(".backup-")]
    assert not list(store.backups.glob("*"))  # and no half-written archive


def test_a_failure_part_way_through_leaves_no_archive_and_no_partial_file(store, monkeypatch):
    store.populate()

    def boom(db):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(backup, "_schema_revision", boom)  # runs after the archive has been started
    # Keeping the exception keeps the frame, and the writer in it, alive: only an explicit abort removes the file.
    with pytest.raises(RuntimeError) as held:
        create_backup(store.settings, store.key, store.backups)
    assert held.value is not None
    assert not list(store.backups.glob("*")) and not [
        p for p in store.settings.data_dir.iterdir() if p.name.startswith(".backup-")
    ]


# ── keeping the directory tidy ───────────────────────────────────────────────
def _stamped(directory, moment):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / backup.archive_name(moment)
    path.write_bytes(b"x")
    return path


def test_prune_removes_old_archives_but_never_the_newest(tmp_path):
    now = datetime(2026, 6, 30, 3, 0, tzinfo=timezone.utc)
    old = _stamped(tmp_path, now - timedelta(days=40))
    older = _stamped(tmp_path, now - timedelta(days=90))
    recent = _stamped(tmp_path, now - timedelta(days=3))
    other = tmp_path / "notes.txt"
    other.write_text("not ours")
    assert backup.prune(tmp_path, 14, now) == 2
    assert not old.exists() and not older.exists() and recent.exists() and other.exists()


def test_a_stalled_schedule_cannot_delete_the_only_backup(tmp_path):
    now = datetime(2026, 6, 30, tzinfo=timezone.utc)
    only = _stamped(tmp_path, now - timedelta(days=400))
    assert backup.prune(tmp_path, 14, now) == 0 and only.exists()


def test_a_backup_that_died_part_way_is_cleaned_up_after_a_day(tmp_path):
    stale = tmp_path / (backup.archive_name(datetime(2026, 1, 1, tzinfo=timezone.utc)) + ".part")
    fresh = tmp_path / (backup.archive_name(datetime(2026, 1, 2, tzinfo=timezone.utc)) + ".part")
    stale.write_bytes(b"x")
    fresh.write_bytes(b"x")
    os.utime(stale, (time.time() - 3 * 86400,) * 2)
    backup.prune(tmp_path, 14, datetime.now(timezone.utc))
    assert not stale.exists() and fresh.exists()


# ── the nightly schedule ─────────────────────────────────────────────────────
class FakeClock:
    def __init__(self, local):  # a local time in IST
        self.at = local.replace(tzinfo=IST)

    def __call__(self):
        return self.at.astimezone(timezone.utc)


def _service(store, clock, **settings):
    s = store.settings.replace(backup_hour=2, backup_keep_days=14, **settings)
    return BackupService(s, store.key, metrics=Metrics(), audit=store.runtime.audit, now=clock, local_tz=IST)


def test_a_backup_is_due_after_the_chosen_hour_once_per_local_day(store):
    clock = FakeClock(datetime(2026, 6, 10, 1, 59))
    service = _service(store, clock)
    assert not service.due()  # before 02:00 local
    clock.at = datetime(2026, 6, 10, 2, 0, tzinfo=IST)
    assert service.due()
    assert service.run_if_due() is not None
    assert not service.due()  # done for today
    clock.at = datetime(2026, 6, 10, 23, 30, tzinfo=IST)
    assert not service.due()
    clock.at = datetime(2026, 6, 11, 2, 5, tzinfo=IST)
    assert service.due()  # a new local day


def test_the_local_day_not_the_utc_day_decides(store):
    # 23:30 on the 10th and 02:05 on the 11th (IST) are the same day in UTC (18:00 and 20:35 on the 10th) but two
    # different days for the clinic: the nightly backup is due again.
    clock = FakeClock(datetime(2026, 6, 10, 23, 30))
    service = _service(store, clock)
    assert service.run_if_due() is not None
    clock.at = datetime(2026, 6, 11, 2, 5, tzinfo=IST)
    assert service.due()


def test_without_a_backup_directory_nothing_is_ever_due(store):
    service = _service(store, FakeClock(datetime(2026, 6, 10, 12, 0)), backup_dir="")
    assert not service.enabled and not service.due() and service.run() is None


def test_a_successful_nightly_backup_is_counted_audited_and_prunes(store):
    for days in (30, 20):
        _stamped(store.backups, datetime(2026, 6, 10, 2, 0, tzinfo=IST) - timedelta(days=days))
    clock = FakeClock(datetime(2026, 6, 10, 2, 30))
    service = _service(store, clock)
    info = service.run()
    assert info is not None and info.path.is_file()
    assert [p.name for p, _ in backup.list_backups(store.backups)] == [info.path.name]  # the two stale ones are gone
    assert service.metrics.value("healstation_backups_total", outcome="ok") == 1
    entry = store.runtime.audit.entries(limit=1, action="backup.create")[0]
    assert entry["outcome"] == "ok" and entry["actor"] == "system"


def test_a_failing_backup_never_raises_and_is_visible(store):
    service = _service(
        store, FakeClock(datetime(2026, 6, 10, 3, 0)), backup_dir=str(store.settings.data_dir / "inside")
    )
    assert service.run() is None
    assert service.metrics.value("healstation_backups_total", outcome="failed") == 1
    entry = store.runtime.audit.entries(limit=1, action="backup.create")[0]
    assert entry["outcome"] == "failed"


def test_two_backups_do_not_run_at_once(store):
    service = _service(store, FakeClock(datetime(2026, 6, 10, 3, 0)))
    assert service._lock.acquire(blocking=False)
    try:
        assert service.run() is None
    finally:
        service._lock.release()
    assert service.run() is not None


def test_the_maintenance_loop_starts_a_due_backup(store, monkeypatch):
    started = []
    monkeypatch.setattr(store.runtime.backups, "due", lambda: True)
    monkeypatch.setattr(store.runtime.backups, "run", lambda: started.append(True))
    store.runtime.settings.sweep_interval_seconds = 0.01
    store.runtime._stop_event.clear()
    deadline = time.monotonic() + 3
    import threading

    thread = threading.Thread(target=store.runtime._maintain, daemon=True)
    thread.start()
    while not started and time.monotonic() < deadline:
        time.sleep(0.02)
    store.runtime._stop_event.set()
    thread.join(timeout=2)
    assert started


def test_metrics_report_the_age_of_the_newest_backup_only_when_backups_are_configured(store, tmp_path):
    text = store.client.get("/api/v2/metrics").text
    assert "healstation_last_backup_timestamp_seconds 0" in text
    info = create_backup(store.settings, store.key, store.backups)
    stamp = int(backup.archive_time(info.path).timestamp())
    assert f"healstation_last_backup_timestamp_seconds {stamp}" in store.client.get("/api/v2/metrics").text
    store.runtime.settings.backup_dir = ""
    assert "healstation_last_backup_timestamp_seconds" not in store.client.get("/api/v2/metrics").text


# ── the key export ───────────────────────────────────────────────────────────
PASSPHRASE = "a long passphrase for the safe"


def test_a_sealed_key_export_round_trips_and_does_not_contain_the_key():
    kek = new_key()
    text = keyexport.seal_kek(kek, PASSPHRASE)
    assert base64.b64encode(kek).decode() not in text and kek.hex() not in text
    opened, fingerprint = keyexport.open_kek(text, PASSPHRASE)
    assert opened == kek and fingerprint == keyexport.fingerprint(kek) == json.loads(text)["fingerprint"]
    assert keyexport.fingerprint(kek) != keyexport.fingerprint(new_key())


def test_a_wrong_passphrase_or_a_changed_file_is_refused():
    kek = new_key()
    text = keyexport.seal_kek(kek, PASSPHRASE)
    with pytest.raises(keyexport.KeyExportError):
        keyexport.open_kek(text, "a different long passphrase")
    document = json.loads(text)
    sealed = bytearray(base64.b64decode(document["sealed_key"]))
    sealed[-1] ^= 1
    document["sealed_key"] = base64.b64encode(bytes(sealed)).decode()
    with pytest.raises(keyexport.KeyExportError):
        keyexport.open_kek(json.dumps(document), PASSPHRASE)
    document = json.loads(text)
    document["fingerprint"] = "0" * 16
    with pytest.raises(keyexport.KeyExportError):
        keyexport.open_kek(json.dumps(document), PASSPHRASE)


def test_a_short_passphrase_is_refused():
    with pytest.raises(keyexport.KeyExportError):
        keyexport.seal_kek(new_key(), "short")


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["kdf"].update(n=2**30),  # would ask for 128 GiB of memory
        lambda d: d["kdf"].update(r=1000),
        lambda d: d["kdf"].update(n=3),
        lambda d: d.update(format="something-else"),
        lambda d: d.update(version=99),
        lambda d: d["kdf"].update(name="md5"),
        lambda d: d.pop("sealed_key"),
        lambda d: d["kdf"].update(salt="not base64!!"),
    ],
)
def test_a_hostile_key_export_cannot_make_the_machine_work_hard_or_crash(mutate):
    document = json.loads(keyexport.seal_kek(new_key(), PASSPHRASE))
    mutate(document)
    started = time.monotonic()
    with pytest.raises(keyexport.KeyExportError):
        keyexport.open_kek(json.dumps(document), PASSPHRASE)
    assert time.monotonic() - started < 2


@pytest.mark.parametrize("text", ["", "not json", "[]", "null", "{}", '{"format": 1}'])
def test_something_that_is_not_an_export_is_refused(text):
    with pytest.raises(keyexport.KeyExportError):
        keyexport.open_kek(text, PASSPHRASE)


# ── the command line ─────────────────────────────────────────────────────────
@pytest.fixture
def command(store, monkeypatch, capsys):
    monkeypatch.setattr(cli, "current_settings", lambda: store.settings)
    monkeypatch.setattr(cli, "current_kek", lambda settings: store.kek)

    def run(*argv, stdin=None):
        if stdin is not None:
            monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
        code = cli.main(list(argv))
        out = capsys.readouterr()
        return code, out.out, out.err

    return run


def test_the_backup_restore_drill_from_the_command_line(store, command, tmp_path):
    store.populate()
    code, out, _ = command("backup", "--to", str(tmp_path / "usb"))
    assert code == 0 and "files" in out
    archive = next((tmp_path / "usb").glob("*.hsbak"))
    assert command("verify-backup", str(archive))[0] == 0
    code, out, _ = command("restore", "--from", str(archive), "--to", str(tmp_path / "new-machine"))
    assert code == 0 and "Restored" in out and (tmp_path / "new-machine" / "healstation.db").is_file()
    code, _, err = command("restore", "--from", str(archive), "--to", str(tmp_path / "new-machine"))
    assert code == 1 and "TARGET_NOT_EMPTY" in err


def test_backup_with_nowhere_to_write_says_so(store, command):
    store.settings.backup_dir = ""
    code, _, err = command("backup")
    assert code == 1 and "--to" in err


def test_backup_uses_the_configured_directory_by_default(store, command):
    code, out, _ = command("backup")
    assert code == 0 and list(store.backups.glob("*.hsbak"))


def test_verifying_with_the_wrong_key_is_refused(store, command, monkeypatch, tmp_path):
    store.populate()
    command("backup", "--to", str(tmp_path / "usb"))
    archive = next((tmp_path / "usb").glob("*.hsbak"))
    monkeypatch.setattr(cli, "current_kek", lambda settings: new_key())
    code, _, err = command("verify-backup", str(archive))
    assert code == 1 and "WRONG_KEY_OR_FILE" in err


def test_a_missing_key_is_reported_not_a_traceback(store, command, monkeypatch):
    def missing(settings):
        raise KeyUnavailableError("No key-encryption key found.")

    monkeypatch.setattr(cli, "current_kek", missing)
    code, _, err = command("backup", "--to", "/tmp/x-never-created")
    assert code == 1 and "No key-encryption key" in err


def test_export_and_import_the_key_on_a_new_machine(store, command, tmp_path):
    out_file = tmp_path / "kek-export.json"
    code, out, _ = command("export-key", "--out", str(out_file), "--passphrase-stdin", stdin=PASSPHRASE + "\n")
    assert code == 0 and keyexport.fingerprint(store.kek) in out
    assert base64.b64encode(store.kek).decode() not in out_file.read_text()
    assert (
        command("export-key", "--out", str(out_file), "--passphrase-stdin", stdin=PASSPHRASE + "\n")[0] == 1
    )  # no overwrite

    new_kek_file = tmp_path / "new-machine" / "kek.key"
    code, out, _ = command(
        "import-key", "--from", str(out_file), "--out", str(new_kek_file), "--passphrase-stdin", stdin=PASSPHRASE + "\n"
    )
    assert code == 0 and base64.b64decode(new_kek_file.read_text()) == store.kek
    assert (new_kek_file.stat().st_mode & 0o077) == 0 or os.name == "nt"  # private to its owner
    again = command(
        "import-key", "--from", str(out_file), "--out", str(new_kek_file), "--passphrase-stdin", stdin=PASSPHRASE + "\n"
    )
    assert again[0] == 1 and "already exists" in again[2]  # an existing key is never replaced
    wrong = command(
        "import-key",
        "--from",
        str(out_file),
        "--out",
        str(tmp_path / "other.key"),
        "--passphrase-stdin",
        stdin="not the passphrase!\n",
    )
    assert wrong[0] == 1 and not (tmp_path / "other.key").exists()


def test_export_key_to_standard_output_keeps_the_pipe_clean(store, command):
    code, out, err = command("export-key", "--out", "-", "--passphrase-stdin", stdin=PASSPHRASE + "\n")
    assert code == 0
    sealed = json.loads(out)  # nothing but the sealed document, so `> file` and pipes work
    assert keyexport.open_kek(out, PASSPHRASE)[0] == store.kek and "sealed_key" in sealed
    assert "Key fingerprint" in err and "Key fingerprint" not in out  # the human note goes to stderr
    assert base64.b64encode(store.kek).decode() not in out


def test_generate_key_makes_a_private_file_and_never_replaces_one(store, command, tmp_path):
    target = tmp_path / "secrets" / "kek.key"
    code, out, _ = command("generate-key", "--out", str(target))
    key = base64.b64decode(target.read_text())
    assert code == 0 and len(key) == 32 and keyexport.fingerprint(key) in out
    assert key not in out.encode() and base64.b64encode(key).decode() not in out
    assert (target.stat().st_mode & 0o077) == 0 or os.name == "nt"
    again = command("generate-key", "--out", str(target))
    assert again[0] == 1 and "already exists" in again[2]
    assert base64.b64decode(target.read_text()) == key  # the first key is untouched


# ── configuration checks (OPS-07) ────────────────────────────────────────────
def test_a_backup_directory_inside_the_data_directory_stops_the_server(tmp_path):
    data = tmp_path / "data"
    inside = Settings(data_dir=data, backup_dir=str(data / "backups"))
    assert any("BACKUP_DIR" in p for p in config_check.problems(inside))
    contains = Settings(data_dir=tmp_path / "usb" / "data", backup_dir=str(tmp_path / "usb"))
    assert any("BACKUP_DIR" in p for p in config_check.problems(contains))
    assert not any(
        "BACKUP_DIR" in p for p in config_check.problems(Settings(data_dir=data, backup_dir=str(tmp_path / "usb")))
    )


def test_a_hub_without_backups_is_warned(tmp_path):
    hub = Settings(deployment_mode="hub", data_dir=tmp_path, backup_dir="")
    assert any("BACKUP_DIR is not set" in w for w in config_check.warnings(hub))
    single = Settings(deployment_mode="single", data_dir=tmp_path, backup_dir="")
    assert not any("BACKUP_DIR" in w for w in config_check.warnings(single))


def test_a_backup_on_the_same_drive_or_kept_longer_than_the_cases_is_warned(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "data", backup_dir=str(tmp_path / "backups"), case_retention_days=7, backup_keep_days=30
    )
    (tmp_path / "data").mkdir()
    found = " ".join(config_check.warnings(settings))
    assert "same drive" in found and "BACKUP_KEEP_DAYS (30)" in found
    fine = settings.replace(backup_keep_days=7)
    assert "BACKUP_KEEP_DAYS" not in " ".join(config_check.warnings(fine))


def test_the_backup_directory_is_never_part_of_what_is_backed_up(store):
    store.populate()
    create_backup(store.settings, store.key, store.backups)
    second = create_backup(
        store.settings, store.key, store.backups, now=datetime.now(timezone.utc) + timedelta(seconds=5)
    )
    assert second.size_bytes < 5 * 1024 * 1024  # it did not swallow the first archive
