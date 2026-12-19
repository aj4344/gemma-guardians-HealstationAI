"""Parses one PDF in a child process with hard limits (PDF-01).

The parent (``sandbox.py``) starts this file with ``python -I`` and streams the PDF to stdin.
It is deliberately self-contained: it imports nothing from the application, only the standard
library and the two parsers, so a hostile file can reach nothing but this process's own memory.
  * CPU time and address space are capped before the file is read; files cannot be created.
  * JavaScript, forms, embedded files, links and metadata are never looked at.
  * The only output is one JSON line (text mode) or a JSON header plus PNG bytes (render mode).

Exit codes: 0 answered (the JSON says whether it succeeded), anything else means the process was
stopped by a limit or crashed and the parent reports the file as unreadable.
"""

from __future__ import annotations

import io
import json
import sys

MiB = 1024 * 1024


def _limit(cpu_seconds: int, memory_mb: int) -> None:
    try:
        import resource
    except ImportError:  # Windows: only the parent's wall-clock timeout applies
        return
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 2))
    resource.setrlimit(resource.RLIMIT_AS, (memory_mb * MiB, memory_mb * MiB))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))  # no file may be written
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _say(payload: dict, extra: bytes = b"") -> None:
    out = sys.stdout.buffer
    out.write(json.dumps(payload, ensure_ascii=False).encode() + b"\n" + extra)
    out.flush()


def _fail(code: str) -> int:
    _say({"ok": False, "code": code})
    return 0


def read_text(data: bytes, args: dict) -> int:
    import pypdf

    # Decompression-bomb guards: no stream may inflate beyond what a lab report could need, and the total
    # decoding work is bounded as well (pypdf 7 configuration).
    configuration = pypdf.Configuration
    cap = int(args["max_stream_mb"]) * MiB
    for name in (
        "zlib_maximum_output_length",
        "lzw_maximum_output_length",
        "run_length_maximum_output_length",
        "ascii85_maximum_output_length",
        "array_based_stream_maximum_output_length",
        "jbig2_maximum_output_length",
        "maximum_declared_stream_length",
        "image_maximum_buffer_size",
        "stream_decoding_work_maximum_length",
    ):
        if hasattr(configuration, name):
            setattr(configuration, name, min(getattr(configuration, name), cap))
    configuration.page_tree_maximum_entries = min(configuration.page_tree_maximum_entries, int(args["max_pages"]) * 20)

    try:
        reader = pypdf.PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            return _fail("PDF_ENCRYPTED")
        count = len(reader.pages)
    except Exception:
        return _fail("PDF_UNREADABLE")
    if count == 0:
        return _fail("PDF_UNREADABLE")
    if count > int(args["max_pages"]):
        return _fail("PDF_TOO_MANY_PAGES")

    texts, failed = [], 0
    max_chars = int(args["max_chars_per_page"])
    for index in range(count):
        try:
            text = reader.pages[index].extract_text() or ""
        except Exception:
            text, failed = "", failed + 1
        texts.append(text[:max_chars])
    if failed == count:
        return _fail("PDF_UNREADABLE")
    _say({"ok": True, "pages": count, "text": texts})
    return 0


def render_page(data: bytes, args: dict) -> int:
    import pypdfium2 as pdfium

    try:
        document = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as error:
        return _fail("PDF_ENCRYPTED" if "password" in str(error).lower() else "PDF_UNREADABLE")
    try:
        index = int(args["page"])
        if not 0 <= index < len(document):
            return _fail("PDF_UNREADABLE")
        page = document[index]
        width, height = page.get_size()  # points
        scale = int(args["dpi"]) / 72
        # Never allocate more pixels than the image limit allows, whatever the page claims to measure.
        max_pixels = int(args["max_pixels"])
        if width * height * scale * scale > max_pixels:
            scale = (max_pixels / (width * height)) ** 0.5
        if scale <= 0:
            return _fail("PDF_UNREADABLE")
        image = page.render(scale=scale, may_draw_forms=False).to_pil().convert("L")
        png = io.BytesIO()
        image.save(png, format="PNG")
    except Exception:
        return _fail("PDF_UNREADABLE")
    _say({"ok": True, "width": image.width, "height": image.height}, png.getvalue())
    return 0


def main(argv: list[str]) -> int:
    mode, args = argv[1], json.loads(argv[2])
    _limit(int(args["cpu_seconds"]), int(args["memory_mb"]))
    limit = int(args["max_bytes"])
    data = sys.stdin.buffer.read(limit + 1)
    if len(data) > limit:
        return _fail("FILE_TOO_LARGE")
    if mode == "text":
        return read_text(data, args)
    if mode == "render":
        return render_page(data, args)
    return _fail("PDF_UNREADABLE")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
