"""
HealStation AI — Emergency Triage System | entry point
All clinical inference runs locally via Ollama (Gemma 4 gemma4:e2b).
No patient data is transmitted to external servers.

Run: python api.py   (or: uvicorn api:app --host 127.0.0.1 --port 8001)
The application itself lives in the healstation package.
"""

import uvicorn

from config import API_HOST, API_PORT, BEHIND_TLS_PROXY, TRUSTED_PROXY_IPS
from healstation import config_check
from healstation.api.app import create_app
from healstation.settings import Settings

app = create_app()


if __name__ == "__main__":
    # Refuse an unsafe address before anything starts (the lifespan checks the rest, which needs the database).
    config_check.require_valid(Settings())
    # log_config=None: healstation.security.logs installs the (redacting) log setup; uvicorn must not replace it.
    uvicorn.run(
        "api:app",
        host=API_HOST,
        port=API_PORT,
        reload=False,
        log_config=None,
        proxy_headers=BEHIND_TLS_PROXY,
        forwarded_allow_ips=TRUSTED_PROXY_IPS,
    )
