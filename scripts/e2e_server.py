"""Starts the API for the browser tests (frontend/playwright.config.js) after preparing its data.

    python scripts/e2e_server.py hub   # accounts: phc.admin, asha.sunita (worker), dr.rao (medical officer)
    python scripts/e2e_server.py pin   # a single device with PIN 4821

The environment (DATA_DIR, KEK_FILE, DEPLOYMENT_MODE, ...) comes from the test configuration.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uvicorn  # noqa: E402

from config import API_HOST, API_PORT  # noqa: E402
from healstation.runtime import Runtime  # noqa: E402

PASSWORD = "e2e-test-passphrase"  # noqa: S105  (a throw-away account in a throw-away data directory)
PIN = "4821"


def prepare(kind: str) -> None:
    runtime = Runtime()
    try:
        if kind == "hub":
            runtime.auth.create_user("phc.admin", PASSWORD, "admin")
            runtime.auth.create_user("asha.sunita", PASSWORD, "health_worker", "phc-1")
            runtime.auth.create_user("dr.rao", PASSWORD, "medical_officer", "phc-1")
        elif kind == "pin":
            runtime.auth.set_pin(PIN)
    finally:
        runtime.db.dispose()


if __name__ == "__main__":
    prepare(sys.argv[1] if len(sys.argv) > 1 else "")
    uvicorn.run("api:app", host=API_HOST, port=API_PORT, reload=False, log_config=None)
