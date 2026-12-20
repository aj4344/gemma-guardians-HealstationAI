"""Administration from the command line: ``python -m healstation.cli <command>``.

The first administrator is created here, on the machine itself — there is no default account and no
sign-up page. Passwords are read from the terminal (or from standard input with ``--password-stdin``
for scripted installs), never taken from a command-line argument, which other users could see in the
process list.
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from collections.abc import Callable

from healstation.security.auth import AuthError, UserView
from healstation.security.principal import ROLES

MESSAGES = {
    "WEAK_PASSWORD": "That password is too weak: use at least 10 characters, not containing the username.",
    "USER_EXISTS": "An account with that username already exists.",
    "VALIDATION_ERROR": "Usernames are 3–64 characters (letters, digits, . _ -); role must be one of: "
    + ", ".join(ROLES),
    "NOT_FOUND": "No such account.",
    "WEAK_PIN": "A PIN is 4 to 8 digits and is not a sequence or one repeated digit.",
    "LAST_ADMIN": "That would leave no active admin.",
}


def _read_password(use_stdin: bool, confirm: bool = True, prompt: str = "Password: ") -> str:
    if use_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass(prompt)
    if confirm and getpass.getpass("Repeat: ") != first:
        raise SystemExit("The entries do not match.")
    return first


def _print_user(user: UserView) -> None:
    state = "locked" if user.locked else user.status
    print(f"{user.username}\t{user.role}\t{user.facility_id or '-'}\t{state}")


def _find(runtime, username: str) -> UserView:
    name = username.strip().lower()
    for user in runtime.auth.list_users():
        if user.username == name:
            return user
    raise AuthError("NOT_FOUND")


def run(args: argparse.Namespace, runtime) -> int:
    auth = runtime.auth
    try:
        if args.command in {"create-user", "create-admin"}:
            role = "admin" if args.command == "create-admin" else args.role
            user = auth.create_user(args.username, _read_password(args.password_stdin), role, args.facility)
            runtime.audit.record(
                "user.create", actor="cli", role="admin", object_ref=f"user:{user.id}", detail={"role": role}
            )
            print(f"Created {role} account '{user.username}'.")
        elif args.command == "list-users":
            for user in auth.list_users():
                _print_user(user)
        elif args.command == "reset-password":
            user = _find(runtime, args.username)
            auth.update_user(user.id, password=_read_password(args.password_stdin))
            runtime.audit.record(
                "user.update", actor="cli", role="admin", object_ref=f"user:{user.id}", detail={"password": True}
            )
            print(f"Password changed for '{user.username}'. Their sessions were ended.")
        elif args.command == "unlock":
            user = _find(runtime, args.username)
            auth.update_user(user.id, unlock=True)
            runtime.audit.record("user.unlock", actor="cli", role="admin", object_ref=f"user:{user.id}")
            print(f"Unlocked '{user.username}'.")
        elif args.command == "set-pin":
            auth.set_pin(_read_password(args.pin_stdin, prompt="PIN (4-8 digits): "))
            runtime.audit.record("device.pin_set", actor="cli", role="admin")
            print("PIN set. The app now asks for it, and locks after DEVICE_LOCK_IDLE_MINUTES without use.")
        elif args.command == "clear-pin":
            auth.clear_pin()
            runtime.audit.record("device.pin_clear", actor="cli", role="admin")
            print("PIN removed.")
        elif args.command == "audit-verify":
            verdict = runtime.audit.verify()
            print(
                json.dumps(
                    {"ok": verdict.ok, "checked": verdict.checked, "head": verdict.head, "broken_at": verdict.broken_at}
                )
            )
            return 0 if verdict.ok else 2
        elif args.command == "audit-tail":
            for entry in reversed(runtime.audit.entries(limit=args.limit)):
                print(json.dumps(entry, ensure_ascii=False))
    except AuthError as error:
        print(MESSAGES.get(error.code, f"Refused ({error.code})."), file=sys.stderr)
        return 1
    return 0


# ── backups and the key (OPS-06): these never start the server or open the live store for writing ──────────────
STANDALONE = {"backup", "restore", "verify-backup", "export-key", "import-key", "generate-key"}


def current_settings():
    from healstation.settings import Settings

    return Settings()


def current_kek(settings) -> bytes:
    """The installation's key-encryption key, found the way the server finds it. Never created here."""
    from healstation.store.crypto import KekSettings, load_kek

    kek, _source = load_kek(
        KekSettings(
            env_value=settings.kek_env,
            file=settings.kek_file,
            use_keyring=settings.kek_use_keyring,
            auto_create=False,
        )
    )
    return kek


def run_standalone(args: argparse.Namespace) -> int:
    from pathlib import Path

    from healstation import backup
    from healstation.store import keyexport
    from healstation.store.crypto import CryptoError, new_key, write_key_file

    settings = current_settings()
    try:
        if args.command == "backup":
            directory = args.to or settings.backup_dir
            if not directory:
                print("Say where to write it: --to DIRECTORY (or set BACKUP_DIR).", file=sys.stderr)
                return 1
            info = backup.create_backup(settings, backup.backup_key(current_kek(settings)), Path(directory))
            print(f"{info.path}\t{info.files} files\t{info.size_bytes} bytes")
        elif args.command == "restore":
            report = backup.restore_backup(Path(args.source), Path(args.to), backup.backup_key(current_kek(settings)))
            print(
                f"Restored {report.files} files into {args.to} (backup made {report.created}, "
                f"schema {report.schema_revision}, database check: {report.integrity}).\n"
                "Start the server with DATA_DIR pointing there and the same key. Expired data is removed on start-up."
            )
        elif args.command == "verify-backup":
            report = backup.verify_backup(Path(args.source), backup.backup_key(current_kek(settings)))
            print(
                f"OK: made {report.created}, {report.files} files, schema {report.schema_revision}, database check: {report.integrity}."
            )
        elif args.command == "generate-key":
            out = Path(args.out)
            if out.exists():
                print(f"{out} already exists; it was not overwritten.", file=sys.stderr)
                return 1
            key = new_key()
            write_key_file(out, key)
            print(f"Wrote {out}. Key fingerprint: {keyexport.fingerprint(key)}")
        elif args.command == "export-key":
            passphrase = _read_password(args.passphrase_stdin, prompt="Passphrase to seal the key with: ")
            kek = current_kek(settings)
            note = f"Key fingerprint: {keyexport.fingerprint(kek)} — write it on the copy you keep."
            if args.out == "-":  # to a pipe: the sealed JSON is the only thing on standard output
                sys.stdout.write(keyexport.seal_kek(kek, passphrase))
                sys.stdout.flush()
                print(note, file=sys.stderr)
                return 0
            out = Path(args.out)
            if out.exists():
                print(f"{out} already exists; it was not overwritten.", file=sys.stderr)
                return 1
            out.write_text(keyexport.seal_kek(kek, passphrase), encoding="utf-8")
            print(f"Wrote {out}. {note}")
        elif args.command == "import-key":
            passphrase = _read_password(args.passphrase_stdin, confirm=False, prompt="Passphrase: ")
            kek, fingerprint = keyexport.open_kek(Path(args.source).read_text(encoding="utf-8"), passphrase)
            destination = Path(args.out) if args.out else settings.kek_file
            if destination is None or destination.exists():
                print(f"{destination} already exists; it was not overwritten.", file=sys.stderr)
                return 1
            write_key_file(destination, kek)
            print(f"Key {fingerprint} written to {destination}.")
    except backup.BackupError as error:
        print(f"Refused ({error.code}): {error}", file=sys.stderr)
        return 1
    except (CryptoError, OSError) as error:
        print(f"Refused: {error}", file=sys.stderr)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m healstation.cli", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    def with_password(p):
        p.add_argument("--password-stdin", action="store_true", help="read the password from standard input")

    create = sub.add_parser("create-user", help="create an account")
    create.add_argument("--username", required=True)
    create.add_argument("--role", required=True, choices=ROLES)
    create.add_argument("--facility", help="facility id; medical officers see the cases of their facility")
    with_password(create)
    admin = sub.add_parser("create-admin", help="create an administrator account")
    admin.add_argument("--username", required=True)
    admin.add_argument("--facility")
    with_password(admin)
    sub.add_parser("list-users", help="list accounts")
    reset = sub.add_parser("reset-password", help="set a new password and end the account's sessions")
    reset.add_argument("--username", required=True)
    with_password(reset)
    unlock = sub.add_parser("unlock", help="clear a lockout")
    unlock.add_argument("--username", required=True)
    pin = sub.add_parser("set-pin", help="single device: require a PIN to open the app")
    pin.add_argument("--pin-stdin", action="store_true", help="read the PIN from standard input")
    sub.add_parser("clear-pin", help="single device: remove the PIN")
    sub.add_parser("audit-verify", help="check the audit log's hash chain (exit status 2 when it is broken)")
    sub.add_parser(
        "check-config", help="check the configuration without starting the server (exit status 1 on a problem)"
    )
    snap = sub.add_parser("backup", help="write one encrypted backup file now (the server can keep running)")
    snap.add_argument("--to", help="directory for the backup (default: BACKUP_DIR)")
    restore = sub.add_parser("restore", help="unpack a backup into a NEW, empty directory (never over a live store)")
    restore.add_argument("--from", dest="source", required=True, metavar="FILE")
    restore.add_argument("--to", required=True, metavar="DIRECTORY")
    verify = sub.add_parser("verify-backup", help="the restore drill: unpack into a scratch directory, check, delete")
    verify.add_argument("source", metavar="FILE")
    export = sub.add_parser(
        "export-key", help="write the key-encryption key sealed under a passphrase, to keep elsewhere"
    )
    export.add_argument("--out", required=True, metavar="FILE", help="a new file, or - for standard output")
    export.add_argument("--passphrase-stdin", action="store_true", help="read the passphrase from standard input")
    gen = sub.add_parser("generate-key", help="make a new key-encryption key file (refuses to overwrite one)")
    gen.add_argument("--out", required=True, metavar="FILE")
    keyin = sub.add_parser("import-key", help="restore the key from a sealed export (on a new machine)")
    keyin.add_argument("--from", dest="source", required=True, metavar="FILE")
    keyin.add_argument("--out", metavar="FILE", help="where to put the key (default: KEK_FILE)")
    keyin.add_argument("--passphrase-stdin", action="store_true", help="read the passphrase from standard input")
    tail = sub.add_parser("audit-tail", help="print the newest audit entries")
    tail.add_argument("--limit", type=int, default=20)
    return parser


def check_config(runtime_factory: Callable) -> int:
    """The startup checks, without starting anything (OPS-07). Works even when the case store cannot be opened."""
    from healstation import config_check
    from healstation.settings import Settings

    runtime = None
    try:
        runtime = runtime_factory()
        settings, has_admin = runtime.settings, runtime.auth.has_active_admin
    except Exception as error:  # a missing key, an unwritable data directory...: reported, not a traceback
        settings, has_admin = Settings(), None
        print(f"PROBLEM: the case store could not be opened ({type(error).__name__}); see docs/mode-b.md and the log.")
        failed = True
    else:
        failed = False
    try:
        for problem in config_check.problems(settings, has_admin=has_admin):
            print(f"PROBLEM: {problem}")
            failed = True
        for warning in config_check.warnings(settings):
            print(f"warning: {warning}")
    finally:
        if runtime is not None:
            runtime.db.dispose()
    if not failed:
        print("The configuration is usable.")
    return 1 if failed else 0


def main(argv: list[str] | None = None, runtime_factory: Callable | None = None) -> int:
    args = build_parser().parse_args(argv)
    if runtime_factory is None:
        from healstation.runtime import Runtime

        runtime_factory = Runtime
    if args.command in STANDALONE:
        return run_standalone(args)
    if args.command == "check-config":
        return check_config(runtime_factory)
    runtime = runtime_factory()
    try:
        return run(args, runtime)
    finally:
        runtime.db.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
