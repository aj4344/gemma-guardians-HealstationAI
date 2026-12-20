# Operating HealStation AI

How to see what a running installation is doing without ever seeing a patient. Backups are described below; the container and
the installers follow (PRD §6.12).

## Logs (INV-4, PRIV-04)

`LOG_FORMAT=json` writes one JSON object per line to standard error, for a log shipper; `text` (default) is for a
person at a terminal. Either way every record is redacted when it is *created*, so no handler can see a patient's
words (`healstation/security/logs.py`). A record carries the time, level, logger, the request id (`req-…` for
requests, `job-…` for background jobs), a short message and only these named fields: `event`, `kind`, `purpose`,
`stage`, `status`, `reason_code`, `error_type`, `job_type`, `attempts`, `size_bytes`, `duration_ms`, `queue_depth`,
`kek_source`, `mode`, `method`, `route`, `status_code` and a few counters. A field must be a short token or a number;
free text is dropped. A finished job logs its type, outcome, reason code and `duration_ms`; a refused upload logs its
kind and reason code.

The reverse proxy keeps **no access log** and the API's own access log has its query string removed: URLs carry case
and job identifiers.

## Metrics (OPS-05)

`GET /api/v2/metrics` — Prometheus text format, no client library needed to read it.

| Series | Kind | Labels | Use |
|---|---|---|---|
| `healstation_ready` | gauge | `status` = `ok`, `degraded`, `unavailable` (one is 1) | Alert when not `ok` |
| `healstation_model_state` | gauge | `state` = `ready`, `offline`, `model_missing`, `disabled` | The AI model is up; the safety rules answer regardless |
| `healstation_queue_depth`, `healstation_queue_limit` | gauge | — | Back-pressure (RES-03); alert when depth stays near the limit |
| `healstation_queue_full_total` | counter | `job_type` | Work refused with HTTP 429 |
| `healstation_jobs_finished_total` | counter | `job_type`, `status` = `SUCCEEDED`, `FAILED`, `TIMED_OUT`, `CANCELLED` | Failure and timeout rates |
| `healstation_job_duration_seconds` | histogram | `job_type` | How long reports, scans, recordings and assessments take on this machine |
| `healstation_fast_path_seconds` | histogram | — | The emergency rules' own time (PRD RES-01: p95 under 0.3 s) |
| `healstation_upload_rejections_total` | counter | `kind` = `audio`, `image`, `pdf`, `dicom`, `other`; `reason_code` | Which refusals users hit (`UNSUPPORTED_TYPE`, `FILE_TOO_LARGE`, `STORAGE_FULL`, …) |
| `healstation_http_requests_total` | counter | `method`, `status_class` | Error rates; **no path** |
| `healstation_storage_remaining_bytes`, `healstation_disk_free_bytes` | gauge | — | Quota and disk (RES-05); alert before `STORAGE_FULL` |
| `healstation_process_resident_memory_bytes` | gauge | — | The API process against its 1.5 GB budget (Linux only) |
| `healstation_uptime_seconds`, `healstation_build_info{version}` | gauge | `version` | What is running, since when |

**No label can be free text.** Every label of every series has a closed list of values in
`healstation/observability/metrics.py`; a value outside the list is counted under `other`. There are no case, user,
job or file identifiers and no paths in any series. `tests/test_metrics.py` runs a sentinel sentence through
assessment, uploads and an unknown URL and checks that none of it, and none of the identifiers, appears.

**What is deliberately not measured:** the urgency of assessments, and anything per case or per user. An administrator
may read these metrics but, by design (IAM-03), may not read clinical content, and a "HIGH assessments" counter
scraped every few seconds in a one-worker clinic would say when a patient was an emergency.

### Who may read them

* **Single device (Mode A):** anyone at the device, like the rest of the API.
* **Hub (Mode B):** an administrator's session, or a connection made directly on the machine. A scraper on the hub
  itself therefore needs no account: point it at the API's own address (`http://127.0.0.1:8001/api/v2/metrics`), **not**
  at the proxy. The reverse proxy adds `X-Forwarded-*` to everything it passes on, which is how a tablet's request
  through it is told apart from a local one; through the proxy only an administrator gets in. To scrape from another
  machine, run the scraper's agent on the hub, or sign in as an administrator.

Example Prometheus job on the hub itself:

```yaml
scrape_configs:
  - job_name: healstation
    metrics_path: /api/v2/metrics
    static_configs:
      - targets: ["127.0.0.1:8001"]
```

Starting points for alerts: `healstation_ready{status!="ok"} == 1` for 5 minutes; `rate(healstation_jobs_finished_total{status=~"FAILED|TIMED_OUT"}[15m]) > 0`;
`healstation_disk_free_bytes < 5e9`; `healstation_process_resident_memory_bytes > 1.5e9`;
`histogram_quantile(0.95, rate(healstation_fast_path_seconds_bucket[5m])) > 0.3`.

## Backups and the restore drill (OPS-06)

A backup is **one file**, `healstation-backup-<UTC time>.hsbak`: a consistent snapshot of the database and every
encrypted blob, sealed end to end (AES-256-GCM, the same format the case store uses). It carries no key and no
plaintext: the archive key is derived from this installation's key-encryption key (KEK), so a backup can be read
exactly when the case store can, and by nobody else. (`tests/test_backups.py` greps a real archive for the case
id, a symptom sentence, the SQLite header, an image header and the key itself.)

**Two things to keep apart, on purpose:**

1. the **backup** — on an external drive, one file per night;
2. the **key** — a passphrase-sealed copy, kept somewhere else (a locked cupboard, a second site).

Backups without the key cannot be restored on another machine; the key without backups protects nothing. Do both
before the clinic sees patients.

### Set it up (hub)

```bash
# 1. Seal a copy of the key under a passphrase. Print or save the output file; write the fingerprint on it.
python -m healstation.cli export-key --out kek-export.json
# 2. Point the server at an external drive and restart it. Nothing else to schedule: it backs up itself.
BACKUP_DIR=/mnt/backup-drive/healstation      # never inside DATA_DIR (the server refuses to start)
BACKUP_HOUR=2                                  # local time; the first maintenance pass after 02:00 makes the backup
BACKUP_KEEP_DAYS=14                            # older backups are deleted; the newest is never deleted
```

A backup runs once per local day in its own thread and never holds up triage. A failure is logged (reason code
only), counted (`healstation_backups_total{outcome="failed"}`), audited (`backup.create`, outcome `failed`) and the
`healstation_last_backup_timestamp_seconds` gauge stops advancing: alert when it is older than about 26 hours.
`python -m healstation.cli backup --to DIR` makes one now, while the server keeps running. The setup check
(`python -m healstation.cli check-config`) refuses a `BACKUP_DIR` that is inside `DATA_DIR` and warns when it is on the
same drive, when a hub has none, and when backups are kept longer than the cases themselves.

### The restore drill — do it once a quarter, and after any change to the backup drive

```bash
python -m healstation.cli verify-backup /mnt/backup-drive/healstation/healstation-backup-20260610T203000Z.hsbak
```

unpacks the newest backup into a scratch directory, decrypts and checks everything, runs SQLite's own consistency
check and deletes the scratch copy. It proves the backup is complete and that the key opens it. To bring a clinic back
on **another machine**:

```bash
python -m healstation.cli import-key --from kek-export.json         # writes KEK_FILE (never over an existing key)
python -m healstation.cli restore --from <backup file> --to /var/lib/healstation
DATA_DIR=/var/lib/healstation python api.py                          # same settings as before, new data directory
```

Restore only ever writes into a **directory that does not exist or is empty**, and only after the whole archive has
been decrypted and checked: a wrong key, a damaged file or a hostile archive leaves nothing behind, and a live store
cannot be overwritten by mistake. The server's start-up sweep applies the retention rules to what was restored, so
expired cases disappear at once. User accounts, sessions' lockouts and the audit chain come back with the database
(the audit chain verifies, because its signing key derives from the same KEK).

### What a backup does to erasure (read this before promising patients anything)

Erasing a case destroys its key in the live store, after which nothing can read it — even from a copy of the disk.
**A backup made before the erase still holds that key**, so the case could be restored from that backup. The
mitigations are bounded retention and a plain statement, not a trick:

* `BACKUP_KEEP_DAYS` (default 14) bounds how long an erased case survives in backups; keep it **no longer than
  `CASE_RETENTION_DAYS`** (the setup check warns otherwise).
* A restore applies retention immediately.
* The patient notice and the data-principal procedure (PRIV-05, PRIV-06) must say that erasure is complete in the
  live system at once and in backups after at most `BACKUP_KEEP_DAYS`. This wording needs counsel (PRD D7).
* Backup drives are as sensitive as the clinic computer: encrypted, but treat a lost one as an incident.

### The key export

`export-key` seals the KEK with scrypt + AES-256-GCM under a passphrase of at least 12 characters and records a
one-way **fingerprint** of the key, so whoever restores can check they hold the right one. The passphrase is stored
nowhere: a forgotten passphrase is as final as a lost key. `import-key` verifies the fingerprint, refuses to replace
an existing key file, and a hostile export file cannot make the machine allocate more memory than the format needs.

`export-key --out -` writes the sealed document to standard output (and the fingerprint note to standard error), which is
how it is used from a container; `generate-key --out FILE` makes a new key file and never replaces an existing one.

### Starting with the wrong key

The data folder keeps `key-check`, a one-way fingerprint of the key it was created with. Start the server (or run any
`healstation.cli` command that opens the store) with a different key and it stops with
*"The key-encryption key … is not the one this data was created with"*, before anything is written. The usual causes:
a regenerated `secrets/kek.key`, a volume from another machine, a keyring entry from another account.

* **Right key exists:** put it back, or `import-key` from the sealed export, and start again. Nothing was changed.
* **No key anywhere:** the cases, their files and the audit chain cannot be read, by design. Move the old data folder
  aside (keep it: the key may turn up) and start with a new, empty `DATA_DIR`.
* A folder from before this check existed has no `key-check`; it is accepted only if the key opens one of its cases,
  and the file is then written. Deleting `key-check` therefore does not let a wrong key in once there is any case.
