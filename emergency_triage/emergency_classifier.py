"""
Emergency Classifier
====================
Master classification logic that combines all scoring methods
to determine overall triage level and recommendations.
"""

from typing import Optional, List, Dict, Any
from datetime import datetime

from .models import (
    EmergencyTriageRequest, TriageResponse, EmergencyScores,
    EmergencyAction, TriageLevel, VitalSigns
)
from .constants import (
    TRIAGE_LEVELS, EMERGENCY_SPECIALIST_MAPPING, EMERGENCY_NUMBERS
)
from .detector import NOT_UNDERSTOOD_TEXT, assess
from .text_rules import current_complaint
from .triage_service import TriageService
from .vitals import check_vital_signs, parse_vital_signs, to_vital_signs

# Warning signs that decide where to send the patient when no score does.
_TYPE_BY_SIGN = (
    ("stroke", "stroke"), ("heart_attack", "cardiac"), ("cardiac", "cardiac"),
    ("pregnancy_danger", "obstetric"), ("self_harm", "psychiatric"), ("trauma", "trauma"),
    ("head_injury", "trauma"), ("breathing_distress", "respiratory"), ("airway_burn", "respiratory"),
    ("infant_danger", "pediatric"),
)
# A sub-score must never call an emergency "low risk".
_SCORE_DOES_NOT_APPLY = "This score does not cover the reason for this result. Follow the action shown above."
_OVERALL_FLOOR = {1: (8, "CRITICAL"), 2: (6, "HIGH"), 3: (4, "MODERATE")}


class EmergencyClassifier:
    """
    Master emergency classification service.
    Combines keyword detection, scoring algorithms, and optional AI analysis
    to determine triage level and generate recommendations.
    """
    
    def __init__(self):
        self.triage_service = TriageService()
    
    def classify(
        self,
        request: EmergencyTriageRequest
    ) -> TriageResponse:
        """
        Perform complete emergency classification.
        
        Two sets of rules are used and the more severe result wins:
        1. The shared warning-sign and keyword detector
        2. Simplified scores, including vital signs
        
        Args:
            request: EmergencyTriageRequest with symptoms and optional data
            
        Returns:
            Complete TriageResponse with level, scores, and recommendations
        """
        symptoms = request.symptoms
        
        found = assess(symptoms)

        vital_signs = request.vital_signs
        if vital_signs is None:
            # Readings typed into the description count too
            vital_signs = to_vital_signs(check_vital_signs(parse_vital_signs(symptoms))[0])

        scores = self.triage_service.calculate_all_scores(
            symptoms=symptoms,
            age=request.age,
            vital_signs=vital_signs,
            medical_history=request.medical_history
        )

        # The more severe (lower number) wins: over-triage is safer than under-triage
        final_level = min(found.level, self._score_to_level(scores))
        self._remove_contradictions(scores, final_level)

        # Determine emergency type
        emergency_type = self._determine_emergency_type(scores, symptoms, found.categories)

        # Detect conditions
        detected_conditions = self._detect_conditions(scores, found.categories)
        
        # Get triage level config
        level_config = TRIAGE_LEVELS[final_level]
        
        # Determine if 108 should be called
        call_108 = final_level <= 2 or level_config["call_108"]
        
        # Determine time sensitivity
        time_sensitivity = self._determine_time_sensitivity(final_level)
        
        # Generate actions
        unread = not found.understood and final_level == 3
        primary_action = self._generate_primary_action(
            final_level, emergency_type, call_108, request.language
        )
        if unread:
            primary_action = primary_action.model_copy(update={
                "action_text": NOT_UNDERSTOOD_TEXT["en"],
                "action_text_hindi": NOT_UNDERSTOOD_TEXT["hi"],
                "action_text_marathi": NOT_UNDERSTOOD_TEXT["mr"],
            })
        secondary_actions = self._generate_secondary_actions(
            final_level, emergency_type, request.language
        )
        
        # Generate specialist recommendation
        specialist = self._get_specialist_recommendation(emergency_type)
        
        # Generate preliminary assessment text
        assessment = self._generate_assessment(
            scores, detected_conditions, final_level, request.language
        )
        
        if unread:
            assessment = NOT_UNDERSTOOD_TEXT.get(request.language, NOT_UNDERSTOOD_TEXT["en"])

        matched_rules = [sign.replace("_", " ") for sign in found.categories] + found.evidence

        # Calculate confidence
        confidence = self._calculate_confidence(scores, request)
        
        return TriageResponse(
            triage_level=final_level,
            triage_level_name=TriageLevel(level_config["name"]),
            triage_color=level_config["color"],
            scores=scores,
            emergency_type=emergency_type,
            detected_conditions=detected_conditions,
            call_108=call_108,
            time_sensitivity=time_sensitivity,
            primary_action=primary_action,
            secondary_actions=secondary_actions,
            hospitals=[],  # Will be filled by hospital routing service
            nearest_capable_hospital=None,
            specialist_recommendation=specialist,
            preliminary_assessment=assessment,
            assessed_at=datetime.now(),
            confidence=confidence,
            matched_rules=list(dict.fromkeys(matched_rules)),
            understood=found.understood
        )

    def _remove_contradictions(self, scores: EmergencyScores, level: int) -> None:
        """Keep the score cards from reassuring when the result is urgent or worse."""
        if level > 3:
            return
        for score in (scores.heart_score, scores.befast_score, scores.trauma_score):
            if score and score.risk_level == "LOW":
                score.risk_level = "NOT_APPLICABLE"
                score.recommendation = _SCORE_DOES_NOT_APPLY
        floor, label = _OVERALL_FLOOR[level]
        if scores.overall_score < floor:
            scores.overall_score, scores.overall_risk_level = floor, label

    def _score_to_level(self, scores: EmergencyScores) -> int:
        """Convert overall score to triage level"""
        overall = scores.overall_score
        
        # Check for specific critical conditions first
        if scores.befast_score and scores.befast_score.is_stroke_likely:
            return 1  # Stroke is always critical
        
        if scores.heart_score and scores.heart_score.risk_level == "HIGH":
            return 1  # High cardiac risk is critical
        
        if scores.trauma_score and scores.trauma_score.risk_level == "CRITICAL":
            return 1
        
        if scores.vitals_concern_level == "critical":
            return 1
        
        # Score-based classification
        if overall >= 8:
            return 1  # Critical
        elif overall >= 6:
            return 2  # Emergency
        elif overall >= 4:
            return 3  # Urgent
        elif overall >= 2:
            return 4  # Standard
        else:
            return 5  # Self-care
    
    def _determine_emergency_type(
        self,
        scores: EmergencyScores,
        symptoms: str,
        signs: List[str]
    ) -> Optional[str]:
        """Determine the primary emergency type"""
        symptoms_lower = current_complaint(symptoms)
        
        # Check stroke first (time-critical)
        if scores.is_stroke_concern:
            return "stroke"
        
        # Check cardiac
        if scores.is_cardiac_concern:
            return "cardiac"
        
        # Check trauma
        if scores.is_trauma_concern:
            return "trauma"
        
        # Check respiratory
        if scores.is_respiratory_concern:
            return "respiratory"
        
        for sign, emergency_type in _TYPE_BY_SIGN:
            if sign in signs:
                return emergency_type

        # Check for other emergencies based on keywords
        if any(kw in symptoms_lower for kw in ["pregnant", "pregnancy", "labor", "baby coming"]):
            return "obstetric"
        
        if any(kw in symptoms_lower for kw in ["child", "infant", "baby", "pediatric"]):
            return "pediatric"
        
        if any(kw in symptoms_lower for kw in ["suicidal", "self harm", "suicide", "kill myself"]):
            return "psychiatric"
        
        # General emergency
        if scores.overall_score >= 5:
            return "general"
        
        return None
    
    def _detect_conditions(
        self,
        scores: EmergencyScores,
        signs: List[str]
    ) -> List[str]:
        """Compile list of detected conditions"""
        conditions = [f"Warning sign: {sign.replace('_', ' ')}" for sign in signs]
        
        if scores.is_cardiac_concern:
            conditions.append("Potential cardiac event")
        
        if scores.is_stroke_concern:
            conditions.append("Possible stroke (BE-FAST positive)")
        
        if scores.is_trauma_concern:
            conditions.append("Significant trauma")
        
        if scores.is_respiratory_concern:
            conditions.append("Respiratory distress")
        
        if scores.vitals_concern_level == "critical":
            conditions.append("Critical vital signs")
        elif scores.vitals_concern_level in ("concerning", "abnormal"):
            conditions.append("Abnormal vital signs")
        
        # Add specific symptoms detected
        if scores.heart_score and scores.heart_score.symptoms_detected:
            for s in scores.heart_score.symptoms_detected[:3]:
                conditions.append(f"Cardiac indicator: {s}")
        
        if scores.befast_score and scores.befast_score.symptoms_detected:
            for s in scores.befast_score.symptoms_detected[:3]:
                conditions.append(f"Stroke indicator: {s}")
        
        return conditions[:10]  # Limit to top 10
    
    def _determine_time_sensitivity(self, level: int) -> str:
        """Determine time sensitivity based on triage level"""
        if level == 1:
            return "immediate"
        elif level == 2:
            return "within_10_minutes"
        elif level == 3:
            return "within_1_hour"
        elif level == 4:
            return "within_24_hours"
        else:
            return "scheduled"
    
    def _generate_primary_action(
        self,
        level: int,
        emergency_type: Optional[str],
        call_108: bool,
        language: str
    ) -> EmergencyAction:
        """Generate primary action recommendation dynamically from level configuration."""
        level_config = TRIAGE_LEVELS[level]
        action_key = "action"
        action_key_hindi = "action_hindi"
        action_key_marathi = "action_marathi"

        if call_108:
            return EmergencyAction(
                action_type="call_108",
                action_text=level_config.get(action_key, "Call emergency services immediately"),
                action_text_hindi=level_config.get(action_key_hindi, "तुरंत आपातकालीन सेवाओं को कॉल करें"),
                action_text_marathi=level_config.get(action_key_marathi, "लगेच आपत्कालीन सेवांना कॉल करा"),
                urgency="immediate",
                icon=level_config.get("icon", ""),
                call_number=EMERGENCY_NUMBERS["ambulance"]
            )
        return EmergencyAction(
            action_type=level_config.get("name", "standard"),
            action_text=level_config.get(action_key, "Follow appropriate care pathway"),
            action_text_hindi=level_config.get(action_key_hindi, "उचित देखभाल मार्ग का पालन करें"),
            action_text_marathi=level_config.get(action_key_marathi, "योग्य काळजी मार्गाचे पालन करा"),
            urgency=level_config.get("name", "standard"),
            icon=level_config.get("icon", "")
        )
    
    def _generate_secondary_actions(
        self,
        level: int,
        emergency_type: Optional[str],
        language: str
    ) -> List[EmergencyAction]:
        """Generate secondary action recommendations based on computed triage level and type."""
        actions = []
        if level <= 2:
            actions.append(EmergencyAction(
                action_type="find_er",
                action_text="Locate nearest emergency facility",
                action_text_hindi="निकटतम आपातकालीन सुविधा खोजें",
                action_text_marathi="जवळची आपत्कालीन सुविधा शोधा",
                urgency="immediate",
                icon=""
            ))
        if level <= 3:
            actions.append(EmergencyAction(
                action_type="call_112",
                action_text="Emergency Helpline: 112",
                action_text_hindi="आपातकालीन हेल्पलाइन: 112",
                action_text_marathi="आपत्कालीन हेल्पलाइन: 112",
                urgency="backup",
                icon="",
                call_number="112"
            ))
        if emergency_type == "psychiatric":
            actions.append(EmergencyAction(
                action_type="mental_health",
                action_text="Access mental health crisis support",
                action_text_hindi="मानसिक स्वास्थ्य संकट सहायता प्राप्त करें",
                action_text_marathi="मानसिक आरोग्य संकट समर्थन मिळवा",
                urgency="supportive",
                icon="",
                call_number=EMERGENCY_NUMBERS["mental_health"]
            ))
        return actions
    
    def _get_specialist_recommendation(self, emergency_type: Optional[str]) -> Optional[str]:
        """Get specialist recommendation based on emergency type"""
        if not emergency_type:
            return "General Physician"
        
        specialists = EMERGENCY_SPECIALIST_MAPPING.get(emergency_type, ["General Physician"])
        return specialists[0] if specialists else "Emergency Medicine"
    
    def _generate_assessment(
        self,
        scores: EmergencyScores,
        conditions: List[str],
        level: int,
        language: str
    ) -> str:
        """Generate preliminary assessment text from computed scores and conditions."""
        level_config = TRIAGE_LEVELS[level]
        lines = [f"Triage assessment: {level_config['display_name']} — {level_config['description']}."]
        if conditions:
            lines.append("Identified indicators: " + "; ".join(conditions[:5]) + ".")
        lines.append(f"Composite risk score: {scores.overall_score}/10 ({scores.overall_risk_level}).")
        if scores.heart_score and scores.is_cardiac_concern:
            lines.append(f"Cardiac component: {scores.heart_score.risk_level} (simplified HEART-inspired score {scores.heart_score.score}/{scores.heart_score.max_score}).")
        if scores.befast_score and scores.is_stroke_concern:
            lines.append(f"Neurological component: {scores.befast_score.risk_level} (simplified BE-FAST-inspired score {scores.befast_score.score}/{scores.befast_score.max_score}).")
        if scores.trauma_score and scores.is_trauma_concern:
            lines.append(f"Trauma component: {scores.trauma_score.risk_level} (severity score {scores.trauma_score.score}/{scores.trauma_score.max_score}).")
        lines.append(f"Recommended action: {level_config['action']}.")
        return " ".join(lines)
    
    def _calculate_confidence(
        self,
        scores: EmergencyScores,
        request: EmergencyTriageRequest
    ) -> float:
        """Calculate confidence from available data completeness and score clarity."""
        confidence = 0.55
        data_points = 0
        if request.age is not None:
            data_points += 1
        if request.vital_signs is not None:
            data_points += 2
        if request.medical_history:
            data_points += 1
        if request.symptom_duration:
            data_points += 1
        confidence += data_points * 0.05
        # High or low composite scores increase clarity
        if scores.overall_score >= 8 or scores.overall_score <= 2:
            confidence += 0.08
        return min(confidence, 0.95)
    
    def quick_classify(self, symptoms: str) -> Dict[str, Any]:
        """
        Quick rule-only classification.

        Returns:
            Dict with level, call_108, and basic message
        """
        found = assess(symptoms)
        level_config = TRIAGE_LEVELS[found.level]

        return {
            "triage_level": found.level,
            "triage_level_name": level_config["name"],
            "triage_color": level_config["color"],
            "call_108": level_config["call_108"],
            "action": level_config["action"] if found.understood else NOT_UNDERSTOOD_TEXT["en"],
            "matched_keywords": found.evidence[:5],
            "icon": level_config["icon"]
        }
