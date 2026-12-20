"""The full-assessment job (resource: llm)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from config import LOCAL_GEMMA_MODEL, LOCAL_GEMMA_NUM_CTX, LOCAL_GEMMA_NUM_PREDICT
from healstation import __version__
from healstation.fusion import conflicts as fusion_conflicts
from healstation.fusion import context as fusion
from healstation.jobs.queue import JobContext, JobSpec, payload_strings
from healstation.labs import critical
from healstation.speech import response_audio
from healstation.triage import fast_path as fast_rules
from healstation.triage import guardrails, model_health, pipeline, schema, toxin
from healstation.triage.fast_path import max_urgency
from healstation.triage.prompts import GEMMA_SYSTEM_PROMPT, PROMPT_VERSION
from healstation.triage.vitals import format_vitals_for_prompt
from healstation.vision import flags as image_flags
from healstation.vision import prompts as vision_prompts
from healstation.vision import schema as vision_schema

if TYPE_CHECKING:
    from healstation.runtime import Runtime


def versions() -> dict[str, Any]:
    """What produced an assessment (QA-06)."""
    return {
        "app": __version__,
        "prompt": PROMPT_VERSION,
        "output_schema": schema.SCHEMA_VERSION,
        "rules": {
            "red_flags": guardrails.RULES_VERSION,
            "toxin": toxin.RULES_VERSION,
            "critical_labs": critical.table_version(),
            "image_flags": image_flags.RULES_VERSION,
        },
        "imaging_assist": {
            "prompt": vision_prompts.PROMPT_VERSION,
            "schema": vision_schema.SCHEMA_VERSION,
        },
        "model": {"tag": LOCAL_GEMMA_MODEL, "digest": (model_health.last() or {}).get("digest")},
    }


def merge_reasons(fast_path: dict, outcome: pipeline.TriageOutcome, symptom_sources: list[str]) -> list[dict]:
    """The rules' reasons first (they cite their own inputs), then the assessment's, without repeats (FUS-03)."""
    origin = {
        "local_gemma": ["model"],
        "local_gemma_low_confidence": ["model"],
        "toxin_fast_lane": symptom_sources,
        "red_flag_guardrail": symptom_sources,
    }.get(outcome.triage_source, ["rules"])
    merged: list[dict] = []
    seen: set[str] = set()
    for item in [
        *(fast_path.get("reasons") or []),
        *({"text": r, "sources": origin} for r in outcome.triage_data["reasons"]),
    ]:
        if item["text"] not in seen:
            seen.add(item["text"])
            merged.append(item)
    return merged


def _with_escalation_alert(text: str, fast_path: dict, triage_urgency: str, language: str) -> str:
    """The explanation must not contradict the urgency. When a critical report value raised the result to HIGH
    but the assessment's own text says otherwise, the emergency alert goes first (the pipeline already does this
    for symptoms and vitals, which it can see; it cannot see reports)."""
    if (
        fast_path.get("urgency") != "high"
        or triage_urgency == "high"
        or "critical_labs" not in fast_path.get("rules_fired", [])
    ):
        return text
    flag = {"apply_guardrail": True, "matched_categories": ["critical_labs"], "confidence": 0.95}
    alert = guardrails.compose_guardrail_response_text(flag, {"urgency": "high"}, language)
    return f"{alert}\n\n{text}"


def build_result(
    outcome: pipeline.TriageOutcome,
    fast_path: dict,
    *,
    model_status: str,
    symptom_sources: list[str] | None = None,
    context: dict | None = None,
    language: str = "en",
    symptoms: str = "",
) -> dict[str, Any]:
    triage = outcome.triage_data
    # INV-2: whatever any rule decided is the floor; the assessment can only raise it.
    urgency = max_urgency(fast_path.get("urgency"), triage["urgency"])
    reasons = merge_reasons(fast_path, outcome, symptom_sources or ["typed"])
    # FUS-04: say which two sources disagreed. The urgency above is already the higher of them.
    conflicts = [
        c.public(language) for c in fusion_conflicts.against_evidence(symptoms, {**fast_path, "urgency": urgency})
    ]
    return {
        "urgency": urgency,
        "conflict": bool(conflicts),
        "conflicts": conflicts,
        "reasons": reasons,
        "actions": triage["actions"],
        "specialist": triage["specialist"],
        "confidence": triage["confidence"],
        "triage_source": outcome.triage_source,
        "doctor_response": _with_escalation_alert(outcome.doctor_text, fast_path, triage["urgency"], language),
        "emergency_action_block": outcome.emergency_action_block or fast_path.get("emergency_action_block"),
        "fast_path_urgency": fast_path.get("urgency"),
        "model_status": model_status,
        "context": context or {"sources": list(symptom_sources or ["typed"]), "truncated": []},
        "context_truncated": (context or {}).get("truncated", []),
        "versions": versions(),
    }


def current_model_state() -> str:
    """ready | offline | model_missing | disabled — answered from a short-lived cache, within about 1.5 s (RES-07)."""
    try:
        return model_health.check()["state"]
    except Exception:
        return "offline"


_model_state = current_model_state  # the job calls this name; tests replace it


MODEL_STATUS_OF_STATE = {"offline": "unavailable", "model_missing": "unavailable", "disabled": "disabled"}


def _model_status(outcome: pipeline.TriageOutcome) -> str:
    if not outcome.model_attempted:
        return "not_needed"
    return (
        "used"
        if outcome.triage_source in {"local_gemma", "local_gemma_low_confidence"}
        else ("declined" if outcome.model_responded else "unavailable")
    )


def _model_budget(payload: dict, vitals_text: str) -> int:
    """Tokens left for report findings: the window, minus the instructions, the symptoms the worker typed,
    the vitals and room for the model's own answer (RES-08)."""
    answer = min(LOCAL_GEMMA_NUM_PREDICT, LOCAL_GEMMA_NUM_CTX // 2)
    fixed = sum(fusion.estimate_tokens(text) for text in (GEMMA_SYSTEM_PROMPT, payload["symptoms"], vitals_text))
    return max(0, LOCAL_GEMMA_NUM_CTX - fixed - answer - 100)


def _context_for_model(runtime: Runtime, case_id: str, payload: dict, fast: dict, sources: list[str]):
    """``(text for the prompt or None, what the context held and what did not fit)``."""
    vitals = payload["vitals"]
    vitals_text = format_vitals_for_prompt(
        *(vitals.get(name) for name in ("heart_rate", "bp_systolic", "bp_diastolic", "spo2", "temperature"))
    )
    context = fusion.build_context(
        symptoms=payload["symptoms"],
        symptom_sources=sources,
        vitals_text=vitals_text or "",
        language=payload["language"],
        age=payload.get("age"),
        sex=payload.get("sex"),
        fast_path=fast,
        reports=runtime.labs.reports(case_id),
        max_age_days=runtime.settings.lab_result_max_age_days,
        picture_notes=runtime.vision.observations(case_id),
    )
    if not any(item.kind in {"labs_abnormal", "documents", "labs_normal", "images"} for item in context.items):
        return None, {"sources": context.sources(), "truncated": []}
    budget = _model_budget(payload, vitals_text or "")
    kept, dropped = fusion.fit(context, budget)
    summary = {
        "sources": context.sources(),
        "included": sorted({item.kind for item in kept}),
        "truncated": dropped,
        "budget_tokens": budget,
    }
    return fusion.render(kept), summary


def _fast_path_now(runtime: Runtime, case_id: str, payload: dict, sources: list[str]) -> dict:
    """The safety rules again at job time: a report that finished reading after the request was made can
    only raise the result (INV-2), so the higher of the two is used."""
    earlier = payload["fast_path"]
    later = fast_rules.evaluate(
        payload["symptoms"],
        payload["language"],
        payload["vitals"],
        lab_findings=runtime.labs.critical_findings(case_id),
        symptom_sources=sources,
        image_findings=runtime.vision.escalations(case_id),
    )
    rank = fast_rules.URGENCY_RANK
    return later if rank[later["urgency"]] >= rank[earlier["urgency"]] else earlier


def assessment_spec(runtime: Runtime) -> JobSpec:
    def run(ctx: JobContext) -> dict:
        p = ctx.payload
        common = {
            "age": p.get("age"),
            "gender": p.get("sex"),
            **{name: p["vitals"].get(name) for name in pipeline.VITAL_NAMES},
            "respiratory_rate": p["vitals"].get("respiratory_rate"),
        }
        ctx.progress("rules", 0.1)
        model_state = _model_state()  # RES-07: a model that is not there is not waited for
        sources = p.get("symptom_sources") or ["typed"]
        fast = _fast_path_now(runtime, ctx.case_id, p, sources)
        rules_only = pipeline.assess_symptoms(p["symptoms"], p["language"], **common, use_model=False)
        documents, context = _context_for_model(runtime, ctx.case_id, p, fast, sources)
        ctx.save_partial(
            build_result(
                rules_only,
                fast,
                model_status="pending" if model_state == "ready" else MODEL_STATUS_OF_STATE[model_state],
                symptom_sources=sources,
                context=context,
                language=p["language"],
                symptoms=p["symptoms"],
            )
        )
        ctx.check()

        if model_state == "ready":
            ctx.progress("assessing", 0.3)
            outcome = pipeline.assess_symptoms(
                p["symptoms"],
                p["language"],
                **common,
                use_model=True,
                model_timeout=max(1.0, ctx.remaining()),
                documents=documents,
            )
            model_status = _model_status(outcome)
        else:
            outcome, model_status = rules_only, MODEL_STATUS_OF_STATE[model_state]
        ctx.check()
        result = build_result(
            outcome,
            fast,
            model_status=model_status,
            symptom_sources=sources,
            context=context,
            language=p["language"],
            symptoms=p["symptoms"],
        )
        result["model_state"] = model_state

        # TTS-01/02: a device that can speak the reply itself asks for no server audio ("none"); otherwise it is
        # synthesized into a private temporary directory and kept only sealed under the case's key.
        if response_audio.LOCAL_TTS_ENABLED and p.get("speech", "server") == "server":
            ctx.progress("speaking", 0.9)
            audio = response_audio.synthesize(result["doctor_response"], p["language"])
            if audio:
                runtime.spoken.put(ctx.case_id, p["assessment_id"], audio)
                result["audio_url"] = f"/api/v2/cases/{ctx.case_id}/assessments/{p['assessment_id']}/speech"
            else:
                result["audio_url"] = None
        ctx.check()
        runtime.assessments.complete(ctx.case_id, p["assessment_id"], result)
        return result

    def on_failure(job, payload, code) -> None:
        # Keep whatever partial result exists (RES-04): normally the rules-based assessment.
        partial = runtime.queue.result(job)
        if partial:
            runtime.assessments.complete(job.case_id, payload["assessment_id"], {**partial, "ended": code})

    return JobSpec(
        resource="llm",
        handler=run,
        timeout_s=lambda payload: runtime.settings.timeout_llm_s,
        max_attempts=2,
        sensitive=payload_strings("symptoms"),
        on_failure=on_failure,
    )
