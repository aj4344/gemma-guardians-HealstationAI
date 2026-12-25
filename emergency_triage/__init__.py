"""
Emergency Triage Module
======================
Rule-based urgency scoring and an offline hospital list for HealStation AI.
The scores are simplified and have not been clinically validated.

This module provides:
- A score inspired by HEART for chest pain (no ECG or troponin)
- A stroke check inspired by BE-FAST
- Trauma severity scoring
- 5-level triage classification
- Nearest hospitals from a hand-typed offline list
"""

from .models import (
    VitalSigns,
    EmergencyTriageRequest,
    HeartScore,
    BeFastScore,
    TraumaScore,
    EmergencyScores,
    TriageLevel,
    EmergencyHospital,
    TriageResponse,
    HospitalSearchRequest,
    EmergencyAction
)

from .constants import (
    TRIAGE_LEVELS,
    CRITICAL_KEYWORDS,
    EMERGENCY_KEYWORDS,
    URGENT_KEYWORDS,
    HEART_SCORE_CONFIG,
    BEFAST_KEYWORDS,
    TRAUMA_KEYWORDS,
    EMERGENCY_NUMBERS,
    TOXIN_FAST_LANE_KEYWORDS
)

from .triage_service import TriageService
from .emergency_classifier import EmergencyClassifier
from .hospital_routing_service import HospitalRoutingService

__all__ = [
    # Models
    'VitalSigns',
    'EmergencyTriageRequest',
    'HeartScore',
    'BeFastScore', 
    'TraumaScore',
    'EmergencyScores',
    'TriageLevel',
    'EmergencyHospital',
    'TriageResponse',
    'HospitalSearchRequest',
    'EmergencyAction',
    
    # Constants
    'TRIAGE_LEVELS',
    'CRITICAL_KEYWORDS',
    'EMERGENCY_KEYWORDS',
    'URGENT_KEYWORDS',
    'EMERGENCY_NUMBERS',
    'TOXIN_FAST_LANE_KEYWORDS',
    
    # Services
    'TriageService',
    'EmergencyClassifier',
    'HospitalRoutingService'
]
