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
