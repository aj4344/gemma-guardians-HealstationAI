"""
Poison and toxic-exposure detector, shared by every screen.
"""

import re
from typing import Any, Dict, List

from .constants import TOXIN_FAST_LANE_KEYWORDS
from .red_flags import UNCERTAINTY_MARKERS, detect_red_flags
from .text_rules import current_complaint, has_term, normalize_text

# "I took 30 sleeping tablets": a count of ten or more is an overdose risk
_MANY_PILLS = re.compile(
    r"\b(?:took|taken|swallowed|ate|had)\s+(?:about\s+|around\s+|nearly\s+)?[1-9]\d+\s+"
    r"(?!mg|ml|mcg)(?:\w+\s+)?(?:pills?|tablets?|capsules?)\b"
)


def evaluate_toxins(patient_text: Any) -> Dict[str, Any]:
    """Detect toxin/poison exposure early and conservatively."""
    text = current_complaint(patient_text)
    category_matches: Dict[str, List[str]] = {}

    for category, keywords in TOXIN_FAST_LANE_KEYWORDS.items():
        seen: List[str] = []
        for keyword in keywords:
            if has_term(text, keyword) and keyword not in seen:
                seen.append(keyword)
        if seen:
            category_matches[category] = seen

    # Wording the list misses, such as "vish pyayle" or poison signs after spraying
    for evidence in detect_red_flags(patient_text)["matched_keywords"].get("poisoning", []):
        category_matches.setdefault("ingestion", []).append(evidence)

    many_pills = _MANY_PILLS.search(text)
    if many_pills:
        category_matches.setdefault("ingestion", []).append(many_pills.group(0))

    matched_categories = list(category_matches.keys())
    total_matches = sum(len(values) for values in category_matches.values())
    has_uncertainty = any(has_term(normalize_text(patient_text), marker) for marker in UNCERTAINTY_MARKERS)

    apply_fast_lane = bool(total_matches >= 1)
    ambiguous = bool(apply_fast_lane and has_uncertainty)
    confidence = 0.95 if total_matches >= 2 else 0.82 if total_matches == 1 else 0.0
    if ambiguous:
        confidence = max(confidence, 0.78)

    reasons = []
    for category in matched_categories:
        sample = ", ".join(category_matches[category][:4])
        reasons.append(f"Toxin exposure indicators detected in {category}: {sample}.")
    if ambiguous:
        reasons.append("Exposure is uncertain but potentially toxic; conservative poison emergency guidance applied.")

    return {
        "apply_fast_lane": apply_fast_lane,
        "ambiguous": ambiguous,
        "confidence": confidence,
        "matched_categories": matched_categories,
        "matched_keywords": category_matches,
        "reasons": reasons,
    }
