"""Runs the PDF worker as a limited child process (PDF-01).

A malicious or broken PDF can loop forever, balloon in memory or crash a native parser. None of that is
allowed to touch the API process: the file is parsed in a child that has a CPU limit, an address-space
limit, no file-writing rights, a minimal environment, an empty working directory and a wall-clock
deadline after which it is killed with its whole process group.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

WORKER = Path(__file__).with_name("worker.py")
CHUNK = 1024 * 1024
MAX_TEXT_REPLY = 16 * 1024 * 1024
MAX_RENDER_REPLY = 64 * 1024 * 1024


class PdfRejected(Exception):
    """The PDF cannot be used; ``code`` is the reason code shown to the worker."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass
class WorkerReply:
    header: dict
    payload: bytes


def _kill(process: subprocess.Popen) -> None:
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:  # pragma: no cover - Windows
            process.kill()
    except (ProcessLookupError, PermissionError, OSError):
        pass


def _feed(process: subprocess.Popen, source: BinaryIO) -> None:
    try:
        while chunk := source.read(CHUNK):
            process.stdin.write(chunk)
    except (BrokenPipeError, OSError, ValueError):
        pass  # the worker answered or died before reading everything: its exit status says which
    finally:
        try:
            process.stdin.close()
        except OSError:
            pass


def run_child(
    worker: Path,
    mode: str,
    args: dict,
    source: BinaryIO,
    *,
    timeout: float,
    max_reply: int,
    reject: type[Exception],
    fail_code: str,
) -> WorkerReply:
    """Run ``worker`` (a self-contained script) as a limited child: ``source`` goes in on stdin, one JSON header
    line (plus optional bytes) comes back. ``reject(code)`` is raised for anything but a clean answer."""
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONIOENCODING": "utf-8"}
    with tempfile.TemporaryDirectory(prefix="hs-child-") as empty:
        process = subprocess.Popen(  # noqa: S603 - our own interpreter and worker file; the file goes in on stdin
            [sys.executable, "-I", str(worker), mode, json.dumps(args)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=empty,
            env=env,
            close_fds=True,
            start_new_session=os.name == "posix",
        )
        feeder = threading.Thread(target=_feed, args=(process, source), daemon=True)
        feeder.start()
        reply = bytearray()
        overflow = False

        def read_stdout() -> None:
            nonlocal overflow
            while chunk := process.stdout.read(CHUNK):
                if len(reply) + len(chunk) > max_reply:
                    overflow = True
                    _kill(process)
                    return
                reply.extend(chunk)

        reader = threading.Thread(target=read_stdout, daemon=True)
        reader.start()
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill(process)
            process.wait()
            raise reject(fail_code) from None
        finally:
            _kill(process)  # nothing the worker started may outlive it
            reader.join(timeout=5)
            feeder.join(timeout=5)
            process.stdout.close()

    if overflow or process.returncode != 0 or not reply:
        raise reject(fail_code)
    header_line, _, payload = bytes(reply).partition(b"\n")
    try:
        header = json.loads(header_line)
    except ValueError:
        raise reject(fail_code) from None
    if not header.get("ok"):
        raise reject(header.get("code") or fail_code)
    return WorkerReply(header, payload)


def run_worker(
    mode: str,
    source: BinaryIO,
    *,
    max_bytes: int,
    cpu_seconds: int,
    memory_mb: int,
    timeout: float,
    extra: dict | None = None,
    max_reply: int = MAX_TEXT_REPLY,
) -> WorkerReply:
    """Send ``source`` to the PDF worker and return its reply, or raise PdfRejected."""
    args = {
        "max_bytes": max_bytes,
        "cpu_seconds": cpu_seconds,
        "memory_mb": memory_mb,
        "max_stream_mb": 64,
        "max_chars_per_page": 200_000,
        **(extra or {}),
    }
    return run_child(
        WORKER, mode, args, source, timeout=timeout, max_reply=max_reply, reject=PdfRejected, fail_code="PDF_UNREADABLE"
    )
