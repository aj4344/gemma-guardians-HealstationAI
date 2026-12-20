"""Version 2 HTTP API: cases, streaming uploads, jobs (PRD §6.11)."""

from fastapi import APIRouter

from healstation.api.v2 import (
    admin,
    assess,
    assist,
    attachments,
    auth,
    cases,
    consent,
    firstaid,
    followups,
    health,
    imaging,
    jobs,
    metrics,
    quality,
    referral,
    reports,
    transcriptions,
)

router = APIRouter()
router.include_router(health.router)
router.include_router(metrics.router)
router.include_router(auth.router)
router.include_router(admin.router)
router.include_router(quality.router)
router.include_router(cases.router)
router.include_router(consent.router)
router.include_router(attachments.router)
router.include_router(imaging.router)
router.include_router(assist.router)
router.include_router(assess.router)
router.include_router(referral.router)
router.include_router(firstaid.router)
router.include_router(followups.router)
router.include_router(reports.router)
router.include_router(jobs.router)
router.include_router(transcriptions.router)
