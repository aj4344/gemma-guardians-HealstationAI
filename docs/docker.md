# Running HealStation AI in containers (OPS-01)

One image holds the API, the web app, Tesseract (English, Hindi, Marathi) and espeak-ng; Ollama runs beside it as
a second container. After the **one-time online steps** below, the stack works with the network cable pulled.

```
        host loopback only                     internal network only
   http://127.0.0.1:8001  ──►  api  ──►  ollama:11434      (api: read-only root, no capabilities, user 10001)
                                │
                  /data (encrypted cases)   /models (speech model)   /run/secrets/healstation_kek
```

## First start

You need Docker Engine 25+ with Compose 2.24+.

```bash
# 1. The key-encryption key. It lives in a secret file, never in the data volume and never in .env.
umask 077 && mkdir -p secrets
head -c 32 /dev/urandom | base64 > secrets/kek.key          # or: python -m healstation.cli generate-key --out secrets/kek.key
sudo chown 10001:10001 secrets/kek.key && sudo chmod 0400 secrets/kek.key    # see "The key file's owner" below

# 2. Build and start.
docker compose up -d --build

# 3. Seal a copy of the key under a passphrase and keep it somewhere else (a safe, not this machine).
printf '%s\n' "choose a long passphrase" | docker compose run --rm --no-deps -T api \
    python -m healstation.cli export-key --out - --passphrase-stdin > kek-export.json

# 4. Once, with internet: the AI model and the speech model.
docker compose exec ollama ollama pull gemma4:e2b
docker compose run --rm -e LOCAL_STT_LOCAL_FILES_ONLY=false api python download_stt_model.py

# 5. Check it.
docker compose exec api python check_offline_ready.py
```

Open <http://127.0.0.1:8001>. From now on `docker compose up -d` is all that is needed, online or not.

*Windows (PowerShell), step 1:*

```powershell
New-Item -ItemType Directory -Force secrets | Out-Null
$b = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
[Convert]::ToBase64String($b) | Set-Content -NoNewline secrets\kek.key
```

**The key file's owner.** Compose mounts `secrets/kek.key` into the container as the file itself, so the container
user (10001) must be able to read it. A file only your own account can read makes the server stop at start-up with
"KEK_FILE exists but cannot be read". On Linux, giving the file to uid 10001 with mode `0400` (as above) keeps it
unreadable to everyone else on the host. Docker Desktop (Windows, macOS) shares files with the virtual machine and does
not need the `chown`.

**A different key is refused.** The data folder remembers a one-way fingerprint of its key (`key-check`). Start with
another key and the server stops with "not the one this data was created with" instead of quietly sealing new
cases under it. Restore the original key (`import-key` from the sealed export), or use a new, empty data volume to start
over; the old patient data cannot be read without its key.

## What is and is not protected

| | |
|---|---|
| Network | The app is published on `127.0.0.1` only; Ollama is not published. Nothing on the clinic network can reach either. |
| Container | Non-root user (10001), read-only root filesystem, all capabilities dropped, `no-new-privileges`, a 2 GB memory limit, 512 processes. The only writable places are `/data`, `/models`, `/backups` and an in-memory, owner-only `/tmp`. |
| Image | Python packages come from `requirements.lock` with hashes (`--require-hashes`). The build context excludes `.env`, `secrets`, `data`, `*.key` and backups (`.dockerignore`), so nothing patient-related or secret is baked into an image. |
| Data | Cases are encrypted by the application (AES-256-GCM) before they reach the volume; the volume holds no key. Anyone who can read the Docker host's volumes can read *metadata* (user names, timestamps) but not clinical content without `secrets/kek.key`. |
| Not covered | The Docker host itself: disk encryption, who has `docker` access (root-equivalent) and physical security are the clinic's. `secrets/kek.key` is as sensitive as the data it opens. |

## Logs, health and metrics

* Logs are JSON on standard error (`docker compose logs api`), redacted at the source ([operations.md](operations.md)).
* `HEALTHCHECK` calls `/api/v2/health/live` on `API_PORT`; `docker compose ps` shows `healthy`. `GET /api/v2/health/ready` says whether
  the model, queue and disk are fine.
* **Metrics in a container:** the request comes from the Docker bridge, not from loopback, so the "local scraper"
  exception does not apply. Read them from inside the container, where the connection *is* loopback:

  ```bash
  docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8001/api/v2/metrics').read().decode())"
  ```

## A clinic hub (Mode B)

```bash
docker compose -f docker-compose.yml -f docker-compose.hub.yml up -d --build
docker compose exec api python -m healstation.cli create-admin --username phc.admin
```

adds Caddy on port 443 with its own certificate authority ([mode-b.md](mode-b.md) explains enrolling tablets) and
switches the app to hub mode (accounts, roles, audit). Set `HEALSTATION_HOSTNAME` in `.env` to the name tablets type.
Caddy is given the fixed address `172.29.77.10` and is the only address the API believes `X-Forwarded-*` from.

**Backups.** Plug in the external drive, then in `.env`:

```
HEALSTATION_BACKUP_HOST_DIR=/mnt/backup-drive/healstation
BACKUP_DIR_IN_CONTAINER=/backups
```

and `docker compose up -d`. The nightly backup, the restore drill and the key export are described in
[operations.md](operations.md); inside Docker, run the CLI with `docker compose exec api python -m healstation.cli ...`.

## Updating

```bash
git pull && docker compose build --pull && docker compose up -d
```

Data and the model stay in their volumes; the database is migrated when the new version starts. Take a backup first.
`docker compose down` keeps the volumes; `docker compose down -v` **deletes every case and the downloaded models**.

## What was and was not tested

Checked by `tests/test_container_files.py` (the files), by `docker compose config` on both compose files, and by
building and running the image in a sandbox:

* **Done:** the front end builds in the image; every Python package installs from `requirements.lock` with
  `--require-hashes`; the server runs as uid 10001 on a read-only root with all capabilities dropped and an in-memory
  `/tmp`; the key comes from a mounted file; all migrations run; `/api/v2/health/live` and `/ready` answer; the
  `HEALTHCHECK` turns `healthy` (also on a non-default `API_PORT`); metrics are readable from inside; a case went
  through without its text reaching the data folder or the logs; a missing key and a wrong key stop the start.
* **Not done:** the `apt-get` layer (Tesseract with Hindi and Marathi, espeak-ng, tini) could not run, because the
  sandbox cannot reach the Debian package mirrors. So OCR, spoken replies from the server and the `tini` entry point
  are untested *in the image*. Build it on the target machine, then run `docker compose exec api python check_offline_ready.py`
  and record the result in the release checklist ([release-checklist.md](release-checklist.md)).
* **Not done:** Ollama in a container (no model could be pulled), the hub profile with Caddy, and a tablet reaching it.
* `OLLAMA_IMAGE` defaults to `ollama/ollama:latest`: pin a tested tag or digest before field use.
* CPU-only. GPU passthrough is not configured.
* On first start the speech model download needs internet; so does pulling the AI model.
