"""Facility-level search for a specialty, by place or by city (CASE-07).

This replaces the old list of named doctors. A result is a *facility that lists a department*: it carries no
person, rating, fee, qualification or appointment slot, because the product holds none of those and will not make
them up (INV-8). The list itself is marked unverified until an operator attests otherwise, and every result says
so and says how old the list is.
"""

from __future__ import annotations

from typing import Any

from healstation.facilities import cities
from healstation.facilities.dataset import Dataset, active_dataset
from healstation.facilities.search import Hit, department_for, haversine_km, nearby

CITY_RADIUS_KM = 50.0
MAX_RADIUS_KM = 200.0

VERIFICATION_NOTE = "From a facility list that has not been checked. Phone the facility to confirm before you go."
CHECKED_NOTE = (
    "From a facility list checked against its source. Phone ahead to confirm opening hours and the department."
)


def _entry(dataset: Dataset, hit, specialty: str, department: str) -> dict[str, Any]:
    facility = hit.facility
    distance = round(hit.distance_km, 1)
    return {
        "id": facility.id,
        "name": facility.name,
        "specialty": specialty,
        "department": department,
        "hospital": facility.name,
        "clinic_name": facility.name,
        "address": facility.address,
        "city": facility.city,
        "phone": facility.phone,
        "latitude": facility.latitude,
        "longitude": facility.longitude,
        "distance_km": distance,
        "distance": distance,
        "distance_text": f"{distance} km",
        "is_24x7": facility.is_24x7,
        "operator_type": facility.operator_type,
        "emergency": facility.emergency,
        "source": dataset.meta.name,
        "data_type": "facility_listing",
        "verified": dataset.meta.verified,
        "verification_note": CHECKED_NOTE if dataset.meta.verified else VERIFICATION_NOTE,
        "last_updated": dataset.meta.as_of,
    }


async def find_by_department(
    specialty: str,
    latitude: float,
    longitude: float,
    radius: int = 25000,
    sort_by: str = "distance",
    limit: int = 10,
    *,
    dataset: Dataset | None = None,
) -> list[dict[str, Any]]:
    """Facilities listing the department a specialty belongs to, within ``radius`` metres, nearest first.

    ``sort_by`` is accepted for old callers and ignored: distance is the only honest order, since the list holds no
    ratings or review counts to rank by.
    """
    department = department_for(specialty)
    if department is None:
        return []
    data = dataset or active_dataset()
    radius_km = min(max(radius, 0) / 1000.0, MAX_RADIUS_KM)
    hits = nearby(data, latitude, longitude, radius_km, department=department)
    return [_entry(data, hit, specialty, department) for hit in hits[: max(limit, 0)]]


async def find_in_city(
    city: str,
    specialty: str,
    sort_by: str = "distance",
    limit: int = 20,
    user_latitude: float | None = None,
    user_longitude: float | None = None,
    *,
    dataset: Dataset | None = None,
) -> list[dict[str, Any]]:
    """Facilities listing a department within 50 km of a named city. An unknown city gives nothing, not a guess.

    When the worker's own position is given, each distance is measured from the worker; otherwise from the city.
    """
    centre = cities.centre_of(city)
    department = department_for(specialty)
    if centre is None or department is None:
        return []
    data = dataset or active_dataset()
    hits = nearby(data, centre[0], centre[1], CITY_RADIUS_KM, department=department)
    if user_latitude is not None and user_longitude is not None:
        hits = sorted(
            (
                Hit(
                    hit.facility,
                    haversine_km(user_latitude, user_longitude, hit.facility.latitude, hit.facility.longitude),
                )
                for hit in hits
            ),
            key=lambda hit: (hit.distance_km, hit.facility.name.lower(), hit.facility.id),
        )
    entries = [_entry(data, hit, specialty, department) for hit in hits]
    for entry in entries:
        entry["city_search"] = True
        entry["search_city"] = city
        entry["city_coordinates"] = {"latitude": centre[0], "longitude": centre[1]}
    return entries[: max(limit, 0)]
