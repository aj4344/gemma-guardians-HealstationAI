# Phase 6 — Release hardening

> **Release 1.0 is not ready and `v1.0.0` is not tagged.** The code of every PRD work item is in; what remains is people
> (clinicians, counsel, a security reviewer), machines (the reference hardware, a Windows PC, two tablets, a real model)
> and a first green run on GitHub. [release-checklist.md](../release-checklist.md) lists each, with its state.

## Shipped

| Item | What |
|---|---|
| OPS-01 | **Container image and compose files.** Three stages (front end; Python packages installed from `requirements.lock` with hashes; a slim runtime with Tesseract eng/hin/mar, espeak-ng and tini). Runs as uid 10001 on a read-only root with no capabilities, an in-memory `/tmp` and the key from a mounted secret. `docker-compose.yml` runs the app beside Ollama (loopback only); `docker-compose.hub.yml` adds Caddy and hub mode. Guide: [docker.md](../docker.md) |
| OPS-02 | **Native installers** `scripts/install_linux.sh` (systemd service under its own confined account, key kept in `/etc` and not beside the data, `--dry-run`) and `scripts/install_windows.ps1` (key in Credential Manager, a task at sign-in). Neither runs downloaded code, weakens TLS or takes a secret on a command line. `check_offline_ready.py` now checks Python, configuration, key (and that it matches the data), disk space, speech and AI model, emergency rules, OCR languages, **a decoder per common DICOM transfer syntax** and the built web app. Guide: [install.md](../install.md) |
| OPS-03 (fix) | **The lockfiles installed on no ordinary Linux host.** See "Defects" |
| OPS-04 (part) | CI gained `bandit` (medium and above fail), a CycloneDX **SBOM** artifact and a **container job** (build, start read-only, health, OCR languages, espeak, tini, both compose files valid). `semgrep` and `mypy` are **not** in CI (SN-3) |
| OPS-05 | **`GET /api/v2/metrics`**: queue, job durations, refused uploads, model and disk state in Prometheus text. Every label comes from a closed vocabulary, there is no per-case, per-user or per-urgency series, and readers are administrators or a scraper on the same machine ([operations.md](../operations.md)) |
| OPS-06 | **Encrypted backups and the restore drill.** One sealed file a night to an external drive; `backup`, `restore` (into a new, empty folder only), `verify-backup`; the key can be sealed under a passphrase (`export-key`, now also to standard output) and restored with `import-key`; `generate-key` |
| PRIV-01 (hardening) | **A key that does not belong to the data is refused at start-up** (`key-check` fingerprint; a legacy folder is accepted only if the key opens one of its cases) |
| RES-05 (fix) | An upload no longer fails because another visit was erased during the storage count |
| QA-07 | [INTENDED_USE.md](../INTENDED_USE.md): intended purpose, what it is not, limitations and the open regulatory questions. **A draft. Nobody has signed it and no regulatory assessment has been done** |
| Appendix F | [release-checklist.md](../release-checklist.md) with where each item stands |

### Defects found by this phase, and fixed

* **`pip install --require-hashes -r requirements.lock` failed on ordinary Linux** (`InvalidVersion: '6.8.0-1017-azure'`).
  `uv` copied 125 macOS-only `platform_release >= '20.0'` markers into the lock; pip 24.1–25.3 evaluates them on every
  platform and a Linux kernel string is not a PEP 440 version. Reproduced with pip 24.3.1, 25.0.1 and 25.3 (24.0 and 26.0
  were fine). It would have failed CI, WSL and every Docker build. `lock_deps.sh` now drops the kernel condition (the
  `sys_platform == 'darwin'` part stays) and a test guards both locks. It was found only by building the image.
* **The container healthcheck had port 8001 hard-coded**, so a changed `API_PORT` made a working container look unhealthy.
* **A server started with a *different* key on existing data** and came up healthy: new cases would have been sealed
  under the new key and the audit chain could never verify again (see PRIV-01 above).
* **An unreadable key file was a bare traceback** (a container user that does not own the secret file); it now says what
  to do, and [docker.md](../docker.md) explains the file's owner.
* **A load test caught a real race**: erasing a visit while an upload counted storage gave the upload a **500**
  (`FileNotFoundError` from the folder listing). One response in about 1,500; the regression test fails on the old code.
* `tests/test_backup.py` had been **silently left out of git** by the ignore rule `*_backup.*`; renamed
  `tests/test_backups.py`. `.gitignore` now also keeps `secrets/`, `*.key`, key exports and `*.hsbak` out.

## Measurements (build container, **not** the reference hardware)

* Backend: **1569 tests** pass on Python 3.13 (5 min 44 s) **and on Python 3.10** (5 min 36 s) (Phase 5: 1384);
  `ruff check` and `ruff format --check` clean.
* Front end: unchanged this phase (no source change); Phase 5's lint, unit, bundle and Playwright results stand.
* **Mutation checks** (a change that must make a test fail, and does): metrics 11 of 11; backups, key export, CLI and
  configuration checks 25 of 25. The readiness checks, the key check and the installer tests were *not* mutation-tested;
  the key-check and storage-race tests were shown to fail on the code they replace.
* **Container, in a sandbox:** the front-end and package stages built from the lock; the runtime stage (without the apt
  layer) ran as uid 10001 on a read-only root, no capabilities, tmpfs `/tmp`; 10 migrations; `/health/live` and `/ready`
  answered; the web app was served; metrics were read from inside; **the healthcheck turned `healthy`** (also on a
  non-default port); a HIGH case went through with its text found **neither in `/data` nor in the logs**; a missing key
  and a wrong key stopped the start. Both compose files pass `docker compose config`.
* **Linux installer, in a sandbox, as root** (`--skip-apt --skip-models --no-service`): the account, folder modes, key (0400,
  owner `healstation`), settings file, virtual environment from the lock and the readiness check as the service account
  all worked (it reported the missing speech model as FAIL and Ollama as WARN, as intended); the installed app then ran as
  that account from a root-owned program directory, answered health and wrote only inside its state folder.
* **Bandit**: 0 medium or high, 12 low, each reviewed (SN-3). **SBOM**: 264 components, CycloneDX 1.6.

## Exit criteria

| Criterion | Status |
|---|---|
| Container install works offline after first model pull | **Partly.** Image stages and run verified (above); the apt layer, Ollama in a container, the model pull and the hub profile were **not** |
| Native installers tested on Windows and Linux | **Linux: partly** (above). **Windows: not run at all** (no PowerShell here); only tests that read the script |
| External security review, no open high/critical | **Not done** |
| QA-07 intended use and regulatory note signed; consent text approved by counsel | **Not done.** Drafts only |
| QA-03 gate passes | **Not evaluable** (unchanged from Phase 5; a release blocker) |
| CI green | **Not shown on GitHub.** CI runs only on a pull request or a push to `main`; this branch has neither, so no job — including the new bandit, SBOM and container jobs — has run there. The lock fix above means the *old* CI would have failed at its first install step |
| Release checklist complete, `v1.0.0` tagged | **No.** Rows 2, 4, 6, 7, 8, 9 and 10 are open |

## Open items (need people, hardware or a decision)

Everything in the Phase 4 and Phase 5 notes still stands. New or changed in this phase:

* **Do the real thing once on the target machines**: a clean Ubuntu 22.04/24.04 (apt, Ollama, systemd, reboot), a Windows
  10/11 PC (the PowerShell script is untested; expect small fixes) and two tablets over TLS. Then build the Docker image on
  a machine with internet and run `docker compose exec api python check_offline_ready.py`.
* **Pin `OLLAMA_IMAGE`** to a tested tag or digest (default `latest`).
* **`semgrep` and `mypy`** are not in CI; `mypy` reports about 140 findings in `api`, `ingest` and `fusion` that nobody has triaged.
* **A backup keeps an erased case's key until the backup expires** (`BACKUP_KEEP_DAYS`, default 14): the erased case is
  unreadable in the live store but readable from an older backup with the key. How to tell patients is for counsel
  ([operations.md](../operations.md)). A **forgotten key passphrase is as final as a lost key**.
* In containers, **metrics must be read with `docker compose exec`** (a request from the Docker bridge is not loopback).
* The Windows task runs only while that Windows account is signed in; its log file grows without limit.
* Hub mode on a native Linux install still needs Caddy installed and configured by hand ([mode-b.md](../mode-b.md)).
* Key rotation (a new key for existing data) is not built; changing the key means a new data folder.
* No user guide in Hindi or Marathi; all clinical content is unreviewed (checklist row 7).
