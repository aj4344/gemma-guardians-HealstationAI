# Installing HealStation AI on a clinic computer (OPS-02)

Two ways to run it without the internet: in containers ([docker.md](docker.md)), or natively with the installers
described here. Both end with the same check, `check_offline_ready.py`.

| | Linux (Ubuntu 22.04 / 24.04, Debian) | Windows 10 / 11 |
|---|---|---|
| Script | `scripts/install_linux.sh` | `scripts/install_windows.ps1` |
| Runs as | a system account `healstation`, a systemd service | the signed-in user, a scheduled task at sign-in |
| Encryption key | `/etc/healstation/kek.key`, owner `healstation`, mode 0400 | Windows Credential Manager (this Windows account) |
| Patient data | `/var/lib/healstation/data` (0700) | `C:\ProgramData\HealStation\data` (owner, SYSTEM, Administrators only) |
| Tested | dry run in the test suite, and run for real in a sandbox (see below) | **not run** — written for PowerShell 5.1/7, read by tests only |

**What you do yourself, on purpose:** install Python 3.10–3.13, install Ollama from <https://ollama.com/download>, and on
Windows install Tesseract. The scripts never pipe a downloaded installer into a shell, never turn off certificate
checks, install Python packages only from `requirements.lock` (every file is checked against its hash), and never take
a PIN or password on a command line.

## Linux

```bash
git clone https://github.com/aj4344/gemma-guardians-HealstationAI && cd gemma-guardians-HealstationAI
bash scripts/install_linux.sh --dry-run          # read what it will do; nothing is changed, no root needed
sudo bash scripts/install_linux.sh               # then do it; asks for a 4–8 digit PIN for this device
```

It installs the OCR packages (English, Hindi, Marathi) and `espeak-ng`, copies the program to `/opt/healstation`,
builds a virtual environment from the lock, creates the `healstation` account and the key, downloads the speech model
(and pulls the AI model if Ollama is installed), registers `healstation.service` and runs the readiness check.

| Option | |
|---|---|
| `--mode hub` | accounts and roles for a clinic hub; the server still listens on `127.0.0.1` and needs the TLS proxy of [mode-b.md](mode-b.md). Create the administrator when asked (or later with `healstation.cli create-admin`). |
| `--skip-models` | no internet now: download the models later (the script prints the two commands) |
| `--skip-apt` | you installed the system packages yourself |
| `--no-service` | install only; start it by hand |
| `--prefix`, `--state-dir`, `--config-dir`, `--user`, `--model` | other locations, account or model |

The service is confined: no new privileges, no capabilities, private `/tmp`, a read-only system, and write access only to
`/var/lib/healstation`. A backup drive ([operations.md](operations.md)) must be added to `ReadWritePaths=` in
`/etc/systemd/system/healstation.service` (`sudo systemctl edit healstation`). Re-running the script keeps your key and
settings and updates the program files.

```bash
journalctl -u healstation -f                      # logs (no patient details)
sudo systemctl restart healstation
sudo -u healstation env KEK_FILE=/etc/healstation/kek.key PYTHONPATH=/opt/healstation \
    /opt/healstation/.venv/bin/python -m healstation.cli export-key --out - > kek-export.json
```

## Windows

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1 -DryRun     # read it first
powershell -ExecutionPolicy Bypass -File scripts\install_windows.ps1
```

Install **Python** (with the `py` launcher) and, for scanned reports, **Tesseract** with Hindi and Marathi
(`winget install UB-Mannheim.TesseractOCR`, then tick the languages) beforehand. Without Tesseract everything works
except scanned pages and report photos. The program goes to `C:\HealStation`, settings to `C:\HealStation\.env`
(no secrets in it), logs to `C:\ProgramData\HealStation\logs\healstation.log`. Because it starts when you sign in, it
runs only while that Windows account is signed in; use a dedicated clinic account.

Seal a copy of the key: `cd C:\HealStation; .venv\Scripts\python.exe -m healstation.cli export-key --out kek-export.json`.

## After installing

1. **`python check_offline_ready.py`** (the installers run it). `[FAIL]` means the product cannot do its job; `[WARN]`
   names one feature that is missing (for example Hindi OCR, or the AI model — the emergency rules still work).
   It checks: Python version, the configuration, the key, free disk space, the speech model offline, the AI model,
   the emergency rules, OCR languages, CT/X-ray decoders for each common transfer syntax, and the built web app.
2. **Pull the network cable** and run it again, then triage one test case from the browser.
3. **Seal and store a copy of the key** somewhere other than this computer. Without the key the data cannot be read,
   and a *different* key is refused at start-up ([operations.md](operations.md#starting-with-the-wrong-key)).
4. Set up **backups** to an external drive ([operations.md](operations.md)) and do the restore drill once.
5. Read [the release checklist](release-checklist.md) if this device will see real patients.

## Updating and removing

*Update:* `git pull`, then run the installer again. Data, key, PIN and settings are kept; the database is migrated when
the new version starts. Take a backup first.

*Remove:* stop the service (`sudo systemctl disable --now healstation` / remove the scheduled task) and delete the
program folder. **Patient data and the key are never removed by the scripts.** To erase a device, delete the data
folder and the key together (the data is unreadable without the key), and wipe the disk if it leaves your control.

## What was and was not tested

* Tested by `tests/test_installers.py` and `tests/test_readiness.py`: the Linux script's syntax, its dry-run output (step
  order, settings, key location, service confinement, hub differences, options), that neither script runs downloaded code
  or passes secrets on a command line, and every readiness check including its failure paths.
* The Linux script was also run for real, as root, in a sandbox without the apt mirrors, the model downloads and systemd
  (`--skip-apt --skip-models --no-service`): see the release note for what it proved.
* **Not tested:** `install_windows.ps1` was never run (no PowerShell was available): expect to fix small things on the first
  Windows machine; `apt-get` and `systemctl` steps; the model downloads; Ollama; a second boot with the service enabled.
