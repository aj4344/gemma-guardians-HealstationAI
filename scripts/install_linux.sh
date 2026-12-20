#!/usr/bin/env bash
# HealStation AI - install on Ubuntu / Debian as a systemd service (OPS-02, single device or clinic hub).
#
#   sudo bash scripts/install_linux.sh                  # interactive: asks for the PIN (single) or admin (hub)
#   bash scripts/install_linux.sh --dry-run             # print every step, change nothing (no root needed)
#
# Options
#   --mode single|hub     single (default): one device, optional PIN. hub: accounts + roles; needs the TLS proxy
#                         in docs/mode-b.md in front of it.
#   --prefix DIR          where the program is installed          (default /opt/healstation)
#   --state-dir DIR       patient data and models live here       (default /var/lib/healstation)
#   --config-dir DIR      settings and the encryption key         (default /etc/healstation)
#   --user NAME           the account the service runs as         (default healstation)
#   --model NAME          Ollama model to pull                    (default gemma4:e2b)
#   --skip-apt            do not install system packages (you did)
#   --skip-models         do not download the speech or AI model (no internet now; do it later)
#   --no-service          install, but do not register or start the systemd service
#   --non-interactive     never ask questions; print the commands to run afterwards instead
#   --dry-run             show what would be done
#
# What it will NOT do, on purpose: pipe anything from the internet into a shell (Ollama is installed by you, from
# ollama.com), put the encryption key beside the data, or take a password on a command line.
set -euo pipefail

MODE=single
PREFIX=/opt/healstation
STATE_DIR=/var/lib/healstation
CONFIG_DIR=/etc/healstation
SERVICE_USER=healstation
MODEL=gemma4:e2b
SKIP_APT=0
SKIP_MODELS=0
NO_SERVICE=0
INTERACTIVE=1
DRY_RUN=0
SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

die() { printf 'error: %s\n' "$*" >&2; exit 1; }
say() { printf '\n== %s\n' "$*"; }
note() { printf '   %s\n' "$*"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --mode) MODE="${2:?--mode needs single or hub}"; shift 2 ;;
    --prefix) PREFIX="${2:?}"; shift 2 ;;
    --state-dir) STATE_DIR="${2:?}"; shift 2 ;;
    --config-dir) CONFIG_DIR="${2:?}"; shift 2 ;;
    --user) SERVICE_USER="${2:?}"; shift 2 ;;
    --model) MODEL="${2:?}"; shift 2 ;;
    --skip-apt) SKIP_APT=1; shift ;;
    --skip-models) SKIP_MODELS=1; shift ;;
    --no-service) NO_SERVICE=1; shift ;;
    --non-interactive) INTERACTIVE=0; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) sed -n '2,26p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option: $1 (try --help)" ;;
  esac
done

case "$MODE" in single|hub) ;; *) die "--mode must be single or hub" ;; esac
case "$SERVICE_USER" in ''|*[!a-z0-9_-]*) die "--user must be lower-case letters, digits, - or _" ;; esac
[ -t 0 ] || INTERACTIVE=0

DATA_DIR="$STATE_DIR/data"
MODELS_DIR="$STATE_DIR/models"
KEY_FILE="$CONFIG_DIR/kek.key"
ENV_FILE="$CONFIG_DIR/healstation.env"
UNIT_FILE=/etc/systemd/system/healstation.service
VENV="$PREFIX/.venv"
PY="$VENV/bin/python"

# run COMMAND...: do it, or just show it under --dry-run.
run() {
  if [ "$DRY_RUN" = 1 ]; then printf '   + %s\n' "$*"; else "$@"; fi
}
# as_service COMMAND...: the same, as the service account, with the service's settings.
as_service() {
  if [ "$DRY_RUN" = 1 ]; then printf '   + (as %s) %s\n' "$SERVICE_USER" "$*"; return 0; fi
  runuser -u "$SERVICE_USER" -- env "PYTHONPATH=$PREFIX" "HF_HOME=$MODELS_DIR" "DATA_DIR=$DATA_DIR" "KEK_FILE=$KEY_FILE" \
    KEK_USE_KEYRING=false KEK_AUTO_CREATE=false "DEPLOYMENT_MODE=$MODE" "$@"
}
# write_file PATH MODE OWNER:GROUP  (content on stdin). Never replaces an existing file: settings and keys are the operator's.
write_file() {
  local path="$1" mode="$2" owner="$3"
  if [ "$DRY_RUN" = 1 ]; then
    printf '   + write %s (mode %s, owner %s)%s\n' "$path" "$mode" "$owner" "$([ -e "$path" ] && echo ' - exists, would be kept')"
    sed 's/^/       | /'
    return 0
  fi
  if [ -e "$path" ]; then note "keeping existing $path"; cat >/dev/null; return 0; fi
  (umask 077; cat >"$path")
  chmod "$mode" "$path"
  chown "$owner" "$path"
}

# ── 1. checks ────────────────────────────────────────────────────────────────────────────────────────────────────
say "Checking this machine"
[ "$(uname -s)" = Linux ] || die "this installer is for Linux; see docs/install.md for Windows"
if [ "$DRY_RUN" = 0 ] && [ "$(id -u)" != 0 ]; then die "run with sudo (or use --dry-run to see the steps)"; fi
[ -f "$SOURCE_DIR/requirements.lock" ] || die "run this from a HealStation checkout ($SOURCE_DIR has no requirements.lock)"

PYTHON=""
for candidate in python3.12 python3.11 python3.13 python3.10 python3; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,13) else 1)' 2>/dev/null; then
    PYTHON="$candidate"; break
  fi
done
if [ -z "$PYTHON" ]; then
  if [ "$SKIP_APT" = 0 ]; then PYTHON=python3; note "Python 3.10-3.13 not found yet; the packages step installs python3"
  else die "Python 3.10 to 3.13 is required"; fi
else
  note "Python: $PYTHON ($($PYTHON --version 2>&1))"
fi
free_kb="$(df -Pk "$(dirname "$STATE_DIR")" 2>/dev/null | awk 'NR==2 {print $4}')"
if [ -n "${free_kb:-}" ] && [ "$free_kb" -lt $((10 * 1024 * 1024)) ]; then
  note "WARNING: under 10 GB free for $STATE_DIR; the AI and speech models alone need several GB"
fi
if [ "$MODE" = hub ]; then
  note "hub mode: the server listens on 127.0.0.1 only; put the TLS proxy from docs/mode-b.md in front before any tablet connects"
fi

# ── 2. system packages ───────────────────────────────────────────────────────────────────────────────────────────
say "System packages (OCR with Hindi and Marathi, spoken replies, Python venv)"
if [ "$SKIP_APT" = 1 ]; then
  note "skipped (--skip-apt)"
elif command -v apt-get >/dev/null 2>&1; then
  run apt-get update
  run apt-get install -y --no-install-recommends python3 python3-venv tesseract-ocr tesseract-ocr-eng \
    tesseract-ocr-hin tesseract-ocr-mar espeak-ng libgomp1 ca-certificates
else
  note "apt-get not found. Install these with your package manager, then run again with --skip-apt:"
  note "  Python 3.10-3.13 with venv, tesseract-ocr with the eng/hin/mar language data, espeak-ng, libgomp"
  die "unsupported package manager"
fi

# ── 3. the program ───────────────────────────────────────────────────────────────────────────────────────────────
say "Program files in $PREFIX"
if [ ! -f "$SOURCE_DIR/frontend/dist/index.html" ]; then
  if command -v npm >/dev/null 2>&1; then
    note "building the web app (needs internet once)"
    if [ "$DRY_RUN" = 1 ]; then printf '   + (in %s/frontend) npm ci && npm run build\n' "$SOURCE_DIR"
    else (cd "$SOURCE_DIR/frontend" && npm ci && npm run build); fi
  else
    note "WARNING: frontend/dist is missing and npm is not installed: only the API will be served."
    note "         Build it on another machine (cd frontend && npm ci && npm run build) and copy frontend/dist here."
  fi
fi
run mkdir -p "$PREFIX"
if [ "$DRY_RUN" = 1 ]; then
  printf '   + copy %s to %s (without .git, node_modules, tests, data)\n' "$SOURCE_DIR" "$PREFIX"
else
  tar -C "$SOURCE_DIR" --exclude=.git --exclude=node_modules --exclude=.venv --exclude=tests --exclude=data \
      --exclude='__pycache__' --exclude=secrets --exclude='*.key' --exclude='.env' -cf - . | tar -C "$PREFIX" -xf -
fi
run "$PYTHON" -m venv "$VENV"
note "installing Python packages from requirements.lock (every package is checked against its hash)"
run "$PY" -m pip install --quiet --require-hashes --no-deps -r "$PREFIX/requirements.lock"

# ── 4. account, folders, key ─────────────────────────────────────────────────────────────────────────────────────
say "Service account, folders and the encryption key"
if [ "$DRY_RUN" = 1 ] || ! id "$SERVICE_USER" >/dev/null 2>&1; then
  run useradd --system --home-dir "$STATE_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"
fi
run install -d -m 0700 -o "$SERVICE_USER" -g "$SERVICE_USER" "$STATE_DIR" "$DATA_DIR" "$MODELS_DIR"
run install -d -m 0750 -o root -g "$SERVICE_USER" "$CONFIG_DIR"
run chown -R root:root "$PREFIX"
run chmod -R go+rX "$PREFIX"
if [ -e "$KEY_FILE" ] && [ "$DRY_RUN" = 0 ]; then
  note "keeping the existing key $KEY_FILE"
else
  run env "PYTHONPATH=$PREFIX" "$PY" -m healstation.cli generate-key --out "$KEY_FILE"
  run chown "$SERVICE_USER:$SERVICE_USER" "$KEY_FILE"
  run chmod 0400 "$KEY_FILE"
  note "The key is NOT in the data folder. Seal a copy under a passphrase and keep it somewhere else:"
  note "  runuser -u $SERVICE_USER -- env PYTHONPATH=$PREFIX KEK_FILE=$KEY_FILE $PY -m healstation.cli export-key --out - > kek-export.json"
fi

write_file "$ENV_FILE" 0640 "root:$SERVICE_USER" <<EOF
# HealStation AI settings (read by the systemd service). Documented in $PREFIX/.env.example.
DEPLOYMENT_MODE=$MODE
API_HOST=127.0.0.1
API_PORT=8001
DATA_DIR=$DATA_DIR
KEK_FILE=$KEY_FILE
KEK_USE_KEYRING=false
KEK_AUTO_CREATE=false
HF_HOME=$MODELS_DIR
LOCAL_STT_LOCAL_FILES_ONLY=true
LOCAL_GEMMA_MODEL=$MODEL
LOG_FORMAT=json
PYTHONDONTWRITEBYTECODE=1
$( [ "$MODE" = hub ] && printf 'BEHIND_TLS_PROXY=true\nTRUSTED_PROXY_IPS=127.0.0.1\n' )
EOF

# ── 5. models ────────────────────────────────────────────────────────────────────────────────────────────────────
say "Models (needs internet once)"
if [ "$SKIP_MODELS" = 1 ]; then
  note "skipped (--skip-models). Later, while online:"
  note "  runuser -u $SERVICE_USER -- env HF_HOME=$MODELS_DIR LOCAL_STT_LOCAL_FILES_ONLY=false $PY $PREFIX/download_stt_model.py"
  note "  ollama pull $MODEL"
else
  run runuser -u "$SERVICE_USER" -- env "HF_HOME=$MODELS_DIR" LOCAL_STT_LOCAL_FILES_ONLY=false "$PY" "$PREFIX/download_stt_model.py"
  if command -v ollama >/dev/null 2>&1; then
    run ollama pull "$MODEL"
  else
    note "Ollama is not installed. Install it from https://ollama.com/download (this script does not run downloaded"
    note "installers for you), then: ollama pull $MODEL"
    note "Until then, assessments use the built-in emergency rules only."
  fi
fi

# ── 6. first sign-in ─────────────────────────────────────────────────────────────────────────────────────────────
say "First sign-in"
if [ "$MODE" = single ]; then
  if [ "$INTERACTIVE" = 1 ] && [ "$DRY_RUN" = 0 ]; then
    printf '   Choose a PIN of 4-8 digits for this device (empty = no PIN): '
    read -r -s pin; printf '\n'
    if [ -n "$pin" ]; then printf '%s\n' "$pin" | as_service "$PY" -m healstation.cli set-pin --pin-stdin; else note "no PIN set"; fi
    unset pin
  else
    note "set a PIN later: runuser -u $SERVICE_USER -- env PYTHONPATH=$PREFIX KEK_FILE=$KEY_FILE DATA_DIR=$DATA_DIR $PY -m healstation.cli set-pin"
  fi
else
  if [ "$INTERACTIVE" = 1 ] && [ "$DRY_RUN" = 0 ]; then
    printf '   Administrator user name: '; read -r admin
    printf '   Password (not shown): '; read -r -s password; printf '\n'
    printf '%s\n' "$password" | as_service "$PY" -m healstation.cli create-admin --username "$admin" --password-stdin
    unset password
  else
    note "create the administrator later: runuser -u $SERVICE_USER -- env PYTHONPATH=$PREFIX KEK_FILE=$KEY_FILE DATA_DIR=$DATA_DIR DEPLOYMENT_MODE=hub $PY -m healstation.cli create-admin --username NAME"
  fi
fi

# ── 7. the service ───────────────────────────────────────────────────────────────────────────────────────────────
say "Service"
if [ "$NO_SERVICE" = 1 ]; then
  note "skipped (--no-service). Start by hand with: runuser -u $SERVICE_USER -- env \$(cat $ENV_FILE | xargs) $PY $PREFIX/api.py"
else
  write_file "$UNIT_FILE" 0644 root:root <<EOF
[Unit]
Description=HealStation AI (offline emergency triage)
After=network.target ollama.service
Wants=ollama.service

[Service]
Type=simple
User=$SERVICE_USER
Group=$SERVICE_USER
WorkingDirectory=$PREFIX
EnvironmentFile=$ENV_FILE
ExecStart=$PY api.py
Restart=on-failure
RestartSec=5
UMask=0077
# The service can read its program and write only its own state folder.
NoNewPrivileges=true
PrivateTmp=true
PrivateDevices=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=$STATE_DIR
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
LockPersonality=true
RestrictRealtime=true
RestrictSUIDSGID=true
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
CapabilityBoundingSet=

[Install]
WantedBy=multi-user.target
EOF
  run systemctl daemon-reload
  run systemctl enable --now healstation.service
  if [ "$DRY_RUN" = 0 ]; then
    printf '   waiting for the service'
    for _ in $(seq 1 60); do
      if "$PY" -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8001/api/v2/health/live', timeout=2).status == 200 else 1)" 2>/dev/null; then
        printf ' - up\n'; break
      fi
      printf '.'; sleep 1
    done
  fi
fi

# ── 8. check ─────────────────────────────────────────────────────────────────────────────────────────────────────
say "Readiness check"
if [ "$DRY_RUN" = 1 ]; then
  printf '   + (as %s) %s %s/check_offline_ready.py\n' "$SERVICE_USER" "$PY" "$PREFIX"
else
  (cd "$PREFIX" && as_service "$PY" check_offline_ready.py) || note "Some checks failed: fix the [FAIL] lines above, then run the check again."
fi

say "Done"
note "Open http://127.0.0.1:8001 on this machine.  Logs: journalctl -u healstation"
note "Next: seal a copy of the key and keep it elsewhere (see above); set up backups (docs/operations.md)."
[ "$DRY_RUN" = 1 ] && note "(dry run: nothing was changed)"
exit 0
