"""
Vital-sign parsing, unit conversion, plausibility checks and NEWS2 scoring.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from .models import VitalSigns

# field: (lowest plausible, highest plausible, VitalSigns minimum, VitalSigns maximum)
# A plausible reading beyond the model's range is clamped. Those limits lie deep
# inside the critical zone, so clamping never hides an emergency.
_LIMITS = {
    "heart_rate": (10, 350, 30, 250),
    "bp_systolic": (30, 320, 50, 250),
    "bp_diastolic": (10, 220, 30, 150),
    "spo2": (30, 100, 50, 100),
    "temperature": (25.0, 45.0, 34.0, 43.0),
    "respiratory_rate": (1, 90, 5, 60),
}
_MODEL_FIELD = {
    "heart_rate": "heart_rate",
    "bp_systolic": "blood_pressure_systolic",
    "bp_diastolic": "blood_pressure_diastolic",
    "spo2": "oxygen_saturation",
    "temperature": "temperature_celsius",
    "respiratory_rate": "respiratory_rate",
}
VITAL_FIELDS = tuple(_LIMITS)

_SEP = r"\s*(?:[:=\-]|is|of|was)?\s*"
_BP_RE = re.compile(
    rf"(?:\bb\.?p\.?|blood\s*pressure|रक्तचाप|रक्तदाब|बीपी){_SEP}(\d{{2,3}})\s*(?:/|over|by)\s*(\d{{2,3}})",
    re.IGNORECASE,
)
_NUMBER_RE = {
    "heart_rate": rf"(?:heart\s*rate|pulse(?:\s*rate)?|\bhr|नाड़ी){_SEP}(\d{{2,3}})",
    "spo2": rf"(?:oxygen(?:\s*(?:saturation|level))?|\bsp[o0]2|\bo2(?:\s*sat)?|ऑक्सीजन){_SEP}(\d{{2,3}})",
    "respiratory_rate": rf"(?:respirat(?:ory|ion)\s*rate|breathing\s*rate|\brr){_SEP}(\d{{1,2}})",
}
_TEMPERATURE_RE = re.compile(
    rf"(?:\btemp(?:erature)?|तापमान){_SEP}(\d{{2,3}}(?:\.\d+)?)\s*(?:°|degrees?)?\s*([cf])?(?![a-z])",
    re.IGNORECASE,
)


def temperature_to_celsius(value: float, unit: Optional[str] = None) -> float:
    """Convert to Celsius. Without a unit, 85 and above can only be Fahrenheit."""
    letter = str(unit or "").strip().upper()[:1]
    if letter == "F" or (not letter and value >= 85):
        return round((value - 32) * 5 / 9, 1)
    return value


def parse_vital_signs(text: Any) -> Dict[str, Optional[float]]:
    """Read vital signs written in free text, e.g. "BP: 140/90, Temp: 101°F"."""
    vitals: Dict[str, Optional[float]] = {field: None for field in VITAL_FIELDS}
    source = str(text or "")

    bp = _BP_RE.search(source)
    if bp:
        vitals["bp_systolic"], vitals["bp_diastolic"] = int(bp.group(1)), int(bp.group(2))

    for field, pattern in _NUMBER_RE.items():
        match = re.search(pattern, source, re.IGNORECASE)
        if match:
            vitals[field] = int(match.group(1))

    temperature = _TEMPERATURE_RE.search(source)
    if temperature:
        vitals["temperature"] = temperature_to_celsius(float(temperature.group(1)), temperature.group(2))
    return vitals


def check_vital_signs(values: Dict[str, Any]) -> Tuple[Dict[str, Optional[float]], List[str]]:
    """
    Split readings into usable ones and impossible ones (typing or unit errors).
    Returns (usable values, names of rejected fields).
    """
    usable: Dict[str, Optional[float]] = {field: None for field in VITAL_FIELDS}
    rejected: List[str] = []
    for field in VITAL_FIELDS:
        raw = values.get(field)
        if raw is None:
            continue
        low, high, _, _ = _LIMITS[field]
        if low <= raw <= high:
            usable[field] = round(float(raw), 1) if field == "temperature" else int(round(raw))
        else:
            rejected.append(field)

    systolic, diastolic = usable["bp_systolic"], usable["bp_diastolic"]
    if systolic is not None and diastolic is not None and diastolic >= systolic:
        usable["bp_systolic"] = usable["bp_diastolic"] = None
        rejected.extend(["bp_systolic", "bp_diastolic"])
    return usable, rejected


def to_vital_signs(usable: Dict[str, Optional[float]]) -> Optional[VitalSigns]:
    """Build the validated model, or None when there is no usable reading."""
    fields = {}
    for field in VITAL_FIELDS:
        value = usable.get(field)
        if value is not None:
            _, _, minimum, maximum = _LIMITS[field]
            fields[_MODEL_FIELD[field]] = min(max(value, minimum), maximum)
    return VitalSigns(**fields) if fields else None


def news2_points(vitals: VitalSigns) -> Dict[str, int]:
    """
    NEWS2 points per recorded vital sign (Royal College of Physicians, 2017,
    SpO2 scale 1). Consciousness and oxygen therapy are not collected by the app
    and missing readings score nothing, so the total is a MINIMUM: it may be used
    to raise urgency, never to reassure.
    """
    points: Dict[str, int] = {}

    rr = vitals.respiratory_rate
    if rr is not None:
        points["respiratory_rate"] = 3 if rr <= 8 else 1 if rr <= 11 else 0 if rr <= 20 else 2 if rr <= 24 else 3

    spo2 = vitals.oxygen_saturation
    if spo2 is not None:
        points["oxygen_saturation"] = 3 if spo2 <= 91 else 2 if spo2 <= 93 else 1 if spo2 <= 95 else 0

    sbp = vitals.blood_pressure_systolic
    if sbp is not None:
        points["blood_pressure_systolic"] = 3 if sbp <= 90 else 2 if sbp <= 100 else 1 if sbp <= 110 else 0 if sbp <= 219 else 3

    hr = vitals.heart_rate
    if hr is not None:
        points["heart_rate"] = 3 if hr <= 40 else 1 if hr <= 50 else 0 if hr <= 90 else 1 if hr <= 110 else 2 if hr <= 130 else 3

    temp = vitals.temperature_celsius
    if temp is not None:
        points["temperature_celsius"] = 3 if temp <= 35.0 else 1 if temp <= 36.0 else 0 if temp <= 38.0 else 1 if temp <= 39.0 else 2

    return points
