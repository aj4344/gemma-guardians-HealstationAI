"""Nearest-facility search over the facility list (CASE-06, CASE-07)."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass

from healstation.facilities.dataset import DEPARTMENTS, Dataset, Facility

EARTH_RADIUS_KM = 6371.0088

#: What users and the interface call a specialty, mapped to the department a facility lists.
SPECIALTY_ALIASES: dict[str, str] = {
    "cardiologist": "cardiology",
    "cardiology": "cardiology",
    "heart": "cardiology",
    "dermatologist": "dermatology",
    "dermatology": "dermatology",
    "skin": "dermatology",
    "endocrinologist": "endocrinology",
    "endocrinology": "endocrinology",
    "diabetes": "endocrinology",
    "ent": "ent",
    "otolaryngologist": "ent",
    "general": "general_medicine",
    "general medicine": "general_medicine",
    "general physician": "general_medicine",
    "physician": "general_medicine",
    "gynecologist": "gynecology",
    "gynaecologist": "gynecology",
    "gynecology": "gynecology",
    "gynaecology": "gynecology",
    "obstetrics": "gynecology",
    "nephrologist": "nephrology",
    "nephrology": "nephrology",
    "kidney": "nephrology",
    "neurologist": "neurology",
    "neurology": "neurology",
    "ophthalmologist": "ophthalmology",
    "ophthalmology": "ophthalmology",
    "eye": "ophthalmology",
    "orthopedic": "orthopedics",
    "orthopedics": "orthopedics",
    "orthopaedic": "orthopedics",
    "orthopaedics": "orthopedics",
    "bone": "orthopedics",
    "pediatrician": "pediatrics",
    "paediatrician": "pediatrics",
    "pediatrics": "pediatrics",
    "paediatrics": "pediatrics",
    "psychiatrist": "psychiatry",
    "psychiatry": "psychiatry",
    "pulmonologist": "pulmonology",
    "pulmonology": "pulmonology",
    "chest": "pulmonology",
    "urologist": "urology",
    "urology": "urology",
    "vascular": "vascular_surgery",
    "vascular surgeon": "vascular_surgery",
    "vascular surgery": "vascular_surgery",
}
assert set(SPECIALTY_ALIASES.values()) <= set(DEPARTMENTS)

_WORDS = re.compile(r"[^a-z ]+")


def department_for(specialty: str | None) -> str | None:
    """The department a free-text specialty means, or ``None`` when it is not one the list knows."""
    if not specialty:
        return None
    cleaned = " ".join(_WORDS.sub(" ", specialty.lower()).split())
    return SPECIALTY_ALIASES.get(cleaned)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Straight-line distance between two points on the Earth, in kilometres."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


@dataclass(frozen=True)
class Hit:
    facility: Facility
    distance_km: float


def nearby(
    dataset: Dataset,
    latitude: float,
    longitude: float,
    radius_km: float,
    *,
    department: str | None = None,
    emergency_only: bool = False,
    facilities: Iterable[Facility] | None = None,
) -> list[Hit]:
    """Facilities within ``radius_km`` of a point, nearest first.

    ``emergency_only`` keeps a facility only when the list says it has an emergency room: *not known* is left out,
    because a patient must not be sent to a place nobody has said can receive them. ``department`` keeps a facility
    only when it lists that department, for the same reason.
    """
    hits: list[Hit] = []
    for facility in dataset.facilities if facilities is None else facilities:
        if emergency_only and facility.emergency is not True:
            continue
        if department is not None and department not in facility.departments:
            continue
        distance = haversine_km(latitude, longitude, facility.latitude, facility.longitude)
        if distance <= radius_km:
            hits.append(Hit(facility, distance))
    hits.sort(key=lambda hit: (hit.distance_km, hit.facility.name.lower(), hit.facility.id))
    return hits
