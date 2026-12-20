"""
Hospital Routing Service
========================
Find emergency-equipped hospitals from the facility list (healstation/facilities).
No network required: works fully offline.

What this service will not do (INV-8): call a facility verified when the list has not been checked, turn an
unknown capability into a "yes", send a patient to a place the list does not say has an emergency room, or
dispatch anything. The travel time it reports is a labelled estimate.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from healstation.facilities import Dataset, active_dataset
from healstation.facilities.eta import estimate_minutes, hour_in_india, label
from healstation.facilities.search import Hit, haversine_km, nearby

from .models import EmergencyHospital, HospitalSearchRequest

MAX_RESULTS = 20


class HospitalRoutingService:
    """Offline hospital routing for emergency triage, over the facility list in use."""

    def __init__(self, dataset: Dataset | None = None, *, clock: Callable[[], datetime] | None = None):
        # ``dataset`` is for tests and tools; the server reads the configured list each time it changes on disk.
        self._dataset = dataset
        self._clock = clock

    def dataset(self) -> Dataset:
        return self._dataset or active_dataset()

    async def find_emergency_hospitals(self, request: HospitalSearchRequest) -> list[EmergencyHospital]:
        """Facilities the list says have an emergency room, within the radius, best match first."""
        data = self.dataset()
        hour = hour_in_india(self._clock() if self._clock else None)
        hits = nearby(data, request.latitude, request.longitude, request.radius_km, emergency_only=True)
        hospitals = [self._to_hospital(data, hit, hour) for hit in hits]
        hospitals = self._score_and_sort(hospitals, request.required_capabilities)
        return hospitals[:MAX_RESULTS]

    @staticmethod
    def _to_hospital(data: Dataset, hit: Hit, hour: int) -> EmergencyHospital:
        facility = hit.facility
        minutes = estimate_minutes(hit.distance_km, hour)
        return EmergencyHospital(
            id=facility.id,
            name=facility.name,
            address=facility.address or "",
            latitude=facility.latitude,
            longitude=facility.longitude,
            phone=facility.phone,
            distance_km=round(hit.distance_km, 2),
            distance_text=f"{round(hit.distance_km, 1)} km",
            estimated_travel_minutes=minutes,
            estimated_travel_time=label(minutes),
            has_emergency_room=facility.emergency,
            has_icu=facility.icu,
            has_cardiac_care=facility.cardiac,
            has_stroke_unit=facility.stroke,
            has_trauma_center=facility.trauma,
            is_24x7=facility.is_24x7,
            operator_type=facility.operator_type,
            source=f"{data.meta.name} {data.meta.version}",
            verified=data.meta.verified,
            data_as_of=data.meta.as_of,
            verification_note=data.meta.note or None,
        )

    def _score_and_sort(
        self, hospitals: list[EmergencyHospital], required_capabilities: list[str]
    ) -> list[EmergencyHospital]:
        """Score hospitals by capability match and distance, then sort. Only a stated ``True`` earns points."""
        for hospital in hospitals:
            score = 0
            match_reasons = []

            if "emergency_room" in required_capabilities and hospital.has_emergency_room:
                score += 30
                match_reasons.append("Has ER")
            if "icu" in required_capabilities and hospital.has_icu:
                score += 20
                match_reasons.append("Has ICU")
            if "cardiac_care" in required_capabilities and hospital.has_cardiac_care:
                score += 25
                match_reasons.append("Cardiac care")
            if "stroke_unit" in required_capabilities and hospital.has_stroke_unit:
                score += 25
                match_reasons.append("Stroke unit")
            if "trauma_center" in required_capabilities and hospital.has_trauma_center:
                score += 25
                match_reasons.append("Trauma center")
            if "24x7" in required_capabilities and hospital.is_24x7:
                score += 15
                match_reasons.append("24/7")

            # Government hospitals (often free emergency care)
            if hospital.operator_type == "government":
                score += 10
                match_reasons.append("Govt hospital")

            # Distance factor (closer = higher score)
            if hospital.distance_km <= 2:
                score += 30
            elif hospital.distance_km <= 5:
                score += 20
            elif hospital.distance_km <= 10:
                score += 10

            # A list somebody has checked earns a bonus; an unchecked one earns none.
            if hospital.verified:
                score += 10

            hospital.match_score = score
            hospital.match_reason = ", ".join(match_reasons) if match_reasons else "Nearest hospital"

        # Sort by match score (desc), then distance (asc)
        hospitals.sort(key=lambda h: (-h.match_score, h.distance_km))
        return hospitals

    @staticmethod
    def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Distance between two coordinates in km."""
        return haversine_km(lat1, lon1, lat2, lon2)

    def get_nearest_hospital(self, hospitals: list[EmergencyHospital]) -> EmergencyHospital | None:
        """The nearest hospital the list says has an emergency room."""
        for h in hospitals:
            if h.has_emergency_room:
                return h
        return hospitals[0] if hospitals else None

    def get_best_match(
        self, hospitals: list[EmergencyHospital], emergency_type: str | None
    ) -> EmergencyHospital | None:
        """Best hospital for the emergency type: one the list says has the unit, else the best match overall."""
        if not hospitals:
            return None

        for h in hospitals:
            if emergency_type == "cardiac" and h.has_cardiac_care:
                return h
            if emergency_type == "stroke" and h.has_stroke_unit:
                return h
            if emergency_type == "trauma" and h.has_trauma_center:
                return h

        # Default to first (already sorted by match score)
        return hospitals[0]
