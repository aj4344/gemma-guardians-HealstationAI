"""Accounts, passwords and sessions (IAM-01, IAM-02).

Passwords are hashed with Argon2id. A session is a random cookie value of which only the SHA-256 is
stored; it ends after an idle period and after an absolute limit, and signing out, disabling the
account or changing the password ends it at once. Wrong passwords are throttled per account and
overall, and an unknown username takes as long to refuse as a known one so the form does not reveal
which accounts exist.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError

from healstation.security.principal import ADMIN, LOCAL_PRINCIPAL, ROLES, Principal
from healstation.settings import Settings
from healstation.store.crypto import derive_key
from healstation.store.db import Database
from healstation.store.models import DevicePin, User, UserSession, utcnow

PIN = re.compile(r"^\d{4,8}$")
USERNAME = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,63}$")
MAX_PASSWORD_LENGTH = 128
_TOUCH_INTERVAL = timedelta(seconds=30)  # how often a busy session's last-seen time is written
_MAX_TRACKED_NAMES = 10_000


class AuthError(Exception):
    """A refused sign-in or account change. ``code`` is an API reason code."""

    def __init__(self, code: str, retry_after_s: int | None = None):
        super().__init__(code)
        self.code = code
        self.retry_after_s = retry_after_s


@dataclass(frozen=True)
class UserView:
    id: str
    username: str
    role: str
    facility_id: str | None
    status: str
    locked: bool
    created_at: datetime
    last_login_at: datetime | None


@dataclass(frozen=True)
class Login:
    principal: Principal
    token: str
    csrf: str


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_username(value: str) -> str:
    return value.strip().lower()


def check_password(password: str, username: str, minimum: int) -> None:
    """Length is what matters (NIST SP 800-63B); also refuse the obvious: the username, one repeated character."""
    if len(password) < minimum or len(password) > MAX_PASSWORD_LENGTH:
        raise AuthError("WEAK_PASSWORD")
    lowered = password.lower()
    if len(set(password)) < 4 or (username and username in lowered):
        raise AuthError("WEAK_PASSWORD")


def _view(user: User, now: datetime) -> UserView:
    return UserView(
        id=user.id,
        username=user.username,
        role=user.role,
        facility_id=user.facility_id,
        status=user.status,
        locked=bool(user.locked_until and user.locked_until > now),
        created_at=user.created_at,
        last_login_at=user.last_login_at,
    )


class AuthService:
    def __init__(
        self,
        db: Database,
        kek: bytes,
        settings: Settings,
        clock: Callable[[], datetime] = utcnow,
        hasher: PasswordHasher | None = None,
    ):
        self.db = db
        self.settings = settings
        self.clock = clock
        self.hasher = hasher or PasswordHasher()  # Argon2id with the library's current defaults
        # The CSRF token is derived from the session cookie, so nothing about it is stored (IAM-02).
        self._csrf_key = derive_key(kek, "healstation/csrf/v1")
        self._dummy_hash: str | None = None
        self._lock = threading.Lock()
        self._unknown_failures: dict[str, tuple[int, datetime]] = {}  # name → (failures, locked until)
        self._attempt_times: deque[float] = deque()
        # (when it was read, whether a PIN is set). Until the first successful read the answer is the closed one:
        # a device whose PIN state cannot be known is treated as locked, never as open.
        self._pin_cache: tuple[float, bool] = (float("-inf"), True)
        self.pin_enabled()

    # ── accounts ──────────────────────────────────────────────────────────────

    def create_user(self, username: str, password: str, role: str, facility_id: str | None = None) -> UserView:
        name = normalize_username(username)
        if not USERNAME.fullmatch(name) or role not in ROLES:
            raise AuthError("VALIDATION_ERROR")
        check_password(password, name, self.settings.password_min_length)
        with self.db.session() as session:
            if session.scalar(select(User.id).where(User.username == name)) is not None:
                raise AuthError("USER_EXISTS")
            user = User(
                id=secrets.token_hex(16),
                username=name,
                password_hash=self.hasher.hash(password),
                role=role,
                facility_id=(facility_id or None),
                created_at=self.clock(),
            )
            session.add(user)
            session.flush()
            return _view(user, self.clock())

    def list_users(self) -> list[UserView]:
        now = self.clock()
        with self.db.session() as session:
            return [_view(u, now) for u in session.scalars(select(User).order_by(User.created_at, User.username))]

    def get_user(self, user_id: str) -> UserView | None:
        with self.db.session() as session:
            user = session.get(User, user_id)
            return None if user is None else _view(user, self.clock())

    def has_active_admin(self) -> bool:
        with self.db.session() as session:
            return bool(
                session.scalar(
                    select(func.count()).select_from(User).where(User.role == ADMIN, User.status == "active")
                )
            )

    def update_user(
        self,
        user_id: str,
        *,
        role: str | None = None,
        facility_id: str | None = None,
        status: str | None = None,
        password: str | None = None,
        unlock: bool = False,
    ) -> UserView:
        if role is not None and role not in ROLES:
            raise AuthError("VALIDATION_ERROR")
        if status is not None and status not in {"active", "disabled"}:
            raise AuthError("VALIDATION_ERROR")
        revoke = False
        with self.db.session() as session:
            user = session.get(User, user_id)
            if user is None:
                raise AuthError("NOT_FOUND")
            demoting = (
                user.role == ADMIN
                and user.status == "active"
                and ((role is not None and role != ADMIN) or status == "disabled")
            )
            if demoting:
                others = session.scalar(
                    select(func.count())
                    .select_from(User)
                    .where(User.role == ADMIN, User.status == "active", User.id != user.id)
                )
                if not others:
                    raise AuthError("LAST_ADMIN")  # the clinic would be locked out of its own accounts
            if role is not None and role != user.role:
                user.role = role
                revoke = True  # a session must not outlive the permissions it was granted under
            if facility_id is not None:
                user.facility_id = facility_id or None
                revoke = True
            if status is not None and status != user.status:
                user.status = status
                revoke = revoke or status == "disabled"
            if password is not None:
                check_password(password, user.username, self.settings.password_min_length)
                user.password_hash = self.hasher.hash(password)
                user.failed_attempts, user.locked_until = 0, None
                revoke = True
            if unlock:
                user.failed_attempts, user.locked_until = 0, None
            session.flush()
            view = _view(user, self.clock())
        if revoke:
            self.revoke_user(user_id)
        return view

    def change_password(self, user_id: str, current: str, new: str) -> None:
        with self.db.session() as session:
            user = session.get(User, user_id)
            if user is None or not self._verify(user.password_hash, current):
                raise AuthError("INVALID_CREDENTIALS")
            check_password(new, user.username, self.settings.password_min_length)
            user.password_hash = self.hasher.hash(new)
        self.revoke_user(user_id)

    # ── signing in ────────────────────────────────────────────────────────────

    def _verify(self, stored_hash: str, password: str) -> bool:
        try:
            return self.hasher.verify(stored_hash, password)
        except (VerificationError, InvalidHashError):
            return False

    def _burn_time(self, password: str) -> None:
        """Spend the time a real check would, so an unknown name is not faster to refuse."""
        if self._dummy_hash is None:
            self._dummy_hash = self.hasher.hash(secrets.token_hex(8))
        self._verify(self._dummy_hash, password)

    def _admit_attempt(self) -> None:
        """At most ``login_rate_per_minute`` attempts a minute across the whole server."""
        now = time.monotonic()
        with self._lock:
            while self._attempt_times and now - self._attempt_times[0] > 60:
                self._attempt_times.popleft()
            if len(self._attempt_times) >= self.settings.login_rate_per_minute:
                raise AuthError("RATE_LIMITED", retry_after_s=30)
            self._attempt_times.append(now)

    def _unknown_locked(self, name: str, now: datetime) -> int | None:
        with self._lock:
            count, until = self._unknown_failures.get(name, (0, now))
            if count >= self.settings.login_max_attempts and until > now:
                return max(1, int((until - now).total_seconds()))
        return None

    def _note_unknown_failure(self, name: str, now: datetime) -> None:
        with self._lock:
            if len(self._unknown_failures) >= _MAX_TRACKED_NAMES:
                self._unknown_failures.clear()  # bounded memory; an attacker gains nothing from the reset
            count, until = self._unknown_failures.get(name, (0, now))
            if until <= now:
                count = 0
            count += 1
            self._unknown_failures[name] = (count, now + timedelta(minutes=self.settings.login_lockout_minutes))

    def login(self, username: str, password: str) -> Login:
        self._admit_attempt()
        name = normalize_username(username)
        now = self.clock()
        if len(password) > MAX_PASSWORD_LENGTH * 4:
            raise AuthError("INVALID_CREDENTIALS")  # never feed a huge body to the hasher
        with self.db.session() as session:
            user = session.scalar(select(User).where(User.username == name))
            if user is None:
                wait = self._unknown_locked(name, now)
                if wait is not None:
                    raise AuthError("ACCOUNT_LOCKED", retry_after_s=wait)
                self._burn_time(password)
                self._note_unknown_failure(name, now)
                raise AuthError("INVALID_CREDENTIALS")
            if user.locked_until and user.locked_until > now:
                raise AuthError("ACCOUNT_LOCKED", retry_after_s=max(1, int((user.locked_until - now).total_seconds())))
            if user.status != "active" or not self._verify(user.password_hash, password):
                if user.status != "active":
                    self._burn_time(password)
                else:
                    user.failed_attempts = (user.failed_attempts or 0) + 1
                    if user.failed_attempts >= self.settings.login_max_attempts:
                        user.locked_until = now + timedelta(minutes=self.settings.login_lockout_minutes)
                        user.failed_attempts = 0
                session.commit()  # keep the count even though we raise below
                raise AuthError("INVALID_CREDENTIALS")
            user.failed_attempts, user.locked_until, user.last_login_at = 0, None, now
            if self.hasher.check_needs_rehash(user.password_hash):
                user.password_hash = self.hasher.hash(password)
            principal = Principal(
                id=user.id, role=user.role, username=user.username, facility_id=user.facility_id, kind="user"
            )
        token = self._open_session(user_id=principal.id)
        return Login(principal, token, self.csrf_for(token))

    # ── sessions ──────────────────────────────────────────────────────────────

    def _open_session(self, user_id: str | None) -> str:
        token = secrets.token_urlsafe(32)  # always a fresh value: nothing a client sent is ever reused (fixation)
        now = self.clock()
        with self.db.session() as session:
            session.add(
                UserSession(
                    token_hash=_digest(token),
                    user_id=user_id,
                    created_at=now,
                    last_seen_at=now,
                    expires_at=now + timedelta(hours=self.settings.session_absolute_hours),
                )
            )
        return token

    def resolve(self, token: str | None) -> Principal | None:
        """The signed-in user for a session cookie, or None when it is unknown, ended or expired."""
        if not token or len(token) > 128:
            return None
        now = self.clock()
        with self.db.session() as session:
            row = session.get(UserSession, _digest(token))
            if row is None or row.revoked or row.user_id is None:
                return None
            if row.expires_at <= now or now - row.last_seen_at > timedelta(minutes=self.settings.session_idle_minutes):
                row.revoked = True
                return None
            user = session.get(User, row.user_id)
            if user is None or user.status != "active":
                return None
            if now - row.last_seen_at > _TOUCH_INTERVAL:
                row.last_seen_at = now
            return Principal(
                id=user.id, role=user.role, username=user.username, facility_id=user.facility_id, kind="user"
            )

    def csrf_for(self, token: str) -> str:
        return hmac.new(self._csrf_key, token.encode(), hashlib.sha256).hexdigest()

    def csrf_ok(self, token: str, supplied: str | None) -> bool:
        return bool(supplied) and hmac.compare_digest(self.csrf_for(token), supplied)

    def logout(self, token: str | None) -> None:
        if token:
            with self.db.session() as session:
                session.execute(
                    update(UserSession).where(UserSession.token_hash == _digest(token)).values(revoked=True)
                )

    def revoke_user(self, user_id: str) -> None:
        with self.db.session() as session:
            session.execute(update(UserSession).where(UserSession.user_id == user_id).values(revoked=True))

    def purge_sessions(self) -> int:
        """Delete sessions that can no longer be used (run by the sweeper)."""
        cutoff = self.clock() - timedelta(days=1)
        with self.db.session() as session:
            result = session.execute(
                UserSession.__table__.delete().where(
                    (UserSession.expires_at <= cutoff)
                    | (UserSession.revoked.is_(True) & (UserSession.last_seen_at <= cutoff))
                )
            )
            return result.rowcount or 0

    # ── device PIN (single-device installations, IAM-04) ─────────────────────────

    def pin_enabled(self) -> bool:
        """Whether a PIN is set. Cached for two seconds: the CLI sets it from another process, and every
        request asks. If the database cannot be read the last answer stands (or "locked", before the first
        one): a storage fault must never open a locked device."""
        now = time.monotonic()
        checked_at, enabled = self._pin_cache
        if now - checked_at < 2.0:
            return enabled
        try:
            with self.db.session() as session:
                enabled = session.get(DevicePin, 1) is not None
        except (SQLAlchemyError, OSError):
            return enabled
        self._pin_cache = (now, enabled)
        return enabled

    def set_pin(self, pin: str) -> None:
        digits = set(pin)
        sequential = pin in "0123456789" or pin in "9876543210"
        if not PIN.fullmatch(pin) or len(digits) < 2 or sequential:
            raise AuthError("WEAK_PIN")
        with self.db.session() as session:
            row = session.get(DevicePin, 1)
            if row is None:
                session.add(DevicePin(id=1, pin_hash=self.hasher.hash(pin), updated_at=self.clock()))
            else:
                row.pin_hash, row.failed_attempts, row.locked_until = self.hasher.hash(pin), 0, None
                row.updated_at = self.clock()
            session.execute(update(UserSession).where(UserSession.user_id.is_(None)).values(revoked=True))
        self._pin_cache = (float("-inf"), True)

    def clear_pin(self) -> None:
        with self.db.session() as session:
            session.execute(DevicePin.__table__.delete())
            session.execute(update(UserSession).where(UserSession.user_id.is_(None)).values(revoked=True))
        self._pin_cache = (float("-inf"), False)

    def unlock(self, pin: str) -> Login:
        """Check the PIN and open a device session. Throttled like a password: the PIN has few possibilities."""
        self._admit_attempt()
        now = self.clock()
        with self.db.session() as session:
            row = session.get(DevicePin, 1)
            if row is None:
                raise AuthError("NOT_AVAILABLE")
            if row.locked_until and row.locked_until > now:
                raise AuthError("ACCOUNT_LOCKED", retry_after_s=max(1, int((row.locked_until - now).total_seconds())))
            if len(pin) > 16 or not self._verify(row.pin_hash, pin):
                row.failed_attempts = (row.failed_attempts or 0) + 1
                if row.failed_attempts >= self.settings.login_max_attempts:
                    row.locked_until = now + timedelta(minutes=self.settings.login_lockout_minutes)
                    row.failed_attempts = 0
                session.commit()
                raise AuthError("INVALID_CREDENTIALS")
            row.failed_attempts, row.locked_until = 0, None
        token = self._open_session(user_id=None)
        return Login(LOCAL_PRINCIPAL, token, self.csrf_for(token))

    def resolve_device(self, token: str | None) -> Principal | None:
        if not token or len(token) > 128:
            return None
        now = self.clock()
        with self.db.session() as session:
            row = session.get(UserSession, _digest(token))
            if row is None or row.revoked or row.user_id is not None:
                return None
            idle = timedelta(minutes=self.settings.device_lock_idle_minutes)
            if row.expires_at <= now or now - row.last_seen_at > idle:
                row.revoked = True
                return None
            if now - row.last_seen_at > _TOUCH_INTERVAL:
                row.last_seen_at = now
            return LOCAL_PRINCIPAL
