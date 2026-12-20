#!/usr/bin/env sh
# Regenerate the hash-pinned lockfiles from requirements*.txt (OPS-03).
# One universal lock covers Python 3.10-3.13 on Windows, macOS and Linux.
# Usage: sh scripts/lock_deps.sh   (needs `uv`: https://docs.astral.sh/uv/)
#
# uv copies the macOS-only `platform_release >= '20.0'` conditions of pyobjc
# into the lock. pip 24.1-25.x evaluates them on every platform and a Linux
# kernel string such as "6.8.0-1017-azure" is not a PEP 440 version, so
# `pip install -r requirements.lock` aborts with InvalidVersion on ordinary
# Linux hosts, CI runners and Docker builds. Dropping the kernel condition
# keeps `sys_platform == 'darwin'`, which is all those lines need.
set -eu
cd "$(dirname "$0")/.."
for name in requirements requirements-dev; do
  uv pip compile "$name.txt" --universal --python-version 3.10 --generate-hashes \
    --no-header --output-file "$name.lock" --quiet
  sed -E "s/platform_(release|version) [<>=!~]+ '[^']*' and //g" "$name.lock" > "$name.lock.tmp"
  mv "$name.lock.tmp" "$name.lock"
done
echo "Updated requirements.lock and requirements-dev.lock"
