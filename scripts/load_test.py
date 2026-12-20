#!/usr/bin/env python3
"""Load scenario for the v2 API: many "tablets" doing what health workers do, plus some hostile ones.

Each virtual tablet repeatedly: creates a case, uploads a photo or a voice note, runs the emergency
fast path and the full assessment, follows the job, sometimes sends a hostile file, and ends the
visit (erase). PRD §12 asks for 2x the Mode B capacity (10 tablets -> 20 clients) with no 5xx other
than 429/503/507 carrying a Retry-After, memory inside budget, and the fast path still fast.

Usage:
    python scripts/load_test.py --url http://127.0.0.1:8001 --clients 20 --seconds 60

The server needs the stub-free defaults: with no Ollama the assessment degrades to the rules path,
which is itself part of what is being tested.
"""

from __future__ import annotations

import argparse
import io
import json
import random
import statistics
import struct
import sys
import threading
import time
import wave
from collections import Counter
from dataclasses import dataclass, field

import httpx

BOUNDARY = "----healstation-load"
ACCEPTABLE = {200, 201, 202, 204, 400, 404, 409, 413, 415, 429, 507}
SYMPTOMS = [
    "Fever and cough for three days",
    "Sudden chest pain with sweating for 20 minutes",
    "Child with loose motions since yesterday",
    "Weakness on one side and slurred speech",
    "Mild headache, no other complaints",
    "Drank pesticide by mistake this morning",
]


def _png() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (320, 240), (random.randint(0, 255), 80, 40)).save(buffer, format="PNG")
    return buffer.getvalue()


def _wav() -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(1)
        w.setframerate(8000)
        w.writeframes(bytes((128 + int(100 * ((i // 18) % 2 * 2 - 1))) for i in range(8000)))
    return out.getvalue()


def _bomb_png() -> bytes:
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 30000, 30000, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00" * 100))
        + chunk(b"IEND", b"")
    )


HOSTILE = [
    ("scan.pdf", "application/pdf", b"MZ\x90\x00" + b"\x00" * 500),
    ("scan.png", "image/png", _bomb_png()),
    ("photo.jpg", "image/jpeg", b"\xff\xd8\xff\xe0" + b"\x00" * 50),
]


def _multipart(filename: str, content_type: str, data: bytes, fields: dict | None = None) -> tuple[bytes, dict]:
    body = b"".join(
        f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
        for k, v in (fields or {}).items()
    )
    body += (
        (
            f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode()
        + data
        + f"\r\n--{BOUNDARY}--\r\n".encode()
    )
    return body, {"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"}


@dataclass
class Report:
    statuses: Counter = field(default_factory=Counter)
    latencies: dict[str, list[float]] = field(default_factory=dict)
    unacceptable: list[tuple[str, str, int]] = field(default_factory=list)
    missing_retry_after: int = 0
    errors: list[str] = field(default_factory=list)
    fast_path_with_429: int = 0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def record(self, action: str, response: httpx.Response, elapsed: float) -> None:
        with self.lock:
            self.statuses[response.status_code] += 1
            self.latencies.setdefault(action, []).append(elapsed)
            if response.status_code not in ACCEPTABLE:
                self.unacceptable.append((action, response.request.url.path, response.status_code))
            if response.status_code == 429 and "retry-after" not in response.headers:
                self.missing_retry_after += 1
            if response.status_code == 429 and action == "assess" and "fast_path" in response.json():
                self.fast_path_with_429 += 1

    def percentile(self, action: str, pct: float) -> float | None:
        values = sorted(self.latencies.get(action, []))
        return values[min(len(values) - 1, int(pct / 100 * len(values)))] if values else None


def tablet(base: str, report: Report, stop: threading.Event, seed: int) -> None:
    rng = random.Random(seed)
    photo, voice = _png(), _wav()
    with httpx.Client(base_url=base, timeout=60) as http:
        notice_version = http.get("/api/v2/consent/notice").json()["version"]

        def call(action: str, method: str, url: str, **kwargs) -> httpx.Response | None:
            started = time.perf_counter()
            try:
                response = http.request(method, url, **kwargs)
            except httpx.HTTPError as error:
                with report.lock:
                    report.errors.append(f"{action}: {type(error).__name__}")
                return None
            report.record(action, response, time.perf_counter() - started)
            return response

        while not stop.is_set():
            key = f"load-{rng.getrandbits(48):012x}"
            created = call(
                "create_case",
                "POST",
                "/api/v2/cases",
                json={"language": rng.choice(["en", "hi", "mr"])},
                headers={"Idempotency-Key": key},
            )
            if created is None or created.status_code != 201:
                continue
            case = created.json()["case_id"]
            # As in the app: the patient hears the notice and agreement is recorded before an assessment (PRIV-05).
            # Without it every non-emergency assessment is refused with 409 and never reaches the queue, which
            # would leave this scenario unable to fill it.
            call(
                "consent",
                "POST",
                f"/api/v2/cases/{case}/consent",
                json={"method": "verbal_recorded", "notice_version": notice_version},
            )
            roll = rng.random()
            if roll < 0.35:
                body, headers = _multipart("photo.png", "image/png", photo)
                call("upload_photo", "POST", f"/api/v2/cases/{case}/attachments", content=body, headers=headers)
            elif roll < 0.55:
                body, headers = _multipart("voice.wav", "audio/wav", voice, {"language": "en"})
                call("upload_voice", "POST", f"/api/v2/cases/{case}/transcriptions", content=body, headers=headers)
            elif roll < 0.7:
                name, ctype, data = rng.choice(HOSTILE)
                body, headers = _multipart(name, ctype, data)
                call("upload_hostile", "POST", f"/api/v2/cases/{case}/attachments", content=body, headers=headers)
            assessed = call(
                "assess", "POST", f"/api/v2/cases/{case}/assess", json={"symptoms_confirmed": rng.choice(SYMPTOMS)}
            )
            if assessed is not None and assessed.status_code == 200:
                job = assessed.json()["job_id"]
                for _ in range(20):
                    polled = call("poll_job", "GET", f"/api/v2/jobs/{job}")
                    if polled is None or polled.json().get("status") in {
                        "SUCCEEDED",
                        "FAILED",
                        "TIMED_OUT",
                        "CANCELLED",
                    }:
                        break
                    time.sleep(0.1)
            call("ready", "GET", "/api/v2/health/ready")
            call("erase", "DELETE", f"/api/v2/cases/{case}")


def run(base: str, clients: int, seconds: float) -> Report:
    report, stop = Report(), threading.Event()
    threads = [threading.Thread(target=tablet, args=(base, report, stop, i), daemon=True) for i in range(clients)]
    for thread in threads:
        thread.start()
    time.sleep(seconds)
    stop.set()
    for thread in threads:
        thread.join(timeout=60)
    return report


def summarize(report: Report) -> str:
    lines = ["status codes: " + ", ".join(f"{code}x{n}" for code, n in sorted(report.statuses.items()))]
    for action, values in sorted(report.latencies.items()):
        lines.append(
            f"  {action:14} n={len(values):5}  p50={statistics.median(values) * 1000:7.0f} ms  "
            f"p95={report.percentile(action, 95) * 1000:7.0f} ms  max={max(values) * 1000:7.0f} ms"
        )
    lines.append(
        f"unacceptable responses: {len(report.unacceptable)}  429 without Retry-After: {report.missing_retry_after}"
    )
    lines.append(
        f"transport errors: {len(report.errors)}  429s that still carried the fast path: {report.fast_path_with_429}"
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:8001")
    parser.add_argument("--clients", type=int, default=20, help="2x the 10 tablets of PHC hub mode")
    parser.add_argument("--seconds", type=float, default=60)
    args = parser.parse_args()
    report = run(args.url, args.clients, args.seconds)
    print(summarize(report))
    print(json.dumps({"unacceptable": report.unacceptable[:10], "errors": report.errors[:10]}))
    return 0 if not report.unacceptable and not report.missing_retry_after and not report.errors else 1


if __name__ == "__main__":
    sys.exit(main())
