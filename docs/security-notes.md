# Security notes

Findings that are known, understood and not (yet) closed. Each entry says what is affected, what limits
the exposure, and who decides what happens next.

## SN-1 — Python 3.10 cannot receive a patched Pillow (open, decision needed)

**Found:** 2026-12-19, by running `pip-audit` against the lockfile under Python 3.10.

**What:** Pillow 13.0.0 fixes 42 published advisories (memory-safety bugs in several decoders, EXIF and
TIFF parsing denial of service, GIF/BMP/PDF-append resource exhaustion). Pillow 13 requires Python ≥ 3.11,
so on Python 3.10 the lock resolves to Pillow 12.3.0, which has all of them. CI's `pip-audit` runs on
Python 3.13 and therefore does not show this. Python 3.10 itself reached end of life in October 2026.

**Why it matters here:** Pillow decodes photos uploaded by users (IMG-01/02).

**Mitigations in place**
- Pillow only tries the JPEG, PNG, WebP and HEIF decoders (`ALLOWED_FORMATS` in `ingest/images.py`); the
  TIFF, GIF, BMP, EPS, FPX, MSP, SPIDER, MIC and PDF code paths named in most advisories are unreachable.
- The file type is checked from its bytes before Pillow sees it, the pixel count is checked from the
  header before decoding, and metadata is never re-saved.

**What is not mitigated:** EXIF-parsing denial of service and memory growth in the JPEG/PNG paths
(PYSEC-2026-4342, CVE-2026-128066, CVE-2026-112399). They run in the API process, so a crafted photo could
stall a worker or use a lot of memory on Python 3.10.

**Options for the product owner**
1. **Require Python ≥ 3.11** (recommended). Pillow 13 is then used everywhere. Cost: Ubuntu 22.04, a
   reference OS in PRD §4, ships Python 3.10, so those machines need a newer interpreter (`uv`, deadsnakes).
2. Keep 3.10 and decode images in a CPU- and memory-limited subprocess (the same child-process sandbox that now parses PDFs, `healstation/ingest/pdf/sandbox.py`).
   Bounds the damage, does not remove the vulnerable code.

Until decided, deployments should use Python 3.11 or newer.

## SN-2 — `filelock` advisories (accepted)

`filelock` (pulled in by `huggingface-hub` for model-download locking) has advisories about lock races
between *different local accounts*. HealStation runs as one account and never uses those lock types in a
request path. Python 3.10 resolves to `filelock 4.1.0` (no newer release supports it); 3.11+ gets a fixed
release.

## SN-3 — `bandit` low-severity findings (reviewed, accepted)

CI runs `bandit -r healstation api.py config.py -ll` (medium and above fail the build; there are none). At low severity it
reports 12 findings, reviewed on 2026-12-20:

| Finding | Where | Why it is accepted |
|---|---|---|
| B101 `assert` (3) | `facilities/search.py`, `observability/metrics.py` | Programmer-error checks (a table is consistent; a counter is not observed as a histogram). Removing them under `python -O` removes no security control: label values are cleaned by `_clean` regardless. |
| B105 "hardcoded password" (3) | `cli.py`, `evaluation/gate.py` | False positives: an error message, the boolean `True`, and the number `0`. |
| B404, B603 `subprocess` (6) | `ingest/ocr.py`, `ingest/pdf/sandbox.py` | Fixed executables (Tesseract, this interpreter) started with an argument list and no shell. The only variable arguments are server-generated temporary paths and language codes validated against the installed list; no client-supplied string reaches a command line. The PDF parser runs in a resource-limited child on purpose (PDF-01). |

`semgrep` and `mypy` (PRD OPS-04) are **not** in CI yet: `mypy` reports about 140 findings in `api`, `ingest` and
`fusion` (mostly Optional narrowing) that have not been triaged, and `semgrep` needs its rule registry, which the
development sandbox could not reach.
