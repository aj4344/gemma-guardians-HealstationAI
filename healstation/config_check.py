"""Refuse to start on a configuration that would be unsafe or cannot work (OPS-07, IAM-06).

Every rule here is something an operator can get wrong by editing the environment. A problem stops the
server with a message saying what is wrong and how to fix it; a warning is logged and the server starts.
``python -m healstation.cli check-config`` runs the same checks without starting anything.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Callable

from healstation.settings import Settings

MB = 1024 * 1024
MIN_STORAGE_QUOTA_BYTES = 1024 * MB  # a 300 MB scan must fit with room to spare


class ConfigError(RuntimeError):
    """The configuration cannot be used; the message lists every problem."""


def is_loopback(host: str) -> bool:
    host = host.strip().lower().strip("[]")
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False  # a name other than localhost, or an empty value: reachable from elsewhere


def problems(settings: Settings, *, has_admin: Callable[[], bool] | None = None) -> list[str]:
    found: list[str] = []

    if not is_loopback(settings.api_host) and not (settings.behind_tls_proxy or settings.allow_insecure_lan):
        found.append(
            f"API_HOST={settings.api_host!r} would serve patient data over plain HTTP on the network. Keep API_HOST "
            "on 127.0.0.1 and put the TLS proxy in front of it (docs/mode-b.md), or set BEHIND_TLS_PROXY=true if the "
            "API can only be reached through that proxy. ALLOW_INSECURE_LAN=true is for development only."
        )
    if "*" in settings.cors_allow_origins:
        found.append(
            "CORS_ALLOW_ORIGINS contains '*': any website the health worker opens could then read patient data from "
            "this server. List the exact origins of the web app instead."
        )
    if settings.enable_malware_scan and not settings.clamd_socket and not is_loopback(settings.clamd_host):
        found.append(
            f"CLAMD_HOST={settings.clamd_host!r} is not on this machine: uploads would be sent to another computer to be "
            "scanned. Run clamd here and use 127.0.0.1, or its Unix socket (CLAMD_SOCKET)."
        )
    if settings.storage_quota_bytes < MIN_STORAGE_QUOTA_BYTES:
        found.append("CASE_STORAGE_QUOTA_GB is below 1: a CT study would not fit. Use at least 1 (the default is 5).")
    if settings.min_free_disk_bytes < 0:
        found.append("MIN_FREE_DISK_GB cannot be negative.")
    if settings.case_retention_days < 1:
        found.append("CASE_RETENTION_DAYS must be at least 1 day.")
    for name, size in settings.pools.items():
        if size < 1:
            found.append(f"POOL_{name.upper()} must be at least 1: no worker would ever run those jobs.")
    if settings.max_queue_depth < 1:
        found.append("MAX_QUEUE_DEPTH must be at least 1.")

    if settings.is_hub:
        if settings.password_min_length < 8:
            found.append("PASSWORD_MIN_LENGTH must be at least 8 on a hub.")
        if min(settings.login_max_attempts, settings.login_lockout_minutes, settings.login_rate_per_minute) < 1:
            found.append("LOGIN_MAX_ATTEMPTS, LOGIN_LOCKOUT_MINUTES and LOGIN_RATE_PER_MINUTE must each be at least 1.")
        if settings.session_idle_minutes < 1 or settings.session_absolute_hours < 1:
            found.append("SESSION_IDLE_MINUTES and SESSION_ABSOLUTE_HOURS must each be at least 1.")
        elif settings.session_idle_minutes > settings.session_absolute_hours * 60:
            found.append(
                "SESSION_IDLE_MINUTES is longer than SESSION_ABSOLUTE_HOURS: the idle limit could never apply."
            )
        if has_admin is not None and not has_admin():
            found.append(
                "No administrator account exists, so nobody could sign in. Create the first one on this machine: "
                "python -m healstation.cli create-admin --username <name>"
            )
    if settings.facilities_file.strip():
        found.extend(_facility_list_problems(settings.facilities_file))
    return found


def _facility_list_problems(path: str) -> list[str]:
    from healstation.facilities import FacilityDataError, load

    try:
        load(path)
    except FacilityDataError as exc:
        return [f"FACILITIES_FILE cannot be used: {exc}"]
    return []


def warnings(settings: Settings) -> list[str]:
    found: list[str] = []
    if settings.allow_insecure_lan:
        found.append("ALLOW_INSECURE_LAN is on: development only. Never run a clinic like this.")
    if settings.malware_scan_fail_open and settings.enable_malware_scan:
        found.append("MALWARE_SCAN_FAIL_OPEN is on: when the scanner is down, uploads are accepted without a scan.")
    if settings.is_hub and not settings.enable_malware_scan:
        found.append("ENABLE_MALWARE_SCAN is off: a hub takes uploads from many people; install ClamAV and turn it on.")
    if settings.enable_imaging_assist:
        found.append(
            "ENABLE_IMAGING_ASSIST is on: the AI's reading of scans is not validated (QA-05); never rely on it."
        )
    if not settings.facilities_file.strip():
        found.append(
            "FACILITIES_FILE is not set: patients are routed with the prototype facility list, which nobody has "
            "checked. Import a registry extract (scripts/import_facilities.py) before field use."
        )
    if settings.is_hub and settings.kek_auto_create:
        found.append(
            "KEK_AUTO_CREATE is on for a hub: a missing key creates a new one, and the existing data could not be "
            "read. Provide the key through HEALSTATION_KEK, KEK_FILE or the OS keyring and turn this off."
        )
    return found


def require_valid(settings: Settings, *, has_admin: Callable[[], bool] | None = None) -> None:
    found = problems(settings, has_admin=has_admin)
    if found:
        raise ConfigError("Configuration problems, the server was not started:\n- " + "\n- ".join(found))
