"""A rough travel-time *estimate* to a facility (CASE-09).

It is a straight-line distance stretched by a road factor and divided by an assumed speed for the time of day.
Nothing here is measured, and nothing is booked, sent or requested: the product has no way to summon a vehicle
(INV-8). The interface always calls the number an estimate and the worker still calls 108.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

#: Roads are longer than the straight line between two places; 1.4 is a common planning figure.
ROAD_FACTOR = 1.4

#: Assumed average speed (km/h) by hour of the day (start inclusive, end exclusive). Assumptions for a rural
#: road with mixed traffic, deliberately slow; replace them with local figures when a clinic has them.
SPEED_KMH_BY_HOUR = ((0, 6, 35.0), (6, 9, 25.0), (9, 17, 30.0), (17, 21, 22.0), (21, 24, 35.0))

#: Estimates are rounded up to this many minutes: "about 25" is honest, "23.4" is not.
ROUND_TO_MINUTES = 5
MINIMUM_MINUTES = 5


def speed_kmh(hour: int) -> float:
    for start, end, speed in SPEED_KMH_BY_HOUR:
        if start <= hour < end:
            return speed
    raise ValueError(f"hour must be 0..23, not {hour}")


def estimate_minutes(distance_km: float, hour: int) -> int:
    """Minutes by road for a straight-line distance, at the given hour (0-23), rounded up to 5."""
    if distance_km < 0 or math.isnan(distance_km):
        raise ValueError("distance_km must be zero or more")
    minutes = distance_km * ROAD_FACTOR / speed_kmh(hour) * 60
    rounded = math.ceil(minutes / ROUND_TO_MINUTES) * ROUND_TO_MINUTES
    return max(MINIMUM_MINUTES, rounded)


IST = timezone(timedelta(hours=5, minutes=30))


def hour_in_india(now: datetime | None = None) -> int:
    """The hour of the day (0-23) in India, for the speed table."""
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(IST).hour


def label(minutes: int) -> str:
    """English text for a v1 caller; the interface formats ``minutes`` itself, in the user's language."""
    return f"about {minutes} min (estimate)"
