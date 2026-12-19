"""The picture-reading job (resource: llm; IMGX-08, IMGX-09).

One job per finished upload, queued only when ``ENABLE_IMAGING_ASSIST`` is on. It shares the model with the
assessment (one at a time on this hardware), so a slow picture delays the full assessment but never the emergency
fast path. A picture the model cannot read leaves no observation: that means "not looked at", never "looks fine".
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from healstation.jobs import assessment
from healstation.jobs.queue import JobCancelled, JobContext, JobSpec
from healstation.vision import client

if TYPE_CHECKING:
    from healstation.runtime import Runtime

logger = logging.getLogger("healstation")

MIN_PICTURE_SECONDS = 10.0


def _model_state() -> str:
    return assessment._model_state()  # looked up at call time, so tests and degraded-mode checks can replace it


def assist_spec(runtime: Runtime) -> JobSpec:
    vision = runtime.vision

    def run(ctx: JobContext) -> dict:
        attachment = runtime.attachments.get(ctx.case_id, ctx.payload["attachment_id"])
        if attachment is None:
            raise JobCancelled()  # deleted while queued
        if not vision.enabled:
            return {"state": "disabled"}  # switched off after this was queued: no model call
        candidates = vision.candidates(attachment)
        if not candidates:
            vision.set_state(attachment, "not_started")
            return {"state": "nothing_to_read"}
        if _model_state() != "ready":
            vision.set_state(attachment, "unavailable")
            return {"state": "unavailable"}

        # Re-reading is idempotent: a retried job starts from nothing rather than doubling the observations.
        runtime.attachments.delete_derivatives(attachment, "observations")
        done = 0
        for number, candidate in enumerate(candidates):
            ctx.check()
            ctx.progress("looking", number / len(candidates))
            picture = vision.picture(ctx.case_id, candidate)
            share = max(MIN_PICTURE_SECONDS, ctx.remaining() / (len(candidates) - number))
            observation = client.observe(picture, candidate.kind, candidate.facts, min(share, ctx.remaining()))
            if observation is not None:
                vision.store(attachment, candidate, observation)
                done += 1
        state = "done" if done == len(candidates) else ("partial" if done else "unavailable")
        vision.set_state(attachment, state)
        return {"state": state, "pictures": len(candidates), "read": done}

    def on_failure(job, payload, code) -> None:
        attachment = runtime.attachments.get(job.case_id, payload["attachment_id"])
        if attachment is not None:
            vision.set_state(attachment, "unavailable")

    return JobSpec(
        resource="llm",
        handler=run,
        timeout_s=lambda payload: runtime.settings.timeout_imaging_assist_s,
        max_attempts=1,
        on_failure=on_failure,
    )
