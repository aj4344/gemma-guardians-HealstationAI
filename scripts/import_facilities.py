"""Build a facility list for the app from a registry extract (CASE-06).

    python scripts/import_facilities.py extract.csv --output facilities.json \
        --name "ABDM Health Facility Registry, Goa" --source "https://..." --licence "..." --as-of 2026-11-30

Then set FACILITIES_FILE=<that file> in .env. See healstation/facilities/importer.py for what is and is not read.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from healstation.facilities.importer import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
