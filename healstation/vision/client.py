"""One picture through the local model (IMGX-08).

The picture goes to the Ollama server on this device and nowhere else (INV-5). What the model says is never
logged (INV-4); the reply is checked against the schema, given one chance to correct itself, and otherwise
discarded — the caller then has no observation, which means nothing was learned, not that the picture is fine.
"""

from __future__ import annotations

import base64
import json
import logging
import time

import requests

from config import ENABLE_LOCAL_TRIAGE, LOCAL_GEMMA_MODEL, LOCAL_GEMMA_NUM_CTX
from healstation.security.context import mark_sensitive
from healstation.triage.model_client import LOCAL_GEMMA_CHAT_URL
from healstation.vision import prompts, schema

logger = logging.getLogger("healstation")

# A picture costs the model a few hundred tokens of context on top of the reply (an assumption until SPIKE-02).
MIN_VISION_CONTEXT = 4096
MAX_REPLY_TOKENS = 700
MIN_REPAIR_SECONDS = 5.0
MAX_ECHOED_CHARS = 2000


def chat(messages: list[dict], timeout: float) -> str:
    """One Ollama /api/chat call with an image attached. Tests replace this function."""
    payload = {
        "model": LOCAL_GEMMA_MODEL,
        "messages": messages,
        "stream": False,
        "format": "json",
        "options": {
            "temperature": 0.1,
            "num_ctx": max(LOCAL_GEMMA_NUM_CTX, MIN_VISION_CONTEXT),
            "num_predict": MAX_REPLY_TOKENS,
        },
    }
    response = requests.post(LOCAL_GEMMA_CHAT_URL, json=payload, timeout=timeout)
    response.raise_for_status()
    body = response.json()
    return (body.get("message") or {}).get("content", "") if isinstance(body, dict) else ""


def observe(picture: bytes, kind: str, facts: dict, timeout: float) -> schema.Observation | None:
    """What the model sees in one picture (``kind``: ``scan`` or ``photo``), or None when it could not say."""
    if not ENABLE_LOCAL_TRIAGE:
        return None
    started = time.monotonic()
    messages = [
        {"role": "system", "content": prompts.system_prompt(kind)},
        {
            "role": "user",
            "content": prompts.user_prompt(kind, facts),
            "images": [base64.b64encode(picture).decode("ascii")],
        },
    ]
    try:
        text = chat(messages, timeout)
        observation, problems = schema.check(extract_json_payload_raw(text))
        if observation is None:
            remaining = timeout - (time.monotonic() - started)
            if remaining < MIN_REPAIR_SECONDS:
                logger.warning("Picture reply unusable (%s); no time left to correct it", ",".join(problems))
                return None
            messages[1] = {"role": "user", "content": messages[1]["content"]}  # no second copy of the picture
            messages += [
                {"role": "assistant", "content": text[:MAX_ECHOED_CHARS]},
                {"role": "user", "content": schema.repair_message(problems)},
            ]
            observation, problems = schema.check(extract_json_payload_raw(chat(messages, remaining)))
            if observation is None:
                logger.warning("Picture reply still unusable (%s); no observation", ",".join(problems))
                return None
    except Exception as error:
        logger.warning("Picture reading failed: %s", type(error).__name__)
        return None
    for line in observation.observations:
        mark_sensitive(line)  # a model can repeat what it read in the picture; keep it out of logs
    return observation


def extract_json_payload_raw(text: str) -> dict | None:
    """The first JSON object in the reply, without the triage-specific clean-up ``extract_json_payload`` applies."""
    text = (text or "").strip()
    for candidate in (text, text[text.find("{") : text.rfind("}") + 1] if "{" in text else ""):
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None
