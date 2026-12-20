"""Is this machine ready to work with the network cable pulled? (OPS-02)

Run it after installing and again before taking a device to a village:

    python check_offline_ready.py          # exit status 1 if anything *failed*; warnings do not fail

It checks Python, the configuration, the encryption key, disk space, the speech and AI models, the emergency
rules, OCR (Hindi and Marathi), CT/X-ray decoders and the built web app. The checks live in
``healstation/readiness.py``; this file only prints them.
"""

import io
import os
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ".")

from healstation import readiness  # noqa: E402

print("=" * 55)
print("  HealStation AI - Offline Readiness Check")
print("=" * 55)
print()
results = readiness.run_checks()
print(readiness.render(results))
print("\n" + "=" * 55)
failed = [check for check in results if check.status == "fail"]
warned = [check for check in results if check.status == "warn"]
if failed:
    print("  NOT READY: fix the [FAIL] lines above first.")
elif warned:
    print(f"  READY, with {len(warned)} feature(s) unavailable (see [WARN] lines).")
else:
    print("  ALL CHECKS PASSED -- safe to go offline.")
print("=" * 55)
sys.exit(readiness.exit_code(results))
